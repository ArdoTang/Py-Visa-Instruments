"""Offline unit tests for app.gui.command_tester."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from app.gui.command_tester import CommandTesterDialog, render_command, validate_template

    HAS_QT = True
except ImportError:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, 'PySide6 not installed')
class CommandTesterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_validate_and_render_template(self):
        tokens = validate_template('query', 'MEAS:POW{channel}?')
        self.assertEqual(tokens, {'channel'})
        self.assertEqual(
            render_command('MEAS:POW{channel}?', tokens, [1, 2], '2', ''),
            'MEAS:POW2?',
        )

        with self.assertRaises(ValueError):
            validate_template('query', 'VOLT1 3.3; *OPC?')
        with self.assertRaises(ValueError):
            validate_template('query', 'MEAS:{unknown}?')
        with self.assertRaises(ValueError):
            validate_template('query', 'VOLT1 3.3')
        with self.assertRaises(ValueError):
            validate_template('command', 'MEAS:VOLT1?')
        with self.assertRaises(ValueError):
            render_command('MEAS:POW{channel}?', {'channel'}, [1, 2], '3', '')

    def test_save_rejects_unknown_readback_and_rolls_back_on_profile_error(self):
        base_profile = {
            'schema_version': 1,
            'vendor': 'ITECH',
            'model': 'IT6412',
            'channels': [1, 2],
            'actions': {'identify': {'query': '*IDN?', 'response': 'str'}},
        }
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'ITECH_IT6412.json'
            original = json.dumps(base_profile, indent=2) + chr(10)
            p.write_text(original, encoding='utf-8')
            dlg = CommandTesterDialog(p, 'USB0::TEST::INSTR')
            try:
                dlg.action_name.setText('measure_power')
                dlg.mode.setCurrentIndex(0)
                dlg.template.setText('MEAS:POW{channel}?')
                dlg.unit.setText('W')
                dlg.readback.setText('nonexistent_query')
                dlg.tested_signature = dlg._current_signature()
                with patch('app.gui.command_tester.QMessageBox.warning') as mock_warn:
                    dlg.save_command()
                mock_warn.assert_called_once()
                self.assertEqual(p.read_text(encoding='utf-8'), original)

                dlg.readback.setText('')
                with (
                    patch('app.gui.command_tester.load_profile', side_effect=ValueError('boom')),
                    patch('app.gui.command_tester.QMessageBox.warning') as mock_warn,
                ):
                    dlg.save_command()
                mock_warn.assert_called_once()
                self.assertEqual(p.read_text(encoding='utf-8'), original)
            finally:
                dlg.close()


if __name__ == '__main__':
    unittest.main()
