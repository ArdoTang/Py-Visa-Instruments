import csv
import re
from pathlib import Path

ALLOWED = {'SN', 'datetime', 'result', 'run_id'}


def format_criteria(spec, unit: str = '') -> str:
    if not spec:
        return ''
    if not isinstance(spec, dict):
        return str(spec)
    kind = spec.get('type', '')
    if kind == 'range':
        text = f"{spec.get('minimum')} ~ {spec.get('maximum')}"
    elif kind == 'maximum':
        text = f"<= {spec.get('maximum')}"
    elif kind == 'minimum':
        text = f">= {spec.get('minimum')}"
    elif kind == 'target_tolerance':
        text = f"{spec.get('target')} +/- {spec.get('tolerance')}"
    elif kind == 'equal':
        text = f"= {spec.get('value')}"
    elif kind == 'not_equal':
        text = f"!= {spec.get('value')}"
    else:
        return str(spec)
    return f'{text} {unit}'.strip()


def write_customer(folder, template, context, measurements):
    fmt = template.get('filename', '{SN}_{datetime}_{result}_{run_id}.csv')
    tokens = set(re.findall(r'{([^{}]+)}', fmt))
    if tokens - ALLOWED:
        raise ValueError('Unsupported filename token')
    name = fmt.format(
        **{k: re.sub(r'[^A-Za-z0-9_-]', '_', str(context.get(k, ''))) for k in ALLOWED}
    )
    name = Path(name).name
    if not name.endswith('.csv'):
        raise ValueError('Filename must end in .csv')
    columns = template.get('columns', ['SN', 'Step', 'Item', 'Value', 'Unit', 'Criteria', 'Result'])
    rows = []
    definitions = template.get('rows') or [{'measurement_id': m['id']} for m in measurements]
    used_indices: set[int] = set()
    for entry in definitions:
        match_idx = next(
            (
                i
                for i, x in enumerate(measurements)
                if i not in used_indices and x['id'] == entry['measurement_id']
            ),
            None,
        )
        if match_idx is None:
            continue
        used_indices.add(match_idx)
        m = measurements[match_idx]
        criteria_text = format_criteria(m.get('criteria'), m.get('unit', ''))
        fields = entry.get('fields', {})
        defaults = {
            'SN': context.get('SN'),
            'Step': m['step'],
            'Item': m['id'],
            'Value': m['value'],
            'Unit': m['unit'],
            'Criteria': criteria_text,
            'Result': m['result'],
        }
        row = {}
        for col in columns:
            source = fields.get(col)
            if not source:
                row[col] = defaults.get(col, '')
                continue
            kind = source.get('source_type')
            key = source.get('key')
            if kind == 'static':
                row[col] = source.get('value', '')
            elif kind == 'system':
                row[col] = context.get(key, '')
            elif kind == 'measurement':
                row[col] = m.get('value') if key == m['id'] else ''
            elif kind == 'criteria':
                row[col] = criteria_text
            elif kind == 'result':
                row[col] = m['result']
            else:
                row[col] = ''
        rows.append(row)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    with path.open('x', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return path
