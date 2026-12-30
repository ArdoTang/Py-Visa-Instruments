"""Validated profile-driven SCPI engine. No arbitrary Python evaluation."""
import json, math, re
from pathlib import Path
from app.core.visa.visa_base import VisaInstrument
class UnsupportedAction(ValueError): pass
class ProfileError(ValueError): pass
TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
def load_profile(path):
    p=json.loads(Path(path).read_text(encoding='utf-8'))
    if p.get('schema_version') != 1 or not p.get('model') or not isinstance(p.get('actions'),dict): raise ProfileError('Invalid profile schema')
    for name,a in p['actions'].items():
        if not TOKEN.fullmatch(name) or not isinstance(a,dict) or ('command' in a)==('query' in a): raise ProfileError('Invalid action: '+name)
        template=a.get('command',a.get('query'))
        if not isinstance(template,str) or not template or any(c in template for c in '\r\n;'): raise ProfileError('Unsafe SCPI template')
        if set(re.findall(r'{([^{}]+)}',template))-{'channel','value'}: raise ProfileError('Unknown template placeholder')
    return p
class Instrument(VisaInstrument):
    def __init__(self,address,profile):
        self.profile=profile
        c=profile.get('connection',{})
        super().__init__(address,timeout_ms=c.get('timeout_ms',5000),read_termination=c.get('read_termination'),write_termination=c.get('write_termination','\n'))
    def perform(self,action,**params):
        a=self.profile['actions'].get(action)
        if a is None: raise UnsupportedAction(action)
        channel=params.get('channel')
        if 'channel' in a.get('command',a.get('query','')):
            if type(channel)!=int or channel not in self.profile.get('channels',[]): raise ValueError('Invalid channel')
        value=params.get('value')
        if 'value' in a.get('command',a.get('query','')):
            limits=a.get('value')
            if not isinstance(limits,dict) or type(value) not in (float,int) or not math.isfinite(value) or not limits['minimum']<=value<=limits['maximum']: raise ValueError('Value outside validated profile range')
        cmd=a.get('command',a.get('query')).format(channel=channel,value=value)
        if 'query' not in a: self.write(cmd);return None
        raw=self.query(cmd).strip();kind=a.get('response','str')
        if kind=='float':
            x=float(raw)
            if not math.isfinite(x) or abs(x)>=9.9e37: raise ValueError('Invalid instrument reading')
            return x
        if kind=='bool_01':
            if raw not in ('0','1'): raise ValueError('Invalid output state')
            return raw=='1'
        return raw
