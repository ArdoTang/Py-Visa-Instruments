"""Picotest M3500A DMM driver. Manual V1.08, pp. 119-130, 145-162.

Inherits VISA transport, timeouts, exceptions and resource ownership.
USB (USBTMC) and optional GPIB only; no LAN support is claimed.
"""
from __future__ import annotations

from math import isfinite
from common.visa_base import InstrumentError, VisaInstrument


class Picotest_M3500A(VisaInstrument):
    """SCPI interface for the Picotest M3500A 6.5-digit DMM."""

    _FUNCTIONS = {
        'voltage_dc': ('VOLT:DC', (0.1, 1, 10, 100, 1000)),
        'voltage_ac': ('VOLT:AC', (0.1, 1, 10, 100, 750)),
        'current_dc': ('CURR:DC', (0.01, 0.1, 1, 3)),
        'current_ac': ('CURR:AC', (1, 3)),
        'resistance_2w': ('RES', (100, 1000, 10000, 100000, 1e6, 1e7, 1e8)),
        'resistance_4w': ('FRES', (100, 1000, 10000, 100000, 1e6, 1e7, 1e8)),
        'frequency': ('FREQ', None),
        'period': ('PER', None),
        'continuity': ('CONT', None),
        'diode': ('DIOD', None),
        'temperature_rtd': ('TEMP', None),
        'temperature_tc': ('TCO', None),
    }

    def __init__(self, address: str, **kwargs) -> None:
        kwargs.setdefault('write_termination', '\n')
        kwargs.setdefault('read_termination', None)
        super().__init__(address, **kwargs)


    @staticmethod
    def _number(value: float, name: str, low: float, high: float) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f'{name} must be numeric')
        result = float(value)
        if not isfinite(result) or not low <= result <= high:
            raise ValueError(f'{name} must be between {low:g} and {high:g}')
        return result

    @staticmethod
    def _reading(response: str) -> float:
        """Parse one ASCII scientific-notation reading; reject overload sentinel."""
        try:
            value = float(response.strip())
        except ValueError as exc:
            raise InstrumentError(f'Invalid measurement response: {response!r}') from exc
        if not isfinite(value) or abs(value) >= 9.9e37:
            raise InstrumentError(f'Overload or invalid measurement: {response!r}')
        return value

    @classmethod
    def _function(cls, function: str) -> tuple[str, tuple[float, ...] | None]:
        try:
            return cls._FUNCTIONS[function]
        except KeyError as exc:
            raise ValueError(f'Unsupported measurement function: {function}') from exc

    def identify(self) -> str:
        return self.query('*IDN?').strip()

    def measure(self, function: str, *, range_value: float | None = None) -> float:
        """One measurement using MEASure? (manual pp. 145-147).

        range_value selects a documented nominal range. Omitted means the
        instrument's default range/resolution. No resolution is forced.
        """
        command, ranges = self._function(function)
        if range_value is not None:
            if ranges is None:
                raise ValueError(f'Explicit range not supported for {function}')
            v = self._number(range_value, 'range_value', min(ranges), max(ranges))
            if v not in ranges:
                raise ValueError(f'Range must be one of {ranges}')
            return self._reading(self.query(f'MEAS:{command}? {v:g},DEF'))
        return self._reading(self.query(f'MEAS:{command}?'))

    def configure(self, function: str) -> None:
        """Select function without taking a reading (manual pp. 147-149)."""
        command, _ = self._function(function)
        self.write(f'CONF:{command}')

    def read_measurement(self) -> float:
        """Trigger and read one result (manual pp. 120-121)."""
        return self._reading(self.query('READ?'))

    def set_autorange(self, function: str, enabled: bool) -> None:
        """Manual pp. 122-123, 150. Not available for diode/continuity/temp."""
        paths = {
            'voltage_dc': 'VOLT:DC', 'voltage_ac': 'VOLT:AC',
            'current_dc': 'CURR:DC', 'current_ac': 'CURR:AC',
            'resistance_2w': 'RES', 'resistance_4w': 'FRES',
            'frequency': 'FREQ:VOLT', 'period': 'PER:VOLT',
        }
        if function not in paths:
            raise ValueError(f'Autorange unavailable for {function}')
        if type(enabled) is not bool:
            raise ValueError('enabled must be bool')
        self.write(f'SENS:{paths[function]}:RANG:AUTO {"ON" if enabled else "OFF"}')

    def set_nplc(self, function: str, nplc: float) -> None:
        """DCV/DCI/2W/4W only; manual pp. 63, 124, 153."""
        paths = {'voltage_dc': 'VOLT:DC', 'current_dc': 'CURR:DC',
                 'resistance_2w': 'RES', 'resistance_4w': 'FRES'}
        if function not in paths:
            raise ValueError('NPLC only available for DC voltage/current/resistance')
        v = self._number(nplc, 'nplc', 0.02, 10)
        if v not in (0.02, 0.1, 1.0, 10.0):
            raise ValueError('nplc must be 0.02, 0.1, 1 or 10')
        self.write(f'SENS:{paths[function]}:NPLC {v:g}')

    def set_ac_bandwidth(self, hertz: int) -> None:
        """AC filter 3/20/200 Hz, manual pp. 54, 154."""
        if type(hertz) is not int or hertz not in (3, 20, 200):
            raise ValueError('hertz must be 3, 20 or 200')
        self.write(f'SENS:DET:BAND {hertz}')

    def set_trigger_source(self, source: str) -> None:
        """IMMediate, BUS or EXTernal (manual p. 159)."""
        if source not in ('IMMEDIATE', 'BUS', 'EXTERNAL'):
            raise ValueError('source must be IMMEDIATE, BUS or EXTERNAL')
        self.write(f'TRIG:SOUR {source}')

    def set_trigger_delay(self, seconds: float) -> None:
        """0 to 3600 s, manual p. 159."""
        v = self._number(seconds, 'seconds', 0, 3600)
        self.write(f'TRIG:DEL {v:g}')

    def fetch(self) -> list[float]:
        """Fetch buffered readings after INITiate; comma-separated ASCII."""
        response = self.query('FETC?').strip()
        if not response:
            raise InstrumentError('Empty fetch response')
        return [self._reading(item) for item in response.split(',')]

    def initiate(self) -> None:
        """Start buffered acquisition; use fetch() afterwards."""
        self.write('INIT')

    def system_error(self) -> str:
        """Read and remove oldest error from FIFO (manual pp. 131, 161)."""
        return self.query('SYST:ERR?').strip()

    def selected_terminals(self) -> str:
        """Query front/rear input terminals (manual p. 155)."""
        result = self.query('ROUT:TERM?').strip().strip('"').upper()
        if result not in ('FRON', 'REAR'):
            raise InstrumentError(f'Unexpected terminal response: {result!r}')
        return result

    _MODE_MAP = {
        'VDC': 'voltage_dc',
        'VAC': 'voltage_ac',
        'IDC': 'current_dc',
        'IAC': 'current_ac',
        'RES': 'resistance_2w',
        'FRES': 'resistance_4w',
        'FREQ': 'frequency',
        'PER': 'period',
        'CONT': 'continuity',
        'DIOD': 'diode',
        'TEMP': 'temperature_rtd',
        'TCO': 'temperature_tc',
    }

    def setMode(self, mode: str) -> None:
        key = mode.strip().upper()
        if key not in self._MODE_MAP:
            raise ValueError(f'Unsupported mode {mode!r}; choose from {tuple(self._MODE_MAP)}')
        self._mode = self._MODE_MAP[key]
        self.configure(self._mode)

    def get(self) -> float:
        if not getattr(self, '_mode', None):
            raise InstrumentError('Call setMode() before get()')
        return self.read_measurement()
