"""Experimental IT6412 driver based on a third-party, mixed-model SCPI list.

NOT manufacturer verified. Output-changing methods require explicit
allow_unverified_commands=True. No guarantee of safe hardware shutdown.
"""
from __future__ import annotations
from math import isfinite
from common.visa_base import VisaInstrument, InstrumentError

REFERENCE = 'https://github.com/jvanderberg/visa-ts/blob/main/docs/drivers/psu/itech_it6000_scpi_reference.md'

class UnverifiedCommandError(RuntimeError):
    pass

class ITECH_IT6412(VisaInstrument):
    CHANNELS = (1, 2)
    def __init__(self, address: str, *, allow_unverified_commands: bool = False, **kwargs):
        super().__init__(address, **kwargs)
        self.allow_unverified_commands = allow_unverified_commands

    @staticmethod
    def _channel(channel: int) -> int:
        if type(channel) is not int or channel not in (1, 2):
            raise ValueError('channel must be 1 or 2')
        return channel

    @staticmethod
    def _value(value: float, label: str, minimum: float, maximum: float, *, inclusive_max=True) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f'{label} must be numeric')
        v = float(value)
        if not isfinite(v) or v < minimum or (v > maximum if inclusive_max else v >= maximum):
            raise ValueError(f'{label} outside allowed operating envelope')
        return v

    def _permit(self):
        if not self.allow_unverified_commands:
            raise UnverifiedCommandError('Third-party IT6412 SCPI unverified; opt in explicitly')

    def identify(self) -> str:
        return self.query('*IDN?').strip()

    def select_channel(self, channel: int) -> None:
        self._channel(channel)
        self._permit()
        self.write(f'INST:NSEL {channel}')

    def _channel_write(self, channel: int, command: str) -> None:
        self._channel(channel)
        self._permit()
        self.select_channel(channel)
        self.write(command)

    def _channel_query(self, channel: int, command: str) -> str:
        self._channel(channel)
        self._permit()
        self.select_channel(channel)
        return self.query(command).strip()

    def set_voltage(self, channel: int, voltage: float) -> None:
        v = self._value(voltage, 'voltage', 0, 9)
        self._channel_write(channel, f'VOLT {v:g}')

    def set_current_limit(self, channel: int, current: float) -> None:
        v = self._value(current, 'current', 0, 5, inclusive_max=False)
        self._channel_write(channel, f'CURR {v:g}')

    def get_voltage_setting(self, channel: int) -> float:
        return float(self._channel_query(channel, 'VOLT?'))

    def measure_voltage(self, channel: int) -> float:
        return float(self._channel_query(channel, 'MEAS:VOLT?'))

    def measure_current(self, channel: int) -> float:
        return float(self._channel_query(channel, 'MEAS:CURR?'))

    def output_on(self, channel: int) -> None:
        self._channel_write(channel, 'OUTP ON')

    def output_off(self, channel: int) -> None:
        self._channel_write(channel, 'OUTP OFF')

    def get_output_state(self, channel: int) -> bool:
        value = self._channel_query(channel, 'OUTP?')
        if value not in ('0', '1'):
            raise InstrumentError(f'Unexpected output state: {value!r}')
        return value == '1'

    def set_ovp(self, channel: int, voltage: float) -> None:
        # User-defined policy for positive-voltage operation; not instrument rating.
        v = self._value(voltage, 'OVP', 0, 9)
        self._channel_write(channel, f'VOLT:PROT {v:g}')
        self._channel_write(channel, 'VOLT:PROT:STAT ON')

    def set_ocp(self, channel: int, current: float) -> None:
        v = self._value(current, 'OCP', 0, 5, inclusive_max=False)
        self._channel_write(channel, f'CURR:PROT {v:g}')
        self._channel_write(channel, 'CURR:PROT:STAT ON')

    def emergency_off(self) -> None:
        """Best-effort attempts on both channels, raises on ANY failure.

        Does not prove hardware outputs are off. Verify externally.
        """
        self._permit()
        failures = []
        for channel in self.CHANNELS:
            try:
                self.output_off(channel)
            except Exception as exc:
                failures.append(f'CH{channel}: {exc}')
        if failures:
            raise InstrumentError('Shutdown NOT confirmed: ' + '; '.join(failures))
