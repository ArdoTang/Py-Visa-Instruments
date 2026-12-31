"""Offline unit tests for app.gui.profile_verifier."""
import unittest

from app.gui.profile_verifier import build_trimmed_profile, verify_profile_on_hardware


class _FakeInstrument:
    def __init__(self, idn: str, err_map: dict | None = None):
        self.idn = idn
        self.err_map = err_map or {}
        self._inst = object()
        self._last_cmd = ''
        self._pending_err = list()
        self.sent = list()
        self.closed = False

    def connect(self):
        return self

    def write(self, cmd: str):
        self.sent.append(cmd)
        self._last_cmd = cmd
        if cmd in self.err_map:
            self._pending_err.append(self.err_map[cmd])

    def query(self, cmd: str) -> str:
        self.sent.append(cmd)
        if cmd == '*IDN?':
            return self.idn
        if cmd == 'SYST:ERR?':
            return self._pending_err.pop(0) if self._pending_err else '0,"No error"'
        if cmd in self.err_map:
            self._pending_err.append(self.err_map[cmd])
        return '1.23'

    def perform(self, action: str, **params):
        self.sent.append(f'PERFORM:{action}:{params}')
        if action == 'bad_query':
            self._pending_err.append('-113,"Undefined header"')
            return '0'
        if action == 'get_output_state':
            return False
        if action == 'measure_voltage':
            return 3.3
        return 'OK'

    def close(self):
        self.closed = True
        self._inst = None


class ProfileVerifierTests(unittest.TestCase):
    def test_model_mismatch_aborts_and_resets(self):
        profile = {
            'schema_version': 1,
            'vendor': 'ITECH',
            'model': 'IT6412',
            'channels': list(range(1, 3)),
            'actions': {'identify': {'query': '*IDN?', 'response': 'str', 'unit': ''}},
        }
        fake = _FakeInstrument('PICOTEST,M3500A,12345,1.0')
        with self.assertRaises(RuntimeError):
            verify_profile_on_hardware(
                'USB0::TEST::INSTR',
                profile,
                list(('identify',)),
                instrument_factory=lambda _a, _p: fake,
            )
        self.assertIn('*RST', fake.sent)
        self.assertTrue(fake.closed)

    def test_channel_sweep_and_trimmed_driver(self):
        profile = {
            'schema_version': 1,
            'vendor': 'ITECH',
            'model': 'IT6412',
            'channels': list(range(1, 3)),
            'actions': {
                'measure_voltage': {
                    'query': 'MEAS:VOLT{channel}?',
                    'response': 'float',
                    'unit': 'V',
                },
                'bad_query': {
                    'query': 'MEAS:BAD{channel}?',
                    'response': 'float',
                    'unit': 'V',
                },
                'set_voltage': {
                    'command': 'VOLT{channel} {value}',
                    'value': {'minimum': 0, 'maximum': 9, 'unit': 'V'},
                    'readback': 'bad_query',
                },
            },
        }
        fake = _FakeInstrument('ITECH,it6412,8024,1.0')
        summary = verify_profile_on_hardware(
            'USB0::TEST::INSTR',
            profile,
            list(('measure_voltage', 'bad_query', 'set_voltage')),
            instrument_factory=lambda _a, _p: fake,
        )
        self.assertEqual(summary.get('supported'), list(('measure_voltage', 'set_voltage')))
        self.assertEqual(summary.get('unsupported'), list(('bad_query',)))
        self.assertIn('*CLS', fake.sent)
        self.assertIn('*RST', fake.sent)
        self.assertTrue(fake.closed)

        trimmed = build_trimmed_profile(profile, set(summary.get('supported')))
        self.assertEqual(set(trimmed.get('actions').keys()), {'measure_voltage', 'set_voltage'})
        self.assertNotIn('readback', trimmed.get('actions').get('set_voltage'))


if __name__ == '__main__':
    unittest.main()
