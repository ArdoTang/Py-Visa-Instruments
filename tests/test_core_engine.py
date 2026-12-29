import tempfile
import unittest
from pathlib import Path
from app.core.criteria_engine import evaluate
from app.core.instrument_driver import Instrument, UnsupportedAction, load_profile
from app.core.log_manager import write_customer
from app.core.safety_manager import SafetyManager


class Tests(unittest.TestCase):
    def test_criteria(self):
        self.assertEqual(evaluate(0.9, {'type': 'range', 'minimum': 0.8, 'maximum': 0.9}), 'PASS')
        self.assertEqual(evaluate(1, {'type': 'maximum', 'maximum': 0.5}), 'FAIL')
        self.assertEqual(evaluate(1, None), 'N/A')

    def test_profile(self):
        p = load_profile(Path(__file__).parents[1] / 'Instruments/drivers/ITECH_IT6412.json')
        x = Instrument('TEST', p)
        with self.assertRaises(UnsupportedAction):
            x.perform('nonexistent')
        with self.assertRaises(ValueError):
            x.perform('set_voltage', channel=1, value=100)

    def test_shutdown_reverse(self):
        class Device:
            profile = {'actions': {'get_output_state': {}}}

            def perform(self, action, **params):
                events.append((action, params['channel']))
                return False if action == 'get_output_state' else None

        events = []
        s = SafetyManager({'a': Device()}, lambda *a, **k: None)
        s.on('a', 1)
        s.on('a', 2)
        self.assertEqual(s.fallback(), [])
        self.assertEqual([c for a, c in events if a == 'output_off'], [2, 1])

    def test_log(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_customer(
                d,
                {'filename': '{SN}_{run_id}.csv'},
                {'SN': 'SN001', 'run_id': 'abc12345'},
                [{'id': 'v', 'step': '1', 'value': 2, 'unit': 'V', 'result': 'PASS'}],
            )
            self.assertIn('Value', p.read_text(encoding='utf-8-sig'))


if __name__ == '__main__':
    unittest.main()
