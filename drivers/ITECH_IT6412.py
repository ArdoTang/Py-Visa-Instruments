"""ITECH IT6412 driver; IT6400 Programming Guide V2.6 (2021), chapters 4-8.

Only device-specific SCPI. VISA lifecycle/timeout/error mapping belong to VisaInstrument.
"""
from __future__ import annotations
from math import isfinite
from common.visa_base import VisaInstrument, InstrumentError


class ITECH_IT6412(VisaInstrument):
    CHANNELS = (1, 2)

    def __init__(self, address: str, **kwargs):
        kwargs.setdefault('read_termination', None)
        kwargs.setdefault('write_termination', '\n')
        super().__init__(address, **kwargs)

    @staticmethod
    def _channel(channel: int) -> int:
        if type(channel) is not int or channel not in (1, 2):
            raise ValueError('channel must be 1 or 2')
        return channel

    @staticmethod
    def _number(value: float, name: str, low: float, high: float) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f'{name} must be numeric')
        result = float(value)
        if not isfinite(result) or not low <= result <= high:
            raise ValueError(f'{name} must be within {low:g}..{high:g}')
        return result

    @staticmethod
    def _parse_number(reply: str) -> float:
        try:
            result = float(reply.strip())
        except (ValueError, AttributeError) as exc:
            raise InstrumentError(f'Invalid numeric reply: {reply!r}') from exc
        if not isfinite(result):
            raise InstrumentError(f'Nonfinite numeric reply: {reply!r}')
        return result

    def _query_number(self, command: str) -> float:
        return self._parse_number(self.query(command))

    def identify(self) -> str:
        return self.query('*IDN?').strip()

    def remote(self) -> None:
        self.write('SYST:REM')

    def local(self) -> None:
        self.write('SYST:LOC')

    def display_channel(self, channel: int) -> None:
        """Front-panel display only, not a command-channel selector (p. 38)."""
        if type(channel) is not int or channel not in (1, 2, 3):
            raise ValueError('display channel must be 1, 2, or 3')
        self.write(f'DISP:CHAN {channel}')

    def set_voltage(self, channel: int, voltage: float) -> None:
        """Positive voltage only; conservative 0..9 V test envelope (p. 71)."""
        ch = self._channel(channel)
        v = self._number(voltage, 'voltage', 0, 9)
        self.write(f'VOLT{ch} {v:g}')

    def get_voltage_setting(self, channel: int) -> float:
        return self._query_number(f'VOLT{self._channel(channel)}?')

    def set_current_limit(self, channel: int, current: float) -> None:
        """Sets source current Iset, not the independent upper-limit register (p. 66)."""
        ch = self._channel(channel)
        v = self._number(current, 'current', 0, 5.05)
        self.write(f'CURR{ch} {v:g}')

    def get_current_setting(self, channel: int) -> float:
        return self._query_number(f'CURR{self._channel(channel)}?')

    def measure_voltage(self, channel: int) -> float:
        """DC output voltage in V; MEASure:VOLTage[n]? (p. 46)."""
        return self._query_number(f'MEAS:VOLT{self._channel(channel)}?')

    def measure_current(self, channel: int) -> float:
        """DC output current in A; MEASure:CURRent[n]? (p. 41)."""
        return self._query_number(f'MEAS:CURR{self._channel(channel)}?')

    def output_on(self, channel: int) -> None:
        self.write(f'OUTP{self._channel(channel)} ON')

    def output_off(self, channel: int) -> None:
        self.write(f'OUTP{self._channel(channel)} OFF')

    def get_output_state(self, channel: int) -> bool:
        result = self.query(f'OUTP{self._channel(channel)}?').strip()
        if result not in ('0', '1'):
            raise InstrumentError(f'Invalid output state: {result!r}')
        return result == '1'

    def set_ovp(self, channel: int, voltage: float) -> None:
        ch = self._channel(channel)
        v = self._number(voltage, 'OVP', 0, 15)
        self.write(f'VOLT{ch}:PROT {v:g}')
        self.write(f'VOLT{ch}:PROT:STAT ON')

    def set_ocp(self, channel: int, enabled: bool = True) -> None:
        """Enable/disable hardware OCP on CC condition (p. 67)."""
        ch = self._channel(channel)
        if type(enabled) is not bool:
            raise ValueError('enabled must be bool')
        self.write(f'CURR{ch}:PROT:STAT {"ON" if enabled else "OFF"}')

    def set_output_coupling(self, enabled: bool) -> None:
        """Independent output switching requires OFF (p. 57)."""
        if type(enabled) is not bool:
            raise ValueError('enabled must be bool')
        self.write(f'INST:COUP:OUTP:STAT {"ON" if enabled else "OFF"}')

    def get_output_coupling(self) -> bool:
        value = self.query('INST:COUP:OUTP:STAT?').strip()
        if value not in ('0', '1'):
            raise InstrumentError(f'Invalid coupling state: {value!r}')
        return value == '1'

    def get_questionable_condition(self) -> int:
        """Live register, OCP CH1 bit2, CH2 bit3 (pp. 8, 25)."""
        return int(self._query_number('STAT:QUES:COND?'))

    def is_ocp_active(self, channel: int) -> bool:
        return bool(self.get_questionable_condition() & (1 << (self._channel(channel) + 1)))

    def get_operation_condition(self) -> int:
        return int(self._query_number('STAT:OPER:COND?'))

    def system_error(self) -> str:
        return self.query('SYST:ERR?').strip()

    def emergency_off(self) -> None:
        """Best effort, CH2 then CH1; raise if either write fails."""
        errors = []
        for channel in (2, 1):
            try:
                self.output_off(channel)
            except Exception as exc:
                errors.append(f'CH{channel}: {exc}')
        if errors:
            raise InstrumentError('Output shutdown not confirmed: ' + '; '.join(errors))

        # --- 簡短易讀別名 ---
    def set_Voltage(self, channel: int, voltage: float) -> None:
        self.set_voltage(channel, voltage)

    def set_Current(self, channel: int, current: float) -> None:
        self.set_current_limit(channel, current)

    def get_Voltage(self, channel: int) -> float:
        return self.measure_voltage(channel)

    def get_Current(self, channel: int) -> float:
        return self.measure_current(channel)

    def on(self, channel: int) -> None:
        self.output_on(channel)

    def off(self, channel: int) -> None:
        self.output_off(channel)

