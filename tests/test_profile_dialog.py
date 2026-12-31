"""Offline unit tests for app.gui.profile_dialog."""
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from app.core.instrument_driver import load_profile
from app.gui.profile_dialog import build_profile_payload, parse_channels


class ProfileDialogTests(unittest.TestCase):
    def test_parse_channels(self):
        self.assertEqual(parse_channels(''), [])
        self.assertEqual(parse_channels('  '), [])
        self.assertEqual(parse_channels('1'), [1])
        self.assertEqual(parse_channels('1, 2, 1, 3'), [1, 2, 3])
        with self.assertRaises(ValueError):
            parse_channels('0')
        with self.assertRaises(ValueError):
            parse_channels('-1')
        with self.assertRaises(ValueError):
            parse_channels('CH1')

    def test_single_and_dual_channel_psu_skeleton_and_load_profile(self):
        single = build_profile_payload(
            vendor='ITECH',
            model='IT6432TEST',
            device_type='power_supply',
            channels=[1],
            timeout_ms=5000,
            write_termination='\n',
            include_psu_template=True,
        )
        self.assertEqual(single['actions']['set_voltage']['command'], 'VOLT {value}')
        self.assertEqual(single['actions']['set_current']['value']['minimum'], 0.002)

        dual = build_profile_payload(
            vendor='ITECH',
            model='IT6412TEST',
            device_type='power_supply',
            channels=[1, 2],
            timeout_ms=5000,
            write_termination='\n',
            include_psu_template=True,
        )
        self.assertEqual(dual['actions']['set_voltage']['command'], 'VOLT{channel} {value}')
        self.assertEqual(dual['actions']['output_on']['command'], 'OUTP{channel} ON')
        self.assertEqual(dual['actions']['set_current']['value']['minimum'], 0.002)

        with tempfile.TemporaryDirectory() as d:
            for idx, payload in enumerate((single, dual), start=1):
                path = Path(d) / f'profile_{idx}.json'
                path.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
                loaded = load_profile(path)
                self.assertEqual(loaded['schema_version'], 1)


if __name__ == '__main__':
    unittest.main()
