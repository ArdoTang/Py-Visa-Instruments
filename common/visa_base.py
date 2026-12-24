"""Cross-platform, message-based PyVISA instrument wrapper."""
from __future__ import annotations

import os
import sys
from typing import Any
import pyvisa
from pyvisa.errors import VisaIOError

if os.name == 'nt':
    os.system('')

RED = '\033[1;31m'
GREEN = '\033[1;32m'
YELLOW = '\033[1;33m'
CYAN = '\033[1;36m'
RESET = '\033[0m'


def colorize(text: object, color: str) -> str:
    """Wrap text in ANSI color codes when stdout is an interactive TTY."""
    raw = str(text)
    if not sys.stdout.isatty():
        return raw
    return f'{color}{raw}{RESET}'


class InstrumentError(RuntimeError):
    """Instrument setup or communication failed."""


class InstrumentTimeout(InstrumentError):
    """A VISA operation timed out."""


class VisaInstrument:
    def __init__(
        self,
        address: str,
        *,
        backend: str | None = None,
        resource_manager: Any | None = None,
        timeout_ms: int = 5000,
        read_termination: str | None = None,
        write_termination: str | None = None,
    ) -> None:
        if not address.strip():
            raise ValueError('VISA address must not be empty')
        if timeout_ms < 1:
            raise ValueError('timeout_ms must be >= 1')
        if resource_manager is not None and backend is not None:
            raise ValueError('Specify backend or resource_manager, not both')
        self.address = address
        self.backend = backend
        self._rm = resource_manager
        self._owns_rm = False
        self._inst: Any | None = None
        self._timeout_ms = timeout_ms
        self.read_termination = read_termination
        self.write_termination = write_termination

    def _manager(self) -> Any:
        if self._rm is None:
            try:
                self._rm = pyvisa.ResourceManager(self.backend or '')
                self._owns_rm = True
            except Exception as exc:
                raise InstrumentError(f'Cannot initialize VISA backend: {exc}') from exc
        return self._rm

    def list_resources(self, pattern: str = '?*') -> tuple[str, ...]:
        try:
            return tuple(self._manager().list_resources(pattern))
        except Exception as exc:
            self._raise_io('resource discovery', exc)

    def connect(self) -> VisaInstrument:
        if self._inst is not None:
            return self
        try:
            inst = self._manager().open_resource(self.address)
            try:
                inst.timeout = self._timeout_ms
                if self.read_termination is not None:
                    inst.read_termination = self.read_termination
                if self.write_termination is not None:
                    inst.write_termination = self.write_termination
            except Exception:
                inst.close()
                raise
            self._inst = inst
            return self
        except Exception as exc:
            self._raise_io(f'connect {self.address}', exc)

    @property
    def timeout_ms(self) -> int:
        return self._timeout_ms

    @timeout_ms.setter
    def timeout_ms(self, value: int) -> None:
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError('timeout_ms must be a positive integer')
        if self._inst is not None:
            try:
                self._inst.timeout = value
            except Exception as exc:
                self._raise_io('set timeout', exc)
        self._timeout_ms = value

    def _connected(self) -> Any:
        if self._inst is None:
            raise InstrumentError('Not connected; call connect() first')
        return self._inst

    @staticmethod
    def _raise_io(operation: str, exc: Exception) -> None:
        if isinstance(exc, VisaIOError) and exc.error_code == pyvisa.constants.StatusCode.error_timeout:
            raise InstrumentTimeout(f'{operation}: VISA timeout: {exc}') from exc
        raise InstrumentError(f'{operation}: {exc}') from exc

    def write(self, command: str) -> int:
        try:
            return self._connected().write(command)
        except InstrumentError:
            raise
        except Exception as exc:
            self._raise_io('write', exc)

    def read(self) -> str:
        try:
            return self._connected().read()
        except InstrumentError:
            raise
        except Exception as exc:
            self._raise_io('read', exc)

    def query(self, command: str) -> str:
        try:
            return self._connected().query(command)
        except InstrumentError:
            raise
        except Exception as exc:
            self._raise_io('query', exc)

    def close(self) -> None:
        errors: list[Exception] = []
        inst, self._inst = self._inst, None
        if inst is not None:
            try:
                inst.close()
            except Exception as exc:
                errors.append(exc)
        if self._owns_rm:
            rm, self._rm = self._rm, None
            self._owns_rm = False
            if rm is not None:
                try:
                    rm.close()
                except Exception as exc:
                    errors.append(exc)
        if errors:
            self._raise_io('close', errors[0])

    def __enter__(self) -> VisaInstrument:
        return self.connect()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        try:
            self.close()
        except InstrumentError:
            if exc_type is None:
                raise
        return False
