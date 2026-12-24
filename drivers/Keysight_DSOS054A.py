"""Driver for Keysight Infiniium S-Series oscilloscope (DSOS054A)."""
from __future__ import annotations

import math
import time
from typing import Any
from common.visa_base import InstrumentError, InstrumentTimeout, VisaInstrument

_INFINITY_THRESHOLD = 9.9e37
_VALID_INPUT_MODES = {'DC', 'DC50', 'DCFIFTY', 'AC', 'LFR1', 'LFR2'}
_VALID_ACQ_MODES = {'ETIME', 'RTIME', 'PDETECT', 'HRESOLUTION', 'SEGMENTED', 'SEGPDETECT', 'SEGHRES'}
_VALID_SLOPES = {'POSITIVE', 'NEGATIVE', 'EITHER'}
_VALID_SWEEPS = {'AUTO', 'TRIGGERED', 'SINGLE'}


class Keysight_DSOS054A(VisaInstrument):
    """SCPI wrapper for Keysight Infiniium S-Series (DSOS054A, 4 analog channels)."""

    def __init__(
        self,
        address: str,
        *,
        backend: str | None = None,
        resource_manager: Any | None = None,
        timeout_ms: int = 10000,
        read_termination: str | None = None,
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

    def connect(self) -> Keysight_DSOS054A:
        super().connect()
        self.write(':SYSTem:HEADer OFF')
        return self

    @staticmethod
    def _check_channel(channel: int) -> int:
        if isinstance(channel, bool) or channel not in (1, 2, 3, 4):
            raise ValueError(f'Channel must be 1..4, got {channel!r}')
        return channel

    @staticmethod
    def _parse_float(raw: str) -> float:
        first = raw.strip().split(',')[0].strip()
        value = float(first)
        if abs(value) >= _INFINITY_THRESHOLD:
            return math.nan
        return value

    def idn(self) -> str:
        return self.query('*IDN?').strip()

    def clear_status(self) -> None:
        self.write('*CLS')

    def reset(self) -> None:
        self.write('*RST')
        self.write(':SYSTem:HEADer OFF')

    def autoscale(self) -> None:
        self.write(':AUToscale')

    def check_errors(self) -> list[str]:
        errors: list[str] = []
        for _ in range(30):
            resp = self.query(':SYSTem:ERRor? STRing').strip()
            if not resp or resp.startswith('0,'):
                break
            errors.append(resp)
        return errors

    def run(self) -> None:
        self.write(':RUN')

    def stop(self) -> None:
        self.write(':STOP')

    def single(self, *, wait: bool = True, timeout_s: float = 15.0, poll_s: float = 0.05) -> None:
        """Start a single acquisition and optionally wait via :PDER? (not *OPC?)."""
        self.write('*CLS')
        self.write(':SINGle')
        if not wait:
            return
        deadline = time.perf_counter() + timeout_s
        while True:
            if int(float(self.query(':PDER?').strip())) == 1:
                return
            if time.perf_counter() >= deadline:
                raise InstrumentTimeout(f'single acquisition timed out after {timeout_s}s')
            time.sleep(poll_s)

    def digitize(self, *channels: int) -> None:
        """Blocking acquisition using :DIGitize."""
        if channels:
            sources = ','.join(f'CHANnel{self._check_channel(ch)}' for ch in channels)
            self.write(f':DIGitize {sources}')
        else:
            self.write(':DIGitize')

    def set_channel_display(self, channel: int, enabled: bool) -> None:
        ch = self._check_channel(channel)
        self.write(f':CHANnel{ch}:DISPlay {"ON" if enabled else "OFF"}')

    def set_channel_scale(self, channel: int, volts_per_div: float) -> None:
        ch = self._check_channel(channel)
        if volts_per_div <= 0:
            raise ValueError('volts_per_div must be > 0')
        self.write(f':CHANnel{ch}:SCALe {volts_per_div:.6E}')

    def get_channel_scale(self, channel: int) -> float:
        ch = self._check_channel(channel)
        return self._parse_float(self.query(f':CHANnel{ch}:SCALe?'))

    def set_channel_range(self, channel: int, full_scale_v: float) -> None:
        ch = self._check_channel(channel)
        if full_scale_v <= 0:
            raise ValueError('full_scale_v must be > 0')
        self.write(f':CHANnel{ch}:RANGe {full_scale_v:.6E}')

    def set_channel_offset(self, channel: int, offset_v: float) -> None:
        ch = self._check_channel(channel)
        self.write(f':CHANnel{ch}:OFFSet {offset_v:.6E}')

    def get_channel_offset(self, channel: int) -> float:
        ch = self._check_channel(channel)
        return self._parse_float(self.query(f':CHANnel{ch}:OFFSet?'))

    def set_input_mode(self, channel: int, mode: str = 'DC') -> None:
        """Set S-Series input coupling/impedance: DC, DC50, AC, LFR1, LFR2."""
        ch = self._check_channel(channel)
        token = mode.strip().upper()
        if token not in _VALID_INPUT_MODES:
            raise ValueError(f'Unsupported input mode {mode!r}')
        self.write(f':CHANnel{ch}:INPut {token}')

    def set_bandwidth_limit(self, channel: int, limit_hz: float | None) -> None:
        """S-Series channel filter: None (OFF), 20e6 (20 MHz), or 200e6 (200 MHz)."""
        ch = self._check_channel(channel)
        if limit_hz is None or limit_hz == 0:
            self.write(f':CHANnel{ch}:BWLimit OFF')
        elif limit_hz in (20e6, 200e6):
            self.write(f':CHANnel{ch}:BWLimit {limit_hz:.0E}')
        else:
            raise ValueError('DSOS054A supports None (OFF), 20e6, or 200e6 for channel BWLimit')

    def set_probe_attenuation(self, ratio: float, channel: int) -> None:
        """Configure user-defined voltage probe attenuation ratio (version >= 6.73)."""
        ch = self._check_channel(channel)
        if not (0.0001 <= ratio <= 1000.0):
            raise ValueError('Probe ratio must be between 0.0001 and 1000')
        self.write(f':CHANnel{ch}:PROBe:USER VOLTage,RATio,{ratio:g}')

    def set_timebase_scale(self, sec_per_div: float) -> None:
        if sec_per_div <= 0:
            raise ValueError('sec_per_div must be > 0')
        self.write(f':TIMebase:SCALe {sec_per_div:.6E}')

    def get_timebase_scale(self) -> float:
        return self._parse_float(self.query(':TIMebase:SCALe?'))

    def set_timebase_range(self, full_scale_s: float) -> None:
        if full_scale_s <= 0:
            raise ValueError('full_scale_s must be > 0')
        self.write(f':TIMebase:RANGe {full_scale_s:.6E}')

    def set_timebase_position(self, position_s: float) -> None:
        self.write(f':TIMebase:POSition {position_s:.6E}')

    def set_acquire_mode(self, mode: str = 'RTIMe') -> None:
        token = mode.strip()
        if token.upper() not in _VALID_ACQ_MODES:
            raise ValueError(f'Unsupported acquire mode {mode!r}')
        self.write(f':ACQuire:MODE {token}')

    def set_sample_rate(self, rate_sps: float | str = 'AUTO') -> None:
        if isinstance(rate_sps, str):
            token = rate_sps.strip().upper()
            if token not in {'AUTO', 'MAX'}:
                raise ValueError(f'Invalid sample rate token {rate_sps!r}')
            self.write(f':ACQuire:SRATe:ANALog {token}')
        else:
            self.write(f':ACQuire:SRATe:ANALog {rate_sps:.6E}')

    def set_memory_depth(self, points: int | str = 'AUTO') -> None:
        if isinstance(points, str):
            if points.strip().upper() != 'AUTO':
                raise ValueError(f'Invalid memory depth token {points!r}')
            self.write(':ACQuire:POINts:ANALog AUTO')
        else:
            self.write(f':ACQuire:POINts:ANALog {int(points)}')

    def set_average(self, count: int | None) -> None:
        if count is None or count <= 1:
            self.write(':ACQuire:AVERage OFF')
            return
        if not (2 <= count <= 65534):
            raise ValueError('Average count must be 2..65534')
        self.write(':ACQuire:AVERage ON')
        self.write(f':ACQuire:AVERage:COUNt {count}')

    def configure_edge_trigger(
        self,
        channel: int,
        level_v: float,
        *,
        slope: str = 'POSitive',
        sweep: str = 'TRIGgered',
    ) -> None:
        ch = self._check_channel(channel)
        slope_token = slope.strip()
        sweep_token = sweep.strip()
        if slope_token.upper() not in _VALID_SLOPES:
            raise ValueError(f'Unsupported trigger slope {slope!r}')
        if sweep_token.upper() not in _VALID_SWEEPS:
            raise ValueError(f'Unsupported trigger sweep {sweep!r}')
        self.write(':TRIGger:MODE EDGE')
        self.write(f':TRIGger:EDGE:SOURce CHANnel{ch}')
        self.write(f':TRIGger:EDGE:SLOPe {slope_token}')
        self.write(f':TRIGger:LEVel CHANnel{ch},{level_v:.6E}')
        self.write(f':TRIGger:SWEep {sweep_token}')

    def clear_measurements(self) -> None:
        self.write(':MEASure:CLEar')

    def _query_meas(self, cmd: str, channel: int) -> float:
        ch = self._check_channel(channel)
        try:
            return self._parse_float(self.query(f'{cmd}? CHANnel{ch}'))
        except ValueError as exc:
            raise InstrumentError(f'Invalid measurement response for {cmd} CH{ch}: {exc}') from exc

    def measure_vpp(self, channel: int) -> float:
        return self._query_meas(':MEASure:VPP', channel)

    def measure_vmax(self, channel: int) -> float:
        return self._query_meas(':MEASure:VMAX', channel)

    def measure_vmin(self, channel: int) -> float:
        return self._query_meas(':MEASure:VMIN', channel)

    def measure_vavg(self, channel: int, scope: str = 'DISPlay') -> float:
        ch = self._check_channel(channel)
        return self._parse_float(self.query(f':MEASure:VAVerage? {scope},CHANnel{ch}'))

    def measure_vrms(self, channel: int, coupling: str = 'AC', scope: str = 'DISPlay') -> float:
        ch = self._check_channel(channel)
        return self._parse_float(self.query(f':MEASure:VRMS? {scope},{coupling},CHANnel{ch},VOLT'))

    def measure_frequency(self, channel: int) -> float:
        return self._query_meas(':MEASure:FREQuency', channel)

    def measure_period(self, channel: int) -> float:
        return self._query_meas(':MEASure:PERiod', channel)

    def measure_duty_cycle(self, channel: int) -> float:
        return self._query_meas(':MEASure:DUTYcycle', channel)

    def measure_rise_time(self, channel: int) -> float:
        return self._query_meas(':MEASure:RISetime', channel)

    def measure_fall_time(self, channel: int) -> float:
        return self._query_meas(':MEASure:FALLtime', channel)

    set_Display = set_channel_display
    set_Scale = set_channel_scale
    set_Offset = set_channel_offset
    set_Input = set_input_mode
    set_Timebase = set_timebase_scale
    set_EdgeTrigger = configure_edge_trigger
    get_Vpp = measure_vpp
    get_Vmax = measure_vmax
    get_Vmin = measure_vmin
    get_Vavg = measure_vavg
    get_Vrms = measure_vrms
    get_Freq = measure_frequency
    get_Period = measure_period
    get_Duty = measure_duty_cycle
    get_Rise = measure_rise_time
    get_Fall = measure_fall_time
