"""Run with: QT_QPA_PLATFORM=offscreen python -m unittest tests.test_gui_regressions"""
import inspect
import os
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from app.gui.main_window import Window
    from app.gui.sequence_editor import SequenceEditor

    HAS_QT = True
except ImportError:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, 'PySide6/PyVISA not installed')
class GuiRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_draft_reorder_duplicate_and_profile_refresh(self):
        root = Path(__file__).resolve().parents[1]
        editor = SequenceEditor()
        bindings = {'psu': {'profile': 'Instruments/drivers/ITECH_IT6412.json'}}
        editor.set_profiles(bindings, root)
        editor.main.load_steps([
            {'id': 'a', 'role': 'psu', 'action': 'set_voltage', 'params': {'channel': 1, 'value': ''}},
            {'id': 'b', 'action': 'delay', 'params': {'seconds': ''}},
        ])
        editor.main.table.selectRow(0)
        editor.main.move(1)
        self.assertEqual([x['id'] for x in editor.main.to_steps(validate=False)], ['b', 'a'])
        editor.main.duplicate()
        self.assertEqual(editor.main.table.rowCount(), 3)
        editor.set_profiles(bindings, root)
        self.assertEqual(editor.main.table.rowCount(), 3)
        with self.assertRaises(ValueError):
            editor.data(validate=True)

    def test_save_instrument_does_not_validate_draft(self):
        code = inspect.getsource(Window.save_bindings)
        self.assertNotIn('validate_script', code)
        self.assertNotIn('self.sequence.data(', code)
