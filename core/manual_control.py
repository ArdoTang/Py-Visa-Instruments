"""Single-thread-owned VISA sessions for manual bench control.
All calls must run on the same worker thread. Never assumes OFF without readback.
"""
import json, time, uuid
from datetime import datetime
from pathlib import Path
from core.instrument_driver import Instrument, load_profile
from core.safety_manager import SafetyManager
from core.criteria_engine import evaluate

class ManualBench:
    def __init__(self, folder, notify):
        self.folder=Path(folder); self.notify=notify
        self.devices={};self.managers={};self.rm=None;self.active={};self.safety=None
        self.run_id=uuid.uuid4().hex
        self.log_path=None
    def emit(self,event,**data):
        record={'timestamp':datetime.now().isoformat(timespec='milliseconds'),'run_id':self.run_id,'event':event,**data}
        if self.log_path:
            with self.log_path.open('a',encoding='utf-8') as f:f.write(json.dumps(record,ensure_ascii=False,default=str)+'\n')
        self.notify(record)
    def connect(self, role):
        if role in self.devices:return
        import pyvisa
        from instrument_discovery import scan
        bindings=json.loads((self.folder/'instruments.json').read_text(encoding='utf-8'))
        if role not in bindings:raise ValueError('Unknown role: '+role)
        spec=bindings[role];profile=load_profile(self.folder/spec['profile'])
        if self.rm is None:self.rm=pyvisa.ResourceManager()
        found=scan(self.rm)
        used={d.address for d in self.devices.values()}
        candidates=[(addr,info) for addr,info in found.items() if addr not in used and info['model'].casefold()==profile['model'].casefold() and (not spec.get('serial') or spec['serial']==info['serial']) and (not spec.get('address') or spec['address']==addr)]
        if len(candidates)!=1:raise RuntimeError(f'{role}: expected one {profile["model"]}, found {len(candidates)}. Available: '+', '.join(f'{a} ({v["model"]}, SN={v["serial"]})' for a,v in found.items()))
        addr,info=candidates[0];inst=Instrument(addr,profile);inst.connect();self.devices[role]=inst
        self.emit('instrument',role=role,address=addr,**info)
        if self.safety is None:self.safety=SafetyManager(self.devices,self.emit)
    def operation(self,role,action,params):
        self.connect(role)
        inst=self.devices[role]
        if action in ('output_on','output_off'):
            ch=params['channel']
            if action=='output_on':
                # Require a readback of OFF before enabling. Operator must confirm settings separately.
                if 'get_output_state' not in inst.profile['actions'] or inst.perform('get_output_state',channel=ch):
                    raise RuntimeError('Output not verified OFF before ON')
                self.safety.on(role,ch)
                state=inst.perform('get_output_state',channel=ch)
                self.emit('output_state',role=role,channel=ch,state='ON' if state else 'UNKNOWN')
                if not state:raise RuntimeError('Output ON unverified')
                return state
            self.safety.off(role,ch)
            return False
        result=inst.perform(action,**params)
        self.emit('action',role=role,action=action,requested=params,applied=action.startswith('set_'),measured=result if action.startswith('measure_') else None,readback=result if action.startswith('get_') else None)
        return result
    def apply(self,role,actions):
        self.connect(role)
        results=[]
        for action,params in actions:
            self.operation(role,action,params)
            readback=self.devices[role].profile['actions'][action].get('readback')
            if readback and readback in self.devices[role].profile['actions']:
                value=self.operation(role,readback,{'channel':params['channel']})
                results.append((action,'readback',value))
            else:results.append((action,'Not verified',None))
        self.emit('settings_applied',role=role,results=results)
        return results
    def selected_step(self,step,criteria):
        if not step.get('enabled',True):raise ValueError('Step disabled')
        action=step['action'];role=step.get('role');params=step.get('params',{})
        self.emit('step_start',step_id=step.get('id'),role=role,action=action)
        if action=='delay':
            seconds=float(params['seconds'])
            if not 0<=seconds<=30:raise ValueError('Single-step delay must be 0..30 seconds')
            time.sleep(seconds);value=None
        elif action in ('stop','check_limit','condition','repeat'):
            raise ValueError('This step requires sequence context; cannot run alone')
        elif action=='log':value=params.get('message','')
        else:value=self.operation(role,action,params)
        result='N/A'
        if action.startswith('measure_'):
            mid=step.get('save_as',step['id']);rule=criteria.get(mid)
            unit=self.devices[role].profile['actions'][action].get('unit','')
            if rule and rule.get('unit')!=unit:raise ValueError('Criteria unit mismatch')
            result=evaluate(value,rule.get('criteria') if rule else None)
            self.emit('measurement',step_id=step['id'],item=mid,value=value,unit=unit,result=result)
        self.emit('step_end',step_id=step.get('id'),result=result)
        return value
    def shutdown(self):
        errors=self.safety.fallback() if self.safety else []
        for inst in list(self.devices.values()):
            try:inst.close()
            except Exception as e:errors.append(str(e))
        self.devices.clear()
        if self.rm:
            try:self.rm.close()
            except Exception as e:errors.append(str(e))
            self.rm=None
        self.emit('disconnect',errors=errors)
        return errors
