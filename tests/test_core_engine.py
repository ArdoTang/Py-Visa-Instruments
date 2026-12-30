import csv
import json
import tempfile
import unittest
from pathlib import Path

from app.core.criteria_engine import evaluate
from app.core.instrument_driver import Instrument, UnsupportedAction, load_profile
from app.core.log_manager import format_criteria, write_customer
from app.core.safety_manager import SafetyManager
from app.core.sequence_engine import ensure_unique_step_ids, load_bench, validate


class Tests(unittest.TestCase):
    def test_criteria(self):
        self.assertEqual(evaluate(0.9, {'type': 'range', 'minimum': 0.8, 'maximum': 0.9}), 'PASS')
        self.assertEqual(evaluate(1, {'type': 'maximum', 'maximum': 0.5}), 'FAIL')
        self.assertEqual(evaluate(1, None), 'N/A')

    def test_format_criteria_types(self):
        self.assertEqual(
            format_criteria({'type': 'target_tolerance', 'target': 1.0, 'tolerance': 0.1}, 'V'),
            '1.0 +/- 0.1 V',
        )
        self.assertEqual(
            format_criteria({'type': 'range', 'minimum': 0.9, 'maximum': 1.1}, 'V'),
            '0.9 ~ 1.1 V',
        )
        self.assertEqual(
            format_criteria({'type': 'minimum', 'minimum': 0.9}, 'V'),
            '>= 0.9 V',
        )
        self.assertEqual(
            format_criteria({'type': 'maximum', 'maximum': 1.1}, 'V'),
            '<= 1.1 V',
        )
        self.assertEqual(format_criteria({'type': 'equal', 'value': 1.0}, 'V'), '= 1.0 V')
        self.assertEqual(format_criteria({'type': 'not_equal', 'value': 0.0}, 'V'), '!= 0.0 V')
        self.assertEqual(format_criteria(None, 'V'), '')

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

    def test_log_duplicate_save_as_preserves_each_reading(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_customer(
                d,
                {'filename': '{SN}_{run_id}.csv'},
                {'SN': 'SN001', 'run_id': 'abc12345'},
                [
                    {
                        'id': 'M_V',
                        'step': '8',
                        'value': 1.0004,
                        'unit': 'V',
                        'criteria': {'type': 'target_tolerance', 'target': 1.0, 'tolerance': 0.1},
                        'result': 'PASS',
                    },
                    {
                        'id': 'M_V',
                        'step': '12',
                        'value': 2.0004,
                        'unit': 'V',
                        'criteria': {'type': 'target_tolerance', 'target': 2.0, 'tolerance': 0.1},
                        'result': 'PASS',
                    },
                ],
            )
            with p.open(encoding='utf-8-sig', newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual([r['Step'] for r in rows], ['8', '12'])
            self.assertEqual([r['Value'] for r in rows], ['1.0004', '2.0004'])
            self.assertEqual([r['Criteria'] for r in rows], ['1.0 +/- 0.1 V', '2.0 +/- 0.1 V'])

    def test_unique_ids_and_load_bench(self):
        seq = {
            'steps': [
                {'id': 'dup', 'action': 'delay', 'params': {'seconds': 0.1}},
                {'id': 'dup', 'action': 'delay', 'params': {'seconds': 0.2}},
            ],
            'normal_shutdown': [{'id': 'dup', 'action': 'log', 'params': {'message': 'done'}}],
        }
        ensure_unique_step_ids(seq)
        all_ids = [s['id'] for s in seq['steps'] + seq['normal_shutdown']]
        self.assertEqual(len(set(all_ids)), 3)
        validate(seq, {}, {})

        with tempfile.TemporaryDirectory() as d:
            inst_dir = Path(d) / 'Instruments'
            inst_dir.mkdir()
            (inst_dir / 'instruments.json').write_text(
                json.dumps({'PSU': {'profile': 'Instruments/drivers/ITECH_IT6412.json'}}),
                encoding='utf-8',
            )
            self.assertIn('PSU', load_bench(Path(d)))

            (inst_dir / 'instruments.json').write_text('[]', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_bench(Path(d))


if __name__ == '__main__':
    unittest.main()
