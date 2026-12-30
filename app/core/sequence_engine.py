import json
import re
import time
import uuid
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from app.core.criteria_engine import evaluate
from app.core.instrument_driver import Instrument, load_profile
from app.core.log_manager import write_customer
from app.core.safety_manager import SafetyManager
import sys
from pathlib import Path

def get_app_root() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]

APP_ROOT = get_app_root()


class Stopped(Exception):
    pass


def resolve_profile_path(app_root: Path, profile_ref: str) -> Path:
    ref = Path(profile_ref)
    if ref.is_absolute():
        return ref
    direct = app_root / ref
    if direct.exists():
        return direct
    return app_root / 'Instruments' / 'drivers' / ref.name

def ensure_unique_step_ids(sequence: dict) -> dict:
    seen: set[str] = set()
    for section in ('steps', 'normal_shutdown'):
        steps = sequence.get(section)
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict):
                continue
            sid = str(step.get('id') or '').strip()
            while not sid or sid in seen:
                sid = uuid.uuid4().hex[:8]
            seen.add(sid)
            step['id'] = sid
    return sequence

def validate(sequence, bench, profiles):
    if not isinstance(sequence, dict) or not isinstance(sequence.get('steps'), list):
        raise ValueError('Invalid sequence')
    ensure_unique_step_ids(sequence)
    all_steps = sequence['steps'] + sequence.get('normal_shutdown', [])
    for s in all_steps:
        action = s.get('action')
        role = s.get('role')
        if action not in ('delay', 'check_limit', 'log', 'stop'):
            if role not in bench or role not in profiles or action not in profiles[role]['actions']:
                raise ValueError(f'Unsupported {role}.{action}')
        if action == 'delay':
            seconds = s.get('params', {}).get('seconds', -1)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 <= seconds <= 3600:
                raise ValueError('Invalid delay')

def load_script_settings(script_path: Path) -> dict:
    data = json.loads(Path(script_path).read_text(encoding='utf-8'))
    if data.get('schema_version') != 2:
        raise ValueError('script_settings.json must use schema_version 2')
    if not isinstance(data.get('sequence'), dict):
        raise ValueError('Missing sequence section in script_settings.json')
    return data

def load_bench(app_root: Path) -> dict:
    instruments_file = Path(app_root) / 'Instruments' / 'instruments.json'
    data = json.loads(instruments_file.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('Instruments/instruments.json must be a JSON object mapping role -> spec')
    for role, spec in data.items():
        if not isinstance(spec, dict) or not spec.get('profile'):
            raise ValueError(f'Instrument role "{role}" must define a "profile" path')
    return data


def execute(
    script_settings_path,
    sn,
    stop,
    notify,
    confirm=False,
    app_root: Path | None = None,
):
    """Run in worker thread only. Caller must obtain explicit operator safety confirmation."""
    if not confirm:
        raise PermissionError('Safety confirmation required')

    app_root = Path(app_root) if app_root else APP_ROOT
    script_path = Path(script_settings_path).resolve()
    if script_path.is_dir():
        script_path = script_path / 'script_settings.json'

    settings = load_script_settings(script_path)
    script_meta = settings.get('script', {})
    script_name = script_meta.get('name') or script_path.parent.name
    sequence = settings['sequence']
    criteria = settings.get('criteria', {})
    template = settings.get('log_template', {})

    bench = load_bench(app_root)
    profiles = {
        role: load_profile(resolve_profile_path(app_root, spec['profile']))
        for role, spec in bench.items()
    }
    validate(sequence, bench, profiles)

    run_id = uuid.uuid4().hex[:8]
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    safe_sn = re_safe(sn or 'NO_SN')
    folder = script_path.parent / 'log'
    folder.mkdir(parents=True, exist_ok=True)
    events = folder / f'{safe_sn}_{stamp}_{run_id}_execution.jsonl'
    measurements = []
    status = 'PASS'
    devices = {}
    safety = None

    with events.open('x', encoding='utf-8') as log:
        def emit(event, **data):
            record = {
                'run_id': run_id,
                'timestamp': datetime.now().isoformat(),
                'script': script_name,
                'SN': sn,
                'event': event,
                **data,
            }
            log.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')
            log.flush()
            notify(record)

        emit(
            'start',
            script=script_name,
            profiles={k: {'vendor': v['vendor'], 'model': v['model']} for k, v in profiles.items()},
        )
        criterion_failed = False
        criterion_error = False

        try:
            import pyvisa
            from app.instrument_discovery import scan

            with ExitStack() as stack:
                rm = stack.enter_context(_RM(pyvisa.ResourceManager()))
                found = scan(rm)
                used = set()
                required_roles = {
                    step['role']
                    for step in sequence['steps'] + sequence.get('normal_shutdown', [])
                    if step.get('enabled', True) and step.get('role')
                }
                for role, spec in bench.items():
                    if role not in required_roles:
                        continue
                    matches = [
                        addr
                        for addr, info in found.items()
                        if addr not in used
                        and info['model'].casefold() == profiles[role]['model'].casefold()
                        and (not spec.get('serial') or info['serial'] == spec['serial'])
                        and (not spec.get('address') or addr == spec['address'])
                    ]
                    if len(matches) != 1:
                        raise RuntimeError(
                            f'{role}: expected exactly one matching instrument; found {len(matches)}'
                        )
                    addr = matches[0]
                    used.add(addr)
                    devices[role] = stack.enter_context(Instrument(addr, profiles[role]))
                    emit('instrument', role=role, address=addr, **found[addr])

                safety = SafetyManager(devices, emit)

                def step_run(s, step_no=None):
                    nonlocal criterion_failed, criterion_error
                    if stop.is_set():
                        raise Stopped('User Stop')
                    if not s.get('enabled', True):
                        return

                    action = s['action']
                    role = s.get('role')
                    params = s.get('params', {})
                    sid = s.get('id', '')
                    emit('step_start', step_id=sid, role=role, action=action, requested=params)

                    if action == 'delay':
                        until = time.monotonic() + params['seconds']
                        while time.monotonic() < until:
                            if stop.is_set():
                                raise Stopped('User Stop')
                            time.sleep(min(0.05, max(0, until - time.monotonic())))
                        value = None
                    elif action == 'output_on':
                        ch = params.get('channel')
                        if ch is None:
                            ch_list = profiles[role].get('channels', [])
                            if len(ch_list) == 1:
                                ch = ch_list[0]
                            else:
                                raise ValueError(f'{role}.{action} requires channel')
                        value = safety.on(role, ch)
                    elif action == 'output_off':
                        ch = params.get('channel')
                        if ch is None:
                            ch_list = profiles[role].get('channels', [])
                            if len(ch_list) == 1:
                                ch = ch_list[0]
                            else:
                                raise ValueError(f'{role}.{action} requires channel')
                        value = safety.off(role, ch)
                    elif action == 'stop':
                        raise Stopped('Script Stop')
                    elif action == 'log':
                        value = params.get('message', '')
                    elif action == 'check_limit':
                        m = next(
                            (m for m in reversed(measurements) if m['id'] == params['measurement_id']),
                            None,
                        )
                        if not m or m['result'] != 'PASS':
                            raise RuntimeError('Limit check failed: ' + params['measurement_id'])
                        value = m['result']
                    else:
                        value = devices[role].perform(action, **params)
                        if action.startswith('measure_'):
                            mid = s.get('save_as', sid)
                            rule = s.get('criteria') or criteria.get(mid)
                            unit = profiles[role]['actions'][action].get('unit', '')
                            if rule and rule.get('unit') != unit:
                                raise RuntimeError('Criteria unit mismatch: ' + mid)
                            result = evaluate(value, rule.get('criteria') if rule else None)
                            measurements.append(
                                {
                                    'id': mid,
                                    'step': str(step_no) if step_no is not None else sid,
                                    'value': value,
                                    'unit': unit,
                                    'criteria': rule.get('criteria') if rule else None,
                                    'result': result,
                                }
                            )
                            emit(
                                'measurement',
                                step_id=sid,
                                item=mid,
                                value=value,
                                unit=unit,
                                criteria=rule.get('criteria') if rule else None,
                                result=result,
                            )
                            if result in ('FAIL', 'ERROR'):
                                criterion_failed = True
                                if result == 'ERROR':
                                    criterion_error = True
                                if result == 'ERROR' or (rule or {}).get('fail_action', 'stop_shutdown') != 'continue':
                                    raise RuntimeError('Measurement failed: ' + mid)

                    emit(
                        'step_end',
                        step_id=sid,
                        action=action,
                        applied=action not in ('delay', 'check_limit'),
                        measured=value if action.startswith('measure_') else None,
                        readback=value if action.startswith('get_') else None,
                    )

                try:
                    for idx, step in enumerate(sequence['steps'], start=1):
                        step_run(step, idx)
                    if sequence.get('normal_shutdown'):
                        for idx, step in enumerate(sequence['normal_shutdown'], start=1):
                            step_run(step, idx)
                    else:
                        if safety.fallback():
                            status = 'ERROR'
                except BaseException:
                    status = 'ERROR'
                    raise
                finally:
                    if status != 'PASS' or safety.active:
                        errors = safety.fallback()
                        if errors:
                            status = 'ERROR'
        except BaseException as exc:
            status = (
                'FAIL'
                if criterion_failed and not criterion_error and str(exc).startswith('Measurement failed:')
                else 'ERROR'
            )
            emit('error', message=str(exc))

        if status == 'PASS' and criterion_failed:
            status = 'FAIL'
        if status == 'PASS' and any(m['result'] == 'N/A' for m in measurements):
            status = 'N/A'

        context = {
            'SN': sn,
            'datetime': stamp,
            'result': status,
            'run_id': run_id,
        }
        try:
            csv_path = write_customer(folder, template, context, measurements)
        except Exception as exc:
            csv_path = None
            emit('log_error', message=str(exc))
            status = 'ERROR'

        emit('finish', status=status, csv=str(csv_path) if csv_path else None, execution=str(events))
        return status, events, csv_path


class _RM:
    def __init__(self, rm):
        self.rm = rm

    def __enter__(self):
        return self.rm

    def __exit__(self, *args):
        self.rm.close()


def re_safe(value):
    return re.sub(r'[^A-Za-z0-9_-]', '_', value)[:64]
