from unittest.mock import Mock
import pytest
import pyvisa
from visa_base import VisaInstrument, InstrumentError, InstrumentTimeout


def setup_device():
    inst = Mock()
    inst.query.return_value = 'VENDOR,MODEL,SERIAL,VERSION\n'
    inst.read.return_value = 'OK'
    inst.write.return_value = 5
    rm = Mock()
    rm.open_resource.return_value = inst
    rm.list_resources.return_value = ('TCPIP0::host::inst0::INSTR',)
    return VisaInstrument('TCPIP0::host::inst0::INSTR', resource_manager=rm), rm, inst


def test_discover_io_and_external_ownership():
    dev, rm, inst = setup_device()
    assert len(dev.list_resources()) == 1
    with dev:
        assert dev.query('*IDN?').startswith('VENDOR')
        assert dev.write('TEST') == 5
        assert dev.read() == 'OK'
        dev.timeout_ms = 1000
        assert inst.timeout == 1000
    inst.close.assert_called_once()
    rm.close.assert_not_called()


def test_disconnected():
    dev, _, _ = setup_device()
    with pytest.raises(InstrumentError, match='Not connected'):
        dev.read()


def test_connection_failure():
    dev, rm, _ = setup_device()
    rm.open_resource.side_effect = OSError('device missing')
    with pytest.raises(InstrumentError, match='connect'):
        dev.connect()


def test_timeout():
    dev, _, inst = setup_device()
    inst.query.side_effect = pyvisa.errors.VisaIOError(pyvisa.constants.StatusCode.error_timeout)
    with dev:
        with pytest.raises(InstrumentTimeout):
            dev.query('*IDN?')


def test_close_after_context_exception():
    dev, _, inst = setup_device()
    with pytest.raises(ValueError):
        with dev:
            raise ValueError('test')
    inst.close.assert_called_once()
