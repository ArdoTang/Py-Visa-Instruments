"""Offline regression tests for Instruments/drivers/*.json SCPI profiles."""
import math
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.instrument_driver import Instrument, UnsupportedAction, load_profile

ROOT = Path(__file__).resolve().parents[1]
DRIVERS_DIR = ROOT / 'Instruments' / 'drivers'
EXPECTED_PROFILES = (
    'ITECH_IT6412.json',
    'ITECH_IT6432.json',
    'Picotest_M3500A.json',
    'Keysight_DSOS054A.json',
)


class ProfileOfflineTests(unittest.TestCase):
    def _load(self, filename: str) -> dict:
        return load_profile(DRIVERS_DIR / filename)

    def test_all_four_profiles_load_and_have_valid_readback_and_units(self):
        for filename in EXPECTED_PROFILES:
            with self.subTest(profile=filename):
                profile = self._load(filename)
                self.assertEqual(profile['schema_version'], 1)
                actions = profile['actions']
                self.assertIn('identify', actions)
                for action_name, spec in actions.items():
                    readback = spec.get('readback')
                    if readback:
                        self.assertIn(
                            readback,
                            actions,
                            f'{filename}: {action_name} readback "{readback}" missing',
                        )
                    if action_name.startswith('measure_'):
                        self.assertEqual(spec.get('response'), 'float')
                        self.assertIn('unit', spec)

    def test_it6412_dual_channel_and_limits(self):
        profile = self._load('ITECH_IT6412.json')
        self.assertEqual(profile['channels'], [1, 2])
        self.assertIn('{channel}', profile['actions']['set_voltage']['command'])
        self.assertIn('{channel}', profile['actions']['output_on']['command'])
        self.assertIn('{channel}', profile['actions']['get_output_state']['query'])

        inst = Instrument('TEST', profile)
        with self.assertRaises(ValueError):
            inst.perform('set_voltage', channel=3, value=3.3)
        with self.assertRaises(ValueError):
            inst.perform('set_voltage', channel=1, value=9.1)
        with self.assertRaises(ValueError):
            inst.perform('set_current', channel=1, value=5.1)

    def test_it6432_single_channel_commands_omit_channel_suffix(self):
        profile = self._load('ITECH_IT6432.json')
        self.assertEqual(profile['channels'], [1])
        for action_name, spec in profile['actions'].items():
            template = spec.get('command', spec.get('query', ''))
            self.assertNotIn(
                '{channel}',
                template,
                f'IT6432 single-channel action {action_name} should not use {{channel}}',
            )

        inst = Instrument('TEST', profile)
        with self.assertRaises(ValueError):
            inst.perform('set_current', value=0.001)
        with self.assertRaises(ValueError):
            inst.perform('set_ovp', value=30.1)

    def test_m3500a_dmm_actions_and_limits(self):
        profile = self._load('Picotest_M3500A.json')
        self.assertEqual(profile['channels'], [])
        for key in (
            'measure_voltage',
            'measure_current',
            'measure_resistance_2w',
            'measure_resistance_4w',
            'measure_frequency',
        ):
            self.assertIn(key, profile['actions'])

        inst = Instrument('TEST', profile)
        with self.assertRaises(ValueError):
            inst.perform('set_dcv_nplc', value=20)
        with self.assertRaises(ValueError):
            inst.perform('set_sample_count', value=50001)

    def test_dsos054a_scope_channels_and_measurements(self):
        profile = self._load('Keysight_DSOS054A.json')
        self.assertEqual(profile['channels'], [1, 2, 3, 4])
        for key in (
            'digitize',
            'digitize_channel',
            'measure_frequency',
            'measure_vpp',
            'measure_vmax',
            'measure_vmin',
        ):
            self.assertIn(key, profile['actions'])

        inst = Instrument('TEST', profile)
        with self.assertRaises(ValueError):
            inst.perform('measure_vpp', channel=5)
        with self.assertRaises(ValueError):
            inst.perform('set_timebase_scale', value=100.0)
        with self.assertRaises(UnsupportedAction):
            inst.perform('set_channel_scale', channel=1, value=20.0)
        with self.assertRaises(UnsupportedAction):
            inst.perform('nonexistent_action')

    def test_invalid_sentinel_and_command_formatting_with_mock_io(self):
        scope_inst = Instrument('TEST', self._load('Keysight_DSOS054A.json'))
        sent: list[str] = []

        def fake_query(cmd: str) -> str:
            sent.append(cmd)
            return '32768.5'

        with patch.object(scope_inst, 'query', side_effect=fake_query):
            freq = scope_inst.perform('measure_frequency', channel=2)
        self.assertTrue(math.isclose(freq, 32768.5))
        self.assertEqual(sent, [':MEASure:FREQuency? CHANnel2,RISing'])

        with patch.object(scope_inst, 'query', return_value='9.99999E+37'):
            with self.assertRaises(ValueError):
                scope_inst.perform('measure_vpp', channel=1)

        it6432_inst = Instrument('TEST', self._load('ITECH_IT6432.json'))
        it6432_sent: list[str] = []
        with patch.object(it6432_inst, 'write', side_effect=it6432_sent.append):
            it6432_inst.perform('output_on', channel=1)
        self.assertEqual(it6432_sent, ['OUTP ON'])


if __name__ == '__main__':
    unittest.main()
