class SafetyManager:
    def __init__(self,devices,emit): self.devices=devices;self.emit=emit;self.active=[]
    def on(self,role,channel):
        key=(role,channel)
        # Track before issuing command: if write times out, output state is uncertain.
        if key not in self.active:self.active.append(key)
        self.devices[role].perform('output_on',channel=channel)
        self.emit('power_on_attempt',role=role,channel=channel)
    def off(self,role,channel):
        key=(role,channel);inst=self.devices[role]
        inst.perform('output_off',channel=channel)
        verified='get_output_state' in inst.profile['actions'] and inst.perform('get_output_state',channel=channel) is False
        self.emit('shutdown',role=role,channel=channel,verified=verified)
        if not verified: raise RuntimeError(f'Shutdown unverified: {role} CH{channel}')
        if key in self.active:self.active.remove(key)
    def fallback(self):
        errors=[]
        for role,ch in reversed(self.active.copy()):
            try:self.off(role,ch)
            except Exception as e: errors.append(str(e));self.emit('shutdown_unverified',role=role,channel=ch,error=str(e))
        return errors
