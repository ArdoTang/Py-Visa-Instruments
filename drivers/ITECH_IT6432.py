"""Driver for ITECH IT6400 series bipolar DC power supply / battery simulator (IT6432)."""
from __future__ import annotations

from typing import Any
from common.visa_base import VisaInstrument

_VALID_OUTPUT_RANGES = {'LOW', 'HIGH'}
_VALID_OUTPUT_SPEEDS = {'NORMAL', 'FAST', 'TIME'}
_VALID_COMP_MODES = {'LLOCAL', 'LREMOTE', 'HLOCAL', 'HREMOTE'}
_VALID_RELAY_MODES = {'BATTERY', 'NORMAL'}
_VALID_DETECTORS = {'ACDC', 'DC'}
_VALID_SENSE_CURR_MODES = {'AUTO', 'HIGH'}
_VALID_BATTERY_MODES = {'CHARGE', 'DISCHARGE', 'SIMULATOR'}


class ITECH_IT6432(VisaInstrument):
    """SCPI wrapper for ITECH IT6432 (Series IT6400 Programming Guide V2.6, CH1/CH2)."""

    def __init__(
        self,
        address: str,
        *,
        backend: str | None = None,
        resource_manager: Any | None = None,
        timeout_ms: int = 10000,
        read_termination: str | None = '\n',
        write_termination: str | None = '\n',
    ) -> None:
        super().__init__(
            address,
            backend=backend,
            resource_manager=resource_manager,
            timeout_ms=timeout_ms,
            read_termination=read_termination,
            write_termination=write_termination,
        )

    def connect(self) -> ITECH_IT6432:
        super().connect()
        self.write('SYSTem:REMote')
        return self

    @staticmethod
    def _ch_suffix(channel: int) -> str:
        if isinstance(channel, bool) or channel not in (1, 2):
            raise ValueError(f'Channel must be 1 or 2, got {channel!r}')
        return '' if channel == 1 else '2'

    @staticmethod
    def _parse_bool(raw: str) -> bool:
        token = raw.strip().upper()
        if token in {'1', 'ON'}:
            return True
        if token in {'0', 'OFF'}:
            return False
        raise ValueError(f'Unexpected boolean response: {raw!r}')

    @staticmethod
    def _parse_float(raw: str) -> float:
        return float(raw.strip().split(',')[0].strip())

    def idn(self) -> str:
        return self.query('*IDN?').strip()

    def clear_status(self) -> None:
        self.write('*CLS')

    def reset(self) -> None:
        self.write('*RST')
        self.write('SYSTem:REMote')

    def set_remote(self) -> None:
        self.write('SYSTem:REMote')

    def set_local(self) -> None:
        self.write('SYSTem:LOCal')

    def set_rwlock(self) -> None:
        self.write('SYSTem:RWLock')

    def check_errors(self) -> list[str]:
        errors: list[str] = []
        for _ in range(30):
            resp = self.query('SYSTem:ERRor?').strip()
            if not resp or resp.startswith('0,'):
                break
            errors.append(resp)
        return errors

    def set_output(self, enabled: bool, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'OUTPut{suffix}:STATe {"ON" if enabled else "OFF"}')

    def get_output(self, channel: int = 1) -> bool:
        suffix = self._ch_suffix(channel)
        return self._parse_bool(self.query(f'OUTPut{suffix}:STATe?'))

    def all_outputs_off(self) -> None:
        for ch in (2, 1):
            self.set_output(False, ch)

    def set_coupled_output(self, enabled: bool) -> None:
        self.write(f'INSTrument:COUPle:OUTPut:STATe {"ON" if enabled else "OFF"}')

    def set_voltage(self, voltage_v: float, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'SOURce:VOLTage{suffix}:LEVel:IMMediate:AMPLitude {voltage_v:.6g}')

    def get_voltage_setpoint(self, channel: int = 1) -> float:
        suffix = self._ch_suffix(channel)
        return self._parse_float(self.query(f'SOURce:VOLTage{suffix}:LEVel:IMMediate:AMPLitude?'))

    def set_current(self, current_a: float, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'SOURce:CURRent{suffix}:LEVel:IMMediate:AMPLitude {current_a:.6g}')

    def get_current_setpoint(self, channel: int = 1) -> float:
        suffix = self._ch_suffix(channel)
        return self._parse_float(self.query(f'SOURce:CURRent{suffix}:LEVel:IMMediate:AMPLitude?'))

    def configure_rail(
        self,
        channel: int,
        voltage_v: float,
        current_a: float,
        *,
        ovp_v: float | None = None,
        ocp_enabled: bool | None = None,
    ) -> None:
        self.set_voltage(voltage_v, channel)
        self.set_current(current_a, channel)
        if ovp_v is not None:
            self.set_ovp(ovp_v, channel, enabled=True)
        if ocp_enabled is not None:
            self.set_ocp_state(ocp_enabled, channel)

    def set_resistance(self, ohms: float, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        if not (0.0 <= ohms <= 1.0):
            raise ValueError('Internal resistance must be between 0 and 1 ohm')
        self.write(f'SOURce:RESistance{suffix}:LEVel:IMMediate:AMPLitude {ohms:.6g}')

    def set_ovp(self, voltage_v: float, channel: int = 1, *, enabled: bool = True) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'VOLTage{suffix}:PROTection {voltage_v:.6g}')
        self.write(f'SOURce:VOLTage{suffix}:PROTection:STATe {"ON" if enabled else "OFF"}')

    def get_ovp(self, channel: int = 1) -> float:
        suffix = self._ch_suffix(channel)
        return self._parse_float(self.query(f'VOLTage{suffix}:PROTection?'))

    def get_ovp_state(self, channel: int = 1) -> bool:
        suffix = self._ch_suffix(channel)
        return self._parse_bool(self.query(f'SOURce:VOLTage{suffix}:PROTection:STATe?'))

    def set_ocp_state(self, enabled: bool, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'SOURce:CURRent{suffix}:PROTection:STATe {"ON" if enabled else "OFF"}')

    def get_ocp_state(self, channel: int = 1) -> bool:
        suffix = self._ch_suffix(channel)
        return self._parse_bool(self.query(f'SOURce:CURRent{suffix}:PROTection:STATe?'))

    def set_ocp_delay(self, delay_s: float, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        if not (0.0 <= delay_s <= 60.0):
            raise ValueError('OCP protection delay must be between 0 and 60 seconds')
        self.write(f'OUTPut{suffix}:PROTection:DELay {delay_s:.6g}')

    def clear_protection(self) -> None:
        self.write('OUTPut:PROTection:CLEar')

    def set_voltage_limit(self, limit_v: float, channel: int = 1, *, enabled: bool = True) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'VOLTage{suffix}:LIMit {limit_v:.6g}')
        self.write(f'SOURce:VOLTage{suffix}:LIMit:STATe {"ON" if enabled else "OFF"}')

    def set_current_limit(self, limit_a: float, channel: int = 1, *, enabled: bool = True) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'CURRent{suffix}:LIMit {limit_a:.6g}')
        self.write(f'SOURce:CURRent{suffix}:LIMit:STATe {"ON" if enabled else "OFF"}')

    def set_output_range(self, range_name: str, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        token = range_name.strip().upper()
        if token not in _VALID_OUTPUT_RANGES:
            raise ValueError(f'Unsupported range {range_name!r}; expected LOW or HIGH')
        self.write(f'OUTPut{suffix}:VOLTage:DC:RANGe {token}')

    def set_output_speed(self, speed: str, channel: int = 1, *, time_s: float | None = None) -> None:
        suffix = self._ch_suffix(channel)
        token = speed.strip().upper()
        if token not in _VALID_OUTPUT_SPEEDS:
            raise ValueError(f'Unsupported speed {speed!r}; expected NORMal, FAST, or TIME')
        self.write(f'OUTPut{suffix}:SPEed {token}')
        if time_s is not None:
            if not (0.001 <= time_s <= 86400.0):
                raise ValueError('Output speed time must be 0.001..86400 seconds')
            self.write(f'OUTPut{suffix}:SPEed:TIME {time_s:.6g}')

    def set_compensation_mode(self, mode: str, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        token = mode.strip().upper()
        if token not in _VALID_COMP_MODES:
            raise ValueError(f'Unsupported compensation mode {mode!r}')
        self.write(f'OUTPut{suffix}:COMPensation:MODE {token}')

    def set_relay_mode(self, mode: str) -> None:
        """Set CH1 output relay mode (BATTery or NORMal; supported on CH1 only)."""
        token = mode.strip().upper()
        if token not in _VALID_RELAY_MODES:
            raise ValueError(f'Unsupported relay mode {mode!r}; expected BATTery or NORMal')
        self.write(f'OUTPut:RELay:MODE {token}')

    def set_output_delay(self, delay_s: float, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        if not (0.0 <= delay_s <= 999.999):
            raise ValueError('Output delay must be 0..999.999 seconds')
        self.write(f'OUTPut{suffix}:DELay {delay_s:.6g}')

    def set_current_detector(self, detector: str, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        token = detector.strip().upper()
        if token not in _VALID_DETECTORS:
            raise ValueError(f'Unsupported detector {detector!r}; expected ACDC or DC')
        self.write(f'SENSe:CURRent{suffix}:DETector {token}')

    def set_current_sense_mode(self, mode: str, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        token = mode.strip().upper()
        if token not in _VALID_SENSE_CURR_MODES:
            raise ValueError(f'Unsupported sense current mode {mode!r}; expected AUTO or HIGH')
        self.write(f'SENSe{suffix}:CURRent:MODE {token}')

    def measure_voltage(self, channel: int = 1, *, acdc_rms: bool = False) -> float:
        suffix = self._ch_suffix(channel)
        tail = ':ACDC?' if acdc_rms else '?'
        return self._parse_float(self.query(f'MEASure:VOLTage{suffix}{tail}'))

    def measure_current(self, channel: int = 1, *, acdc_rms: bool = False) -> float:
        suffix = self._ch_suffix(channel)
        tail = ':ACDC?' if acdc_rms else '?'
        return self._parse_float(self.query(f'MEASure:CURRent{suffix}{tail}'))

    def measure_power(self, channel: int = 1) -> float:
        suffix = self._ch_suffix(channel)
        return self._parse_float(self.query(f'MEASure:SCALar:POWer{suffix}:DC?'))

    def measure_dvm(self, channel: int = 1, *, acdc_rms: bool = False) -> float:
        suffix = self._ch_suffix(channel)
        tail = ':ACDC?' if acdc_rms else '?'
        return self._parse_float(self.query(f'MEASure:DVM{suffix}{tail}'))

    def fetch_voltage(self, channel: int = 1, *, acdc_rms: bool = False) -> float:
        suffix = self._ch_suffix(channel)
        tail = ':ACDC?' if acdc_rms else '?'
        return self._parse_float(self.query(f'FETCh:VOLTage{suffix}{tail}'))

    def fetch_current(self, channel: int = 1, *, acdc_rms: bool = False) -> float:
        suffix = self._ch_suffix(channel)
        tail = ':ACDC?' if acdc_rms else '?'
        return self._parse_float(self.query(f'FETCh:CURRent{suffix}{tail}'))

    def set_battery_mode(self, mode: str, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        token = mode.strip().upper()
        if token not in _VALID_BATTERY_MODES:
            raise ValueError(f'Unsupported battery mode {mode!r}')
        self.write(f'BATTery{suffix}:MODE {token}')

    def start_battery(self, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'BATTery{suffix}:STARt')

    def stop_battery(self, channel: int = 1) -> None:
        suffix = self._ch_suffix(channel)
        self.write(f'BATTery{suffix}:STOP')

    set_Output = set_output
    get_Output = get_output
    set_Volt = set_voltage
    set_Curr = set_current
    set_OVP = set_ovp
    set_OCP = set_ocp_state
    clear_Prot = clear_protection
    get_Volt = measure_voltage
    get_Curr = measure_current
    get_Power = measure_power
    get_DVM = measure_dvm
