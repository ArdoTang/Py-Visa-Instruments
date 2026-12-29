"""Human-readable GUI rendering. Full JSONL remains unchanged."""
import json


def display(record, detail=False):
    event = record.get('event', 'event')
    time_text = record.get('timestamp', '')[11:19]
    role = record.get('role', '')
    ch = record.get('channel')
    device = f'{role}' + (f' CH{ch}' if ch is not None else '')

    if event == 'start':
        text = f'START | Script: {record.get("script", "")} | SN: {record.get("SN", "")}'
    elif event == 'instrument':
        text = f'CONNECTED | {role} | {record.get("model", "")} | SN: {record.get("serial", "")}'
    elif event == 'step_start':
        action = record.get('action', '')
        params = record.get('requested', {})
        text = f'STEP {record.get("step_id", "")} | {role or "System"} | {action.replace("_", " ").title()} | {params}'
    elif event == 'step_end':
        value = record.get('measured')
        text = f'STEP {record.get("step_id", "")} completed'
        if value is not None:
            text += f' | Measured: {value}'
    elif event == 'measurement':
        text = f'MEASURE | {record.get("item", "")} = {record.get("value", "")} {record.get("unit", "")} | {record.get("result", "")}'
    elif event == 'action':
        action = record.get('action', '')
        params = record.get('requested', {})
        value = record.get('measured', record.get('readback'))
        text = f'{device} | {action.replace("_", " ").title()} | {params}'
        if value is not None:
            text += f' | {value}'
    elif event == 'shutdown':
        text = f'{device} | Output OFF | ' + ('Verified' if record.get('verified') else 'NOT VERIFIED')
    elif event == 'shutdown_unverified':
        text = f'WARNING | {device} | Shutdown unverified | {record.get("error", "")}'
    elif event == 'power_on_attempt':
        text = f'{device} | Output ON command sent'
    elif event == 'output_state':
        text = f'{device} | Output {record.get("state", "UNKNOWN")}'
    elif event == 'error':
        text = f'ERROR | {record.get("message", "Unknown error")}'
    elif event == 'finish':
        text = f'FINISH | {record.get("status", "UNKNOWN")}'
    elif event == 'disconnect':
        text = 'DISCONNECTED' + (' | Errors: ' + str(record['errors']) if record.get('errors') else '')
    elif event == 'settings_applied':
        text = f'{device} | Settings applied | {record.get("results", "")}'
    else:
        text = event.replace('_', ' ').title()

    if detail and event in ('step_start', 'step_end', 'error', 'finish', 'instrument'):
        text += '\n    ' + json.dumps(record, ensure_ascii=False, default=str)
    return f'[{time_text}] {text}'
