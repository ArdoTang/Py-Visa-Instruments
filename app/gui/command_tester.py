"""Standalone dialog to test a single SCPI template and save it into a Driver Profile JSON."""
import json
import math
import re
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app.core.instrument_driver import load_profile
from app.gui.locales.i18n import tr

ACTION_NAME_RE = re.compile(r'^[a-z][a-z0-9_]*$')
TOKEN_RE = re.compile(r'{([^{}]+)}')
ALLOWED_TOKENS = {'channel', 'value'}


def validate_template(mode: str, template: str) -> set[str]:
    text = template.strip()
    if not text:
        raise ValueError('SCPI template is required.')
    if ';' in text or '\n' in text or '\r' in text:
        raise ValueError('Semicolons and newlines are not allowed in SCPI templates.')
    stripped = text.replace('{channel}', '').replace('{value}', '')
    if '{' in stripped or '}' in stripped:
        raise ValueError('Only {channel} and {value} placeholders are allowed.')
    tokens = set(TOKEN_RE.findall(text))
    if tokens - ALLOWED_TOKENS:
        raise ValueError(f'Unsupported placeholders: {sorted(tokens - ALLOWED_TOKENS)}')
    if mode == 'query' and not text.endswith('?'):
        raise ValueError('Query templates should end with "?".')
    if mode == 'command' and text.endswith('?'):
        raise ValueError('Templates ending with "?" should use Query mode.')
    return tokens


def render_command(
    template: str,
    tokens: set[str],
    channels: list[int],
    channel_text: str,
    value_text: str,
) -> str:
    kwargs: dict[str, object] = {}
    if 'channel' in tokens:
        try:
            ch = int(channel_text.strip())
        except ValueError as exc:
            raise ValueError('Test Channel must be an integer.') from exc
        if channels and ch not in channels:
            raise ValueError(f'Channel {ch} is not in profile channels {channels}.')
        kwargs['channel'] = ch
    if 'value' in tokens:
        try:
            val = float(value_text.strip())
        except ValueError as exc:
            raise ValueError('Test Value must be a finite number.') from exc
        if not math.isfinite(val):
            raise ValueError('Test Value must be finite.')
        kwargs['value'] = val
    return template.strip().format(**kwargs)


class ScpiTestWorker(QThread):
    done = Signal(object)

    def __init__(self, address: str, connection: dict, mode: str, scpi: str, parent=None):
        super().__init__(parent)
        self.address = address
        self.connection = connection
        self.mode = mode
        self.scpi = scpi

    def run(self):
        rm = None
        inst = None
        try:
            import pyvisa

            rm = pyvisa.ResourceManager()
            inst = rm.open_resource(self.address)
            inst.timeout = int(self.connection.get('timeout_ms', 5000))
            inst.read_termination = self.connection.get('read_termination', None)
            inst.write_termination = self.connection.get('write_termination', '\n')
            if self.mode == 'query':
                reply = inst.query(self.scpi).strip()
            else:
                inst.write(self.scpi)
                reply = '(Command sent; no query response)'
            self.done.emit((True, reply))
        except Exception as exc:
            self.done.emit((False, str(exc)))
        finally:
            if inst is not None:
                try:
                    inst.close()
                except Exception:
                    pass
            if rm is not None:
                try:
                    rm.close()
                except Exception:
                    pass


class CommandTesterDialog(QDialog):
    profile_saved = Signal(str)

    def __init__(self, profile_path: Path, visa_address: str, parent=None):
        super().__init__(parent)
        self.profile_path = Path(profile_path).resolve()
        self.visa_address = visa_address.strip()
        self.profile = load_profile(self.profile_path)
        self.worker: ScpiTestWorker | None = None
        self.tested_signature: tuple[str, str] | None = None

        self.setWindowTitle(tr('title.test_save_command', 'Test & Save Command | {name}', name=self.profile_path.name))
        self.resize(620, 480)

        outer = QVBoxLayout(self)
        notice = QLabel(
            f'Shared Profile: {self.profile_path.name} (applies to all roles using {self.profile["model"]})\n'
            f'Target VISA: {self.visa_address or "Not bound"}'
        )
        notice.setWordWrap(True)
        outer.addWidget(notice)

        form = QFormLayout()
        outer.addLayout(form)

        self.action_name = QLineEdit()
        self.action_name.setPlaceholderText('e.g. measure_power or set_ovp')
        form.addRow(tr('label.action_name', 'Action Name'), self.action_name)

        self.mode = QComboBox()
        self.mode.addItem('Query (read response)', 'query')
        self.mode.addItem('Command (write only)', 'command')
        form.addRow(tr('label.mode', 'Mode'), self.mode)

        self.template = QLineEdit()
        self.template.setPlaceholderText('e.g. MEAS:POW{channel}? or VOLT{channel} {value}')
        form.addRow(tr('label.scpi_template', 'SCPI Template'), self.template)

        self.test_channel = QLineEdit()
        channels = self.profile.get('channels', [])
        if channels:
            self.test_channel.setText(str(channels[0]))
        form.addRow(tr('label.test_channel', 'Test Channel'), self.test_channel)

        self.test_value = QLineEdit()
        self.test_value.setPlaceholderText('Used only when {value} is in template')
        form.addRow(tr('label.test_value', 'Test Value'), self.test_value)

        self.response_type = QComboBox()
        self.response_type.addItems(['float', 'str', 'bool_01'])
        form.addRow(tr('label.response_type', 'Response Type'), self.response_type)

        self.unit = QLineEdit()
        self.unit.setPlaceholderText('e.g. V, A, W, Hz (required for measure_*)')
        form.addRow(tr('col.unit', 'Unit'), self.unit)

        self.min_value = QLineEdit()
        self.min_value.setPlaceholderText('Required when {value} is in template')
        form.addRow(tr('label.min_value', 'Min Value'), self.min_value)

        self.max_value = QLineEdit()
        self.max_value.setPlaceholderText('Required when {value} is in template')
        form.addRow(tr('label.max_value', 'Max Value'), self.max_value)

        self.readback = QLineEdit()
        self.readback.setPlaceholderText('Optional existing query action name')
        form.addRow(tr('label.readback_action', 'Readback Action'), self.readback)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText('Test response and validation log...')
        outer.addWidget(self.output, 1)

        buttons = QHBoxLayout()
        outer.addLayout(buttons)
        self.test_btn = QPushButton(tr('btn.test_command', 'Test Command'))
        self.test_btn.clicked.connect(self.run_test)
        buttons.addWidget(self.test_btn)

        self.save_btn = QPushButton(tr('btn.save_command', 'Save Command'))
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.save_command)
        buttons.addWidget(self.save_btn)

        close_btn = QPushButton(tr('btn.close', 'Close'))
        close_btn.clicked.connect(self.close)
        buttons.addWidget(close_btn)

        self.mode.currentIndexChanged.connect(self._on_input_changed)
        self.template.textChanged.connect(self._on_input_changed)
        self._on_input_changed()

    def _current_signature(self) -> tuple[str, str]:
        return (self.mode.currentData(), self.template.text().strip())

    def _on_input_changed(self, *_):
        mode = self.mode.currentData()
        text = self.template.text()
        self.test_channel.setEnabled('{channel}' in text)
        self.test_value.setEnabled('{value}' in text)
        self.response_type.setEnabled(mode == 'query')
        self.min_value.setEnabled('{value}' in text)
        self.max_value.setEnabled('{value}' in text)
        self.save_btn.setEnabled(self.tested_signature == self._current_signature())

    def run_test(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.visa_address:
            QMessageBox.warning(
                self,
                'VISA Address Required',
                'Scan & Select Instrument (or enter a VISA Address) before testing.',
            )
            return
        mode = self.mode.currentData()
        template = self.template.text().strip()
        try:
            tokens = validate_template(mode, template)
            scpi = render_command(
                template,
                tokens,
                self.profile.get('channels', []),
                self.test_channel.text(),
                self.test_value.text(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, 'Invalid Template / Parameters', str(exc))
            return

        if mode == 'command':
            reply = QMessageBox.question(
                self,
                'Confirm Write Command',
                f'Send write command to {self.visa_address}?\n\n{scpi}\n\n'
                'Verify wiring, limits, and protection before proceeding.',
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.test_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        self.output.append(f'>> {scpi}')
        connection = self.profile.get('connection', {})
        self.worker = ScpiTestWorker(self.visa_address, connection, mode, scpi, self)
        self.worker.done.connect(self._on_test_done)
        self.worker.start()

    def _on_test_done(self, payload):
        self.test_btn.setEnabled(True)
        ok, message = payload
        if ok:
            self.output.append(f'<< {message}')
            self.tested_signature = self._current_signature()
            self.save_btn.setEnabled(True)
        else:
            self.output.append(f'ERROR: {message}')
            self.tested_signature = None
            self.save_btn.setEnabled(False)

    def save_command(self):
        if self.tested_signature != self._current_signature():
            QMessageBox.warning(self, 'Test Required', 'Test the current SCPI template first.')
            return
        name = self.action_name.text().strip()
        if not ACTION_NAME_RE.match(name):
            QMessageBox.warning(
                self,
                'Invalid Action Name',
                'Use lowercase letters, digits, and underscores (starting with a letter).',
            )
            return
        mode = self.mode.currentData()
        template = self.template.text().strip()
        try:
            tokens = validate_template(mode, template)
        except ValueError as exc:
            QMessageBox.warning(self, 'Invalid Template', str(exc))
            return
        unit = self.unit.text().strip()
        if name.startswith('measure_') and not unit:
            QMessageBox.warning(self, 'Unit Required', 'Actions starting with measure_ need a unit.')
            return
        entry: dict[str, object] = {mode: template}
        if mode == 'query':
            resp = 'float' if name.startswith('measure_') else self.response_type.currentText()
            entry['response'] = resp
            entry['unit'] = unit
        if 'value' in tokens:
            try:
                low = float(self.min_value.text().strip())
                high = float(self.max_value.text().strip())
            except ValueError:
                QMessageBox.warning(
                    self, 'Value Limits Required', 'Enter numeric Min and Max values.'
                )
                return
            if not (math.isfinite(low) and math.isfinite(high) and low <= high):
                QMessageBox.warning(
                    self, 'Invalid Value Limits', 'Min Value must be finite and <= Max Value.'
                )
                return
            entry['value'] = {'minimum': low, 'maximum': high, 'unit': unit}
        readback = self.readback.text().strip()
        if readback:
            entry['readback'] = readback
        raw = json.loads(self.profile_path.read_text(encoding='utf-8'))
        actions = raw.setdefault('actions', {})
        if readback and readback not in actions:
            QMessageBox.warning(
                self,
                'Unknown Readback Action',
                f'Readback action "{readback}" does not exist in {self.profile_path.name}.',
            )
            return
        if name in actions:
            ans = QMessageBox.question(
                self,
                'Overwrite Action',
                f'Action "{name}" already exists in {self.profile_path.name}. Overwrite?',
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        backup_text = self.profile_path.read_text(encoding='utf-8')
        actions[name] = entry
        self.profile_path.write_text(
            json.dumps(raw, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8',
        )
        try:
            self.profile = load_profile(self.profile_path)
        except Exception as exc:
            self.profile_path.write_text(backup_text, encoding='utf-8')
            QMessageBox.warning(self, 'Profile Validation Failed', str(exc))
            return
        self.output.append(f'Saved action "{name}" to {self.profile_path.name}')
        self.profile_saved.emit(name)

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.warning(self, 'Busy', 'Wait for the current VISA operation to finish.')
            event.ignore()
            return
        super().closeEvent(event)
