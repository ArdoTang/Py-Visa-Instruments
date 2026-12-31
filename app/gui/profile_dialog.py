"""Dialog to create a validated SCPI Driver Profile JSON in Instruments/drivers/."""
import json
import re
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
)

from app.core.instrument_driver import load_profile
from app.gui.locales.i18n import tr

SAFE_PART_RE = re.compile(r'^[A-Za-z0-9]+$')
DEVICE_TYPES = ('power_supply', 'dmm', 'oscilloscope', 'electronic_load', 'other')


def parse_channels(raw: str) -> list[int]:
    text = raw.strip()
    if not text:
        return []
    result: list[int] = []
    for part in text.split(','):
        token = part.strip()
        if not token:
            continue
        ch = int(token)
        if ch < 1:
            raise ValueError('Channel numbers must be positive integers.')
        if ch not in result:
            result.append(ch)
    return result


def build_profile_payload(
    vendor: str,
    model: str,
    device_type: str,
    channels: list[int],
    timeout_ms: int,
    write_termination: str,
    include_psu_template: bool,
) -> dict:
    actions: dict[str, dict] = {
        'identify': {'query': '*IDN?', 'response': 'str', 'unit': ''},
    }
    if device_type == 'power_supply' and include_psu_template:
        ch_suffix = '{channel}' if len(channels) > 1 else ''
        actions.update({
            'set_voltage': {
                'command': f'VOLT{ch_suffix} {{value}}',
                'value': {'minimum': 0, 'maximum': 9, 'unit': 'V'},
                'readback': 'get_voltage_setting',
            },
            'get_voltage_setting': {
                'query': f'VOLT{ch_suffix}?',
                'response': 'float',
                'unit': 'V',
            },
            'set_current': {
                'command': f'CURR{ch_suffix} {{value}}',
                'value': {'minimum': 0.002, 'maximum': 5, 'unit': 'A'},
                'readback': 'get_current_setting',
            },
            'get_current_setting': {
                'query': f'CURR{ch_suffix}?',
                'response': 'float',
                'unit': 'A',
            },
            'output_on': {
                'command': f'OUTP{ch_suffix} ON',
                'readback': 'get_output_state',
            },
            'output_off': {
                'command': f'OUTP{ch_suffix} OFF',
                'readback': 'get_output_state',
            },
            'get_output_state': {
                'query': f'OUTP{ch_suffix}?',
                'response': 'bool_01',
                'unit': '',
            },
            'measure_voltage': {
                'query': f'MEAS:VOLT{ch_suffix}?',
                'response': 'float',
                'unit': 'V',
            },
            'measure_current': {
                'query': f'MEAS:CURR{ch_suffix}?',
                'response': 'float',
                'unit': 'A',
            },
        })
    return {
        'schema_version': 1,
        'vendor': vendor,
        'model': model,
        'type': device_type,
        'channels': channels,
        'connection': {
            'timeout_ms': timeout_ms,
            'read_termination': None,
            'write_termination': write_termination,
        },
        'actions': actions,
        'verification_status': 'READ ONLY / UNVERIFIED - review SCPI against manual before output',
    }


class NewProfileDialog(QDialog):
    def __init__(self, drivers_dir: Path, parent=None):
        super().__init__(parent)
        self.drivers_dir = Path(drivers_dir).resolve()
        self.created_path: Path | None = None
        self.setWindowTitle(tr('title.new_profile', 'New Instrument Profile'))
        self.resize(440, 290)

        form = QFormLayout(self)
        self.vendor = QLineEdit()
        self.vendor.setPlaceholderText('e.g. ITECH, Keysight, Chroma')
        form.addRow(tr('label.vendor', 'Vendor'), self.vendor)

        self.model = QLineEdit()
        self.model.setPlaceholderText('e.g. IT6412, DSOS054A')
        form.addRow(tr('label.model', 'Model'), self.model)

        self.device_type = QComboBox()
        self.device_type.addItems(DEVICE_TYPES)
        form.addRow(tr('label.device_type', 'Type'), self.device_type)

        self.channels = QLineEdit('1')
        self.channels.setPlaceholderText('Comma-separated, e.g. 1, 2 (blank for none)')
        form.addRow(tr('label.channels', 'Channels'), self.channels)

        self.timeout_ms = QSpinBox()
        self.timeout_ms.setRange(100, 60000)
        self.timeout_ms.setSingleStep(500)
        self.timeout_ms.setValue(5000)
        form.addRow(tr('label.timeout_ms', 'Timeout (ms)'), self.timeout_ms)

        self.write_term = QComboBox()
        self.write_term.addItem('LF', chr(10))
        self.write_term.addItem('CRLF', chr(13) + chr(10))
        form.addRow(tr('label.write_termination', 'Write Termination'), self.write_term)

        self.psu_skeleton = QCheckBox(tr('label.psu_skeleton', 'Include default SCPI PSU skeleton (0..9 V, 0.002..5 A)'))
        self.psu_skeleton.setChecked(True)
        form.addRow(self.psu_skeleton)

        self.preview = QLabel('Output: (enter Vendor and Model)')
        form.addRow(tr('label.file', 'File'), self.preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.vendor.textChanged.connect(self._update_preview)
        self.model.textChanged.connect(self._update_preview)
        self.device_type.currentTextChanged.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self, *_):
        v = self.vendor.text().strip()
        m = self.model.text().strip()
        self.psu_skeleton.setEnabled(self.device_type.currentText() == 'power_supply')
        if v and m:
            self.preview.setText(f'Instruments/drivers/{v}_{m}.json')
        else:
            self.preview.setText('Output: (enter Vendor and Model)')

    def accept(self):
        vendor = self.vendor.text().strip()
        model = self.model.text().strip()
        if not SAFE_PART_RE.match(vendor) or not SAFE_PART_RE.match(model):
            QMessageBox.warning(
                self,
                'Invalid Name',
                'Vendor and Model must contain only letters and digits.',
            )
            return
        try:
            channels = parse_channels(self.channels.text())
        except ValueError as exc:
            QMessageBox.warning(self, 'Invalid Channels', str(exc))
            return

        target = self.drivers_dir / f'{vendor}_{model}.json'
        if target.exists():
            QMessageBox.warning(self, 'Profile Exists', f'{target.name} already exists.')
            return

        payload = build_profile_payload(
            vendor=vendor,
            model=model,
            device_type=self.device_type.currentText(),
            channels=channels,
            timeout_ms=self.timeout_ms.value(),
            write_termination=self.write_term.currentData(),
            include_psu_template=self.psu_skeleton.isChecked(),
        )
        self.drivers_dir.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + chr(10),
            encoding='utf-8',
        )
        try:
            load_profile(target)
        except Exception as exc:
            target.unlink(missing_ok=True)
            QMessageBox.warning(self, 'Validation Error', str(exc))
            return

        self.created_path = target
        super().accept()
