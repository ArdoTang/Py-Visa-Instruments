import math
def evaluate(value, spec):
    if spec is None: return 'N/A'
    if value is None or isinstance(value,float) and not math.isfinite(value): return 'ERROR'
    try:
        t=spec['type'];inc=spec.get('inclusive',True)
        if t=='range': ok=(spec['minimum']<=value<=spec['maximum']) if inc else (spec['minimum']<value<spec['maximum'])
        elif t=='maximum': ok=value<=spec['maximum'] if inc else value<spec['maximum']
        elif t=='minimum': ok=value>=spec['minimum'] if inc else value>spec['minimum']
        elif t=='target_tolerance': ok=abs(value-spec['target'])<=spec['tolerance']
        elif t=='equal': ok=value==spec['value']
        elif t=='not_equal': ok=value!=spec['value']
        else: raise ValueError('Unsupported criteria')
        return 'PASS' if ok else 'FAIL'
    except (KeyError,TypeError,ValueError): return 'ERROR'
