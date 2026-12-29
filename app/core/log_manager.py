import csv
import re
from pathlib import Path

ALLOWED = {'SN', 'datetime', 'result', 'run_id'}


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
    for entry in definitions:
        m = next((x for x in measurements if x['id'] == entry['measurement_id']), None)
        if m is None:
            continue
        fields = entry.get('fields', {})
        defaults = {
            'SN': context.get('SN'),
            'Step': m['step'],
            'Item': m['id'],
            'Value': m['value'],
            'Unit': m['unit'],
            'Criteria': str(m.get('criteria', '')),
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
                row[col] = str(m.get('criteria', ''))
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
