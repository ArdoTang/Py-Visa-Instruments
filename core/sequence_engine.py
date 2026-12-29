import json,time,uuid
from datetime import datetime
from pathlib import Path
from core.instrument_driver import Instrument,load_profile
from core.criteria_engine import evaluate
from core.safety_manager import SafetyManager
from core.log_manager import write_customer
class Stopped(Exception): pass
def validate(script,bench,profiles):
    if script.get('schema_version')!=1 or not isinstance(script.get('steps'),list):raise ValueError('Invalid script')
    ids=set()
    for s in script['steps']+script.get('normal_shutdown',[]):
        if s.get('id') in ids and s.get('id') is not None:raise ValueError('Duplicate step ID')
        ids.add(s.get('id'))
        a=s.get('action');role=s.get('role')
        if a not in ('delay','check_limit','log','stop'):
            if role not in bench or a not in profiles[role]['actions']:raise ValueError(f'Unsupported {role}.{a}')
        if a=='delay' and not 0<=s.get('params',{}).get('seconds',-1)<=3600:raise ValueError('Invalid delay')
def execute(project_dir,sn,stop,notify,confirm=False):
    """Run in worker thread only. Caller must obtain explicit operator safety confirmation."""
    if not confirm:raise PermissionError('Safety confirmation required')
    root=Path(project_dir)
    project=json.loads((root/'project.json').read_text(encoding='utf-8'))
    bench=json.loads((root/'instruments.json').read_text(encoding='utf-8'))
    script=json.loads((root/'sequence.json').read_text(encoding='utf-8'))
    criteria=json.loads((root/'criteria.json').read_text(encoding='utf-8'))
    template=json.loads((root/'log_template.json').read_text(encoding='utf-8'))
    profiles={role:load_profile(root/spec['profile'] if not Path(spec['profile']).is_absolute() else spec['profile']) for role,spec in bench.items()}
    validate(script,bench,profiles)
    run_id=uuid.uuid4().hex;stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    folder=root.parent.parent/'log'/re_safe(project['id'])/re_safe(sn or 'NO_SN');folder.mkdir(parents=True,exist_ok=True)
    events=folder/f'{stamp}_{run_id}_execution.jsonl';measurements=[];status='PASS';devices={};safety=None
    with events.open('x',encoding='utf-8') as log:
        def emit(event,**data):
            record={'run_id':run_id,'timestamp':datetime.now().isoformat(),'project':project['id'],'SN':sn,'event':event,**data}
            log.write(json.dumps(record,ensure_ascii=False,default=str)+'\n');log.flush();notify(record)
        emit('start',script=script.get('name'),profiles={k:{'vendor':v['vendor'],'model':v['model']} for k,v in profiles.items()})
        criterion_failed=False
        criterion_error=False
        try:
            from contextlib import ExitStack
            from instrument_discovery import scan
            import pyvisa
            with ExitStack() as stack:
                rm=stack.enter_context(_RM(pyvisa.ResourceManager()))
                found=scan(rm)
                used=set()
                required_roles={step['role'] for step in script['steps']+script.get('normal_shutdown',[]) if step.get('enabled',True) and step.get('role')}
                for role,spec in bench.items():
                    if role not in required_roles:continue
                    matches=[addr for addr,info in found.items() if addr not in used and info['model'].casefold()==profiles[role]['model'].casefold() and (not spec.get('serial') or info['serial']==spec['serial']) and (not spec.get('address') or addr==spec['address'])]
                    if len(matches)!=1:raise RuntimeError(f'{role}: expected exactly one matching instrument; found {len(matches)}')
                    addr=matches[0];used.add(addr)
                    devices[role]=stack.enter_context(Instrument(addr,profiles[role]))
                    emit('instrument',role=role,address=addr,**found[addr])
                safety=SafetyManager(devices,emit)
                def step_run(s):
                    nonlocal criterion_failed,criterion_error
                    if stop.is_set():raise Stopped('User Stop')
                    if not s.get('enabled',True):return
                    action=s['action'];role=s.get('role');params=s.get('params',{});sid=s.get('id','')
                    emit('step_start',step_id=sid,role=role,action=action,requested=params)
                    if action=='delay':
                        until=time.monotonic()+params['seconds']
                        while time.monotonic()<until:
                            if stop.is_set():raise Stopped('User Stop')
                            time.sleep(min(.05,max(0,until-time.monotonic())))
                        value=None
                    elif action=='output_on':value=safety.on(role,params['channel'])
                    elif action=='output_off':value=safety.off(role,params['channel'])
                    elif action=='stop':raise Stopped('Script Stop')
                    elif action=='log':value=params.get('message','')
                    elif action=='check_limit':
                        m=next((m for m in reversed(measurements) if m['id']==params['measurement_id']),None)
                        if not m or m['result']!='PASS':raise RuntimeError('Limit check failed: '+params['measurement_id'])
                        value=m['result']
                    else:value=devices[role].perform(action,**params)
                    if action.startswith('measure_'):
                        mid=s.get('save_as',sid);rule=criteria.get(mid);unit=profiles[role]['actions'][action].get('unit','')
                        if rule and rule.get('unit')!=unit:raise RuntimeError('Criteria unit mismatch: '+mid)
                        result=evaluate(value,rule.get('criteria') if rule else None)
                        measurements.append({'id':mid,'step':sid,'value':value,'unit':unit,'criteria':rule.get('criteria') if rule else None,'result':result})
                        emit('measurement',step_id=sid,item=mid,value=value,unit=unit,criteria=rule.get('criteria') if rule else None,result=result)
                        if result in ('FAIL','ERROR'):
                            criterion_failed=True
                            if result=='ERROR':criterion_error=True
                            if result=='ERROR' or (rule or {}).get('fail_action','stop_shutdown')!='continue':
                                raise RuntimeError('Measurement failed: '+mid)
                    emit('step_end',step_id=sid,action=action,applied=action not in ('delay','check_limit'),measured=value if action.startswith('measure_') else None,readback=value if action.startswith('get_') else None)
                try:
                    for step in script['steps']:step_run(step)
                    if script.get('normal_shutdown'):
                        for step in script['normal_shutdown']:step_run(step)
                    else:
                        if safety.fallback():status='ERROR'
                except BaseException:
                    status='ERROR';raise
                finally:
                    if status!='PASS' or safety.active:
                        errors=safety.fallback()
                        if errors:status='ERROR'
        except BaseException as e:
            status='FAIL' if criterion_failed and not criterion_error and str(e).startswith('Measurement failed:') else 'ERROR'
            emit('error',message=str(e))
        if status=='PASS' and criterion_failed:status='FAIL'
        if status=='PASS' and any(m['result']=='N/A' for m in measurements):status='N/A'
        context={'project':project['id'],'SN':sn,'datetime':stamp,'result':status,'run_id':run_id,'sn':sn}
        try:csv_path=write_customer(folder,template,context,measurements)
        except Exception as e:csv_path=None;emit('log_error',message=str(e));status='ERROR'
        emit('finish',status=status,csv=str(csv_path) if csv_path else None,execution=str(events))
    return status,events,csv_path
class _RM:
    def __init__(self,rm):self.rm=rm
    def __enter__(self):return self.rm
    def __exit__(self,*args):self.rm.close()
def re_safe(value):
    import re
    return re.sub('[^A-Za-z0-9_-]','_',value)[:64]
