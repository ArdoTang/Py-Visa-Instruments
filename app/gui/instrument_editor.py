"""Instrument identity editor with live VISA discovery and explicit device selection.
No output/control SCPI is issued. Scan uses only *IDN?.
"""
import os
from pathlib import Path
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from app.core.instrument_driver import load_profile
from app.core.sequence_engine import resolve_profile_path
from app.gui.command_tester import CommandTesterDialog


class DiscoveryWorker(QThread):
    result = Signal(object)

    def run(self):
        try:
            import pyvisa
            from app.instrument_discovery import scan

            rm = pyvisa.ResourceManager()
            try:
                devices = scan(rm)
            finally:
                rm.close()
            self.result.emit(devices)
        except Exception as exc:
            self.result.emit(exc)


class DevicePicker(QDialog):
    def __init__(self, candidates, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Select Physical Instrument')
        self.resize(650, 170)
        form = QFormLayout(self)
        self.combo = QComboBox()
        for address, info in candidates:
            self.combo.addItem(
                f'{info.get("vendor", "")} {info.get("model", "")} | SN: {info.get("serial") or "N/A"} | {address}',
                (address, info),
            )
        form.addRow('Detected instrument', self.combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def selection(self):
        return self.combo.currentData()


class InstrumentEditor(QWidget):
    profile_updated = Signal(str)
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.root = Path(root).resolve()
        self.bindings = {}
        self.role = None
        self.scan_worker = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.role_label = QLabel('Select an instrument')
        form.addRow('Role', self.role_label)
        self.profile = QComboBox()
        form.addRow('Profile', self.profile)
        self.vendor = QLabel()
        form.addRow('Vendor', self.vendor)
        self.model = QLabel()
        form.addRow('Model', self.model)
        self.serial = QLineEdit()
        form.addRow('Serial (optional)', self.serial)
        self.address = QLineEdit()
        form.addRow('VISA Address (optional)', self.address)
        self.firmware = QLabel('Not scanned')
        form.addRow('Firmware', self.firmware)
        self.status = QLabel('Not connected')
        form.addRow('Connection', self.status)

        row = QHBoxLayout()
        layout.addLayout(row)
        self.scan_button = QPushButton('Scan & Select Instrument')
        self.scan_button.clicked.connect(self.scan_and_select)
        row.addWidget(self.scan_button)
        self.clear_button = QPushButton('Clear Binding')
        self.command_button = QPushButton('Test && Save Command...')
        self.command_button.clicked.connect(self.open_command_tester)
        layout.addWidget(self.command_button)
        self.clear_button.clicked.connect(self.clear_binding)
        row.addWidget(self.clear_button)
        self.profile.currentIndexChanged.connect(self.show_profile)
        layout.addStretch()
        
    def open_command_tester(self):
        owner = self.window()
        if getattr(owner, 'worker', None) and owner.worker.isRunning():
            QMessageBox.warning(self, 'Busy', 'Stop the running sequence before testing commands.')
            return
        if getattr(owner, 'manual', None) and owner.manual.isRunning():
            QMessageBox.warning(self, 'Busy', 'Disconnect Manual Control before testing commands.')
            return

        profile_path = self.profile.currentData()
        if not profile_path:
            QMessageBox.warning(self, 'Profile required', 'Select an instrument Profile first.')
            return
        dlg = CommandTesterDialog(Path(profile_path), self.address.text().strip(), self)
        dlg.profile_saved.connect(self.on_profile_saved)
        dlg.exec()

    def on_profile_saved(self, action_name: str):
        self.show_profile()
        self.profile_updated.emit(action_name)

    def available_profiles(self):
        return sorted((self.root / 'Instruments' / 'drivers').glob('*.json'))

    def bind(self, bindings):
        self.bindings = bindings
        self.profile.blockSignals(True)
        self.profile.clear()
        for path in self.available_profiles():
            try:
                profile = load_profile(path)
            except Exception:
                continue
            self.profile.addItem(
                f'{profile.get("vendor", "")} {profile["model"]}',
                str(path.resolve()),
            )
        self.profile.blockSignals(False)

    def select(self, role):
        self.role = role
        if role not in self.bindings:
            return
        data = self.bindings[role]
        self.role_label.setText(role)
        path = str(resolve_profile_path(self.root, data['profile']).resolve())
        index = self.profile.findData(path)
        self.profile.blockSignals(True)
        if index >= 0:
            self.profile.setCurrentIndex(index)
        self.profile.blockSignals(False)
        self.serial.setText(data.get('serial') or '')
        self.address.setText(data.get('address') or '')
        self.firmware.setText('Not scanned')
        self.status.setText('Not connected / Not verified')
        self.show_profile()

    def show_profile(self, *_):
        path = self.profile.currentData()
        if not path:
            return
        try:
            profile = load_profile(path)
            self.vendor.setText(profile.get('vendor', ''))
            self.model.setText(profile['model'])
        except Exception as exc:
            self.vendor.setText('Invalid Profile')
            self.model.setText(str(exc))

    def clear_binding(self):
        self.serial.clear()
        self.address.clear()
        self.firmware.setText('Not scanned')
        self.status.setText('Binding cleared (not saved)')

    def scan_and_select(self):
        if not self.profile.currentData():
            QMessageBox.warning(self, 'Profile required', 'Select an instrument Profile first.')
            return
        if self.scan_worker is not None and self.scan_worker.isRunning():
            return
        self.scan_button.setEnabled(False)
        self.status.setText('Scanning VISA resources...')
        self.scan_worker = DiscoveryWorker(self)
        self.scan_worker.result.connect(self.on_scan_result)
        self.scan_worker.finished.connect(lambda: self.scan_button.setEnabled(True))
        self.scan_worker.start()

    def on_scan_result(self, result):
        if isinstance(result, Exception):
            self.status.setText('Scan failed')
            QMessageBox.warning(self, 'VISA Scan Error', str(result))
            return
        try:
            profile = load_profile(self.profile.currentData())
        except Exception as exc:
            QMessageBox.warning(self, 'Profile Error', str(exc))
            return
        vendor = profile.get('vendor', '').casefold()
        model = profile['model'].casefold()
        candidates = []
        for address, info in result.items():
            if info.get('model', '').casefold() != model:
                continue
            if vendor and vendor not in info.get('vendor', '').casefold():
                continue
            occupied = False
            for other, spec in self.bindings.items():
                if other == self.role:
                    continue
                other_addr = (spec.get('address') or '').strip()
                other_sn = (spec.get('serial') or '').strip()
                if other_addr and other_addr == address:
                    occupied = True
                if other_sn and info.get('serial') and other_sn.casefold() == info['serial'].casefold():
                    try:
                        other_model = load_profile(
                            resolve_profile_path(self.root, spec['profile'])
                        )['model']
                    except Exception:
                        other_model = ''
                    if other_model.casefold() == model:
                        occupied = True
            if not occupied:
                candidates.append((address, info))
        if not candidates:
            self.status.setText('No available matching instrument')
            QMessageBox.information(
                self,
                'No Match',
                f'No unassigned {profile["model"]} found.\nCheck power, USB/GPIB/LAN, VISA backend, and *IDN? response.',
            )
            return
        picker = DevicePicker(candidates, self)
        if picker.exec() != QDialog.DialogCode.Accepted:
            self.status.setText('Selection cancelled')
            return
        address, info = picker.selection()
        self.serial.setText(info.get('serial') or '')
        self.address.setText(address)
        self.firmware.setText(info.get('firmware') or 'Not reported')
        self.status.setText('Discovered / Selected (not connected; click Save Instrument)')

    def save(self):
        if self.role not in self.bindings:
            raise ValueError('Select an instrument')
        path = self.profile.currentData()
        if not path:
            raise ValueError('Choose a Profile')
        load_profile(path)
        relative = Path(os.path.relpath(path, self.root)).as_posix()
        data = dict(self.bindings[self.role])
        data.update(
            profile=relative,
            serial=self.serial.text().strip(),
            address=self.address.text().strip(),
        )
        self.bindings[self.role] = data
        self.status.setText('Binding saved (connection not verified)')
        return data


class AddInstrumentDialog(QDialog):
    def __init__(self, root, existing, parent=None):
        super().__init__(parent)
        self.root = Path(root).resolve()
        self.setWindowTitle('Add Instrument to Bench')
        self.editor = InstrumentEditor(self.root, self)
        self.editor.bind({})
        form = QFormLayout(self)
        self.role = QLineEdit()
        self.role.setPlaceholderText('e.g. PSU_CORE')
        form.addRow('Logical Role', self.role)
        form.addRow('Existing Profile', self.editor.profile)
        self.serial = QLineEdit()
        form.addRow('Serial (optional)', self.serial)
        self.address = QLineEdit()
        form.addRow('VISA Address (optional)', self.address)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        form.addRow(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.existing = existing

    def accept(self):
        role = self.role.text().strip()
        if not role or not role.replace('_', '').isalnum() or role in self.existing:
            QMessageBox.warning(
                self, 'Invalid Role', 'Use a unique alphanumeric role with underscores.'
            )
            return
        if not self.editor.profile.currentData():
            QMessageBox.warning(self, 'Missing Profile', 'Choose an existing Profile.')
            return
        super().accept()

    def result_data(self):
        relative = Path(os.path.relpath(self.editor.profile.currentData(), self.root)).as_posix()
        return self.role.text().strip(), {
            'profile': relative,
            'serial': self.serial.text().strip(),
            'address': self.address.text().strip(),
        }
