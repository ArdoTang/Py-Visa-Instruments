import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from app.core.instrument_driver import load_profile
from app.core.sequence_engine import (
    execute,
    load_bench,
    load_script_settings,
    resolve_profile_path,
    validate,
)
from app.gui.instrument_editor import AddInstrumentDialog, InstrumentEditor
from app.gui.log_formatter import display
from app.gui.manual_worker import ManualWorker
from app.gui.sequence_editor import SequenceEditor

ROOT = Path(__file__).resolve().parents[2]
INSTRUMENTS_DIR = ROOT / 'Instruments'
INSTRUMENTS_FILE = INSTRUMENTS_DIR / 'instruments.json'
DRIVERS_DIR = INSTRUMENTS_DIR / 'drivers'
DEFAULT_LOG_TEMPLATE = {
    'filename': '{SN}_{datetime}_{result}_{run_id}.csv',
    'columns': ['SN', 'Step', 'Item', 'Value', 'Unit', 'Criteria', 'Result'],
}


class Worker(QThread):
    event = Signal(dict)
    finished_run = Signal(str)

    def __init__(self, script_path, sn):
        super().__init__()
        self.script_path = script_path
        self.sn = sn
        self.stop_flag = threading.Event()

    def run(self):
        try:
            result = execute(
                self.script_path,
                self.sn,
                self.stop_flag,
                self.event.emit,
                confirm=True,
                app_root=ROOT,
            )
            self.finished_run.emit(str(result))
        except Exception as exc:
            self.finished_run.emit('ERROR: ' + str(exc))


class ManualDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.allow_close = False
        self.setWindowTitle('Manual Control')
        self.resize(640, 440)
        self.setMinimumSize(520, 360)
        self.setModal(False)

    def closeEvent(self, event):
        if self.allow_close:
            event.accept()
            return
        self.owner.request_manual_close()
        event.ignore()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Instrument Automation Studio')
        self.resize(1200, 750)
        self.script_path = ROOT / 'Scripts' / 'Script_A' / 'script_settings.json'
        self.script_settings = self._default_settings(self.script_path.parent.name)
        self.bindings = {}
        self.worker = None
        self.manual = None
        self.manual_busy = False
        self.manual_dialog = None
        self.manual_closing = False

        self.settings = InstrumentEditor(ROOT)
        self.settings.profile_updated.connect(self.on_profile_updated)

        outer = QWidget()
        self.setCentralWidget(outer)
        layout = QVBoxLayout(outer)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.sn = QLineEdit()
        self.sn.setPlaceholderText('Scan / enter SN')
        bar.addWidget(QLabel('SN'))
        bar.addWidget(self.sn)
        for label, fn in [
            ('Run', self.run_script),
            ('Stop', self.stop_script),
            ('Validate', self.validate_script),
            ('Manual Control', self.show_manual_dialog),
        ]:
            button = QPushButton(label)
            button.clicked.connect(fn)
            bar.addWidget(button)

        split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(split, 3)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel('Bench / Instruments'))
        self.bench = QListWidget()
        lv.addWidget(self.bench)
        row = QHBoxLayout()
        lv.addLayout(row)
        for label, fn in [
            ('Add Instrument', self.add_instrument),
            ('Remove', self.remove_instrument),
            ('Scan', self.scan_instruments),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            row.addWidget(btn)
        split.addWidget(left)

        middle = QWidget()
        mv = QVBoxLayout(middle)
        mv.addWidget(QLabel('Selected Instrument Settings'))
        self.settings = InstrumentEditor(ROOT)
        mv.addWidget(self.settings)
        btn = QPushButton('Save Instrument')
        btn.clicked.connect(self.save_bindings)
        mv.addWidget(btn)
        split.addWidget(middle)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.addWidget(QLabel('Sequence Editor'))
        self.sequence = SequenceEditor()
        rv.addWidget(self.sequence)
        btn = QPushButton('Save Script')
        btn.clicked.connect(self.save_script)
        rv.addWidget(btn)
        split.addWidget(right)
        split.setSizes([220, 340, 640])

        self.bench.currentTextChanged.connect(self.show_binding)
        self.sequence_maximized = False
        self.splitter = split
        self.bench_panel = left
        self.settings_panel = middle
        self.split_sizes = [220, 340, 640]
        maximize = QPushButton('Maximize Sequence')
        maximize.clicked.connect(self.toggle_sequence_maximize)
        rv.insertWidget(1, maximize)
        self.maximize_button = maximize
        self.manual_role = None

        logbar = QHBoxLayout()
        layout.addLayout(logbar)
        logbar.addWidget(QLabel('Execution Log'))
        self.log_level = QComboBox()
        self.log_level.addItems(['Normal', 'Detail'])
        logbar.addWidget(self.log_level)
        clear = QPushButton('Clear Display')
        logbar.addWidget(clear)
        folderbtn = QPushButton('Open Log Folder')
        folderbtn.clicked.connect(self.open_log_folder)
        logbar.addWidget(folderbtn)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 2)
        clear.clicked.connect(self.log.clear)

        file_menu = self.menuBar().addMenu('File')
        for title, fn in [
            ('New Script', self.new_script),
            ('Open Script', self.open_script),
            ('Save Script', self.save_script),
            ('Save Script As', self.save_script_as),
            ('New Instrument Profile', self.new_instrument),
        ]:
            file_menu.addAction(title, fn)

        paths_menu = self.menuBar().addMenu('Paths')
        for title, fn in [
            ('Open Script Folder', self.open_script_folder),
            ('Open Script Settings', self.open_script_settings),
            ('Open Instruments Folder', self.open_instruments_folder),
            ('Open Instruments Settings', self.open_instruments_settings),
            ('Open Driver Profiles', self.open_driver_profiles),
            ('Open Log Folder', self.open_log_folder),
        ]:
            paths_menu.addAction(title, fn)

        self._ensure_default_files()
        self.load_script()

    def on_profile_updated(self, action_name: str):
        self.sequence.set_profiles(self.bindings, ROOT)
        self.log.append(f'Profile updated with action "{action_name}"; action menus refreshed')

    @staticmethod
    def _default_settings(name):
        return {
            'schema_version': 2,
            'script': {'name': name, 'description': ''},
            'sequence': {'steps': [], 'normal_shutdown': []},
            'criteria': {},
            'log_template': dict(DEFAULT_LOG_TEMPLATE),
        }

    def _ensure_default_files(self):
        DRIVERS_DIR.mkdir(parents=True, exist_ok=True)
        if not INSTRUMENTS_FILE.exists():
            INSTRUMENTS_FILE.write_text('{}', encoding='utf-8')
        if not self.script_path.exists():
            self.script_path.parent.mkdir(parents=True, exist_ok=True)
            self.script_path.write_text(
                json.dumps(
                    self._default_settings(self.script_path.parent.name),
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding='utf-8',
            )

    def alert(self, err):
        QMessageBox.warning(self, 'Validation / Error', str(err))

    def _open_local(self, target: Path, is_dir: bool = True):
        if is_dir:
            target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))

    def _profiles(self):
        return {
            role: load_profile(resolve_profile_path(ROOT, spec['profile']))
            for role, spec in self.bindings.items()
        }

    def load_script(self):
        try:
            self.bindings = load_bench(ROOT)
            self.bench.clear()
            self.bench.addItems(self.bindings)
            self.settings.bind(self.bindings)
            self.script_settings = load_script_settings(self.script_path)
            self.sequence.main.load_steps([])
            self.sequence.shutdown.load_steps([])
            self.sequence.set_profiles(self.bindings, ROOT)
            self.sequence.load_data(self.script_settings['sequence'])
            self.sequence.set_criteria(dict(self.script_settings.get('criteria', {})))
            if self.manual_dialog is not None and self.manual_role is not None:
                self.manual_role.clear()
                self.manual_role.addItems(self.bindings)
            self.setWindowTitle(f'Instrument Automation Studio | {self.script_path}')
            if self.bench.count():
                self.bench.setCurrentRow(0)
        except Exception as exc:
            self.alert(exc)

    def show_binding(self, role):
        if role:
            self.settings.select(role)

    def save_bindings(self):
        try:
            self.settings.save()
            INSTRUMENTS_FILE.write_text(
                json.dumps(self.bindings, indent=2, ensure_ascii=False),
                encoding='utf-8',
            )
            self.sequence.set_profiles(self.bindings, ROOT)
            self.log.append('Instrument information saved')
            return True
        except Exception as exc:
            self.alert(exc)
            return False

    def _build_script_payload(self, target_path: Path):
        seq_data = self.sequence.data(validate=True)
        validate(seq_data, self.bindings, self._profiles())
        meta = dict(self.script_settings.get('script', {}))
        meta.setdefault('name', target_path.parent.name)
        meta.setdefault('description', '')
        template = self.script_settings.get('log_template') or dict(DEFAULT_LOG_TEMPLATE)
        return {
            'schema_version': 2,
            'script': meta,
            'sequence': seq_data,
            'criteria': self.sequence.criteria_data(),
            'log_template': template,
        }

    def save_script(self):
        try:
            payload = self._build_script_payload(self.script_path)
            self.script_path.parent.mkdir(parents=True, exist_ok=True)
            self.script_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding='utf-8',
            )
            self.script_settings = payload
            self.log.append(f'Saved script: {self.script_path}')
            return True
        except Exception as exc:
            self.alert(exc)
            return False

    def save_script_as(self):
        folder = QFileDialog.getExistingDirectory(
            self, 'Select Folder for Script', str(self.script_path.parent)
        )
        if not folder:
            return False
        target = Path(folder) / 'script_settings.json'
        try:
            payload = self._build_script_payload(target)
            payload['script']['name'] = target.parent.name
            target.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding='utf-8',
            )
            self.script_path = target
            self.script_settings = payload
            self.setWindowTitle(f'Instrument Automation Studio | {self.script_path}')
            self.log.append(f'Saved script as: {self.script_path}')
            return True
        except Exception as exc:
            self.alert(exc)
            return False

    def validate_script(self):
        try:
            seq_data = self.sequence.data(validate=True)
            validate(seq_data, self.bindings, self._profiles())
            log_dir = self.script_path.parent / 'log'
            log_dir.mkdir(parents=True, exist_ok=True)
            probe = log_dir / f'.write_probe_{uuid.uuid4().hex}'
            probe.write_text('', encoding='utf-8')
            probe.unlink()
            self.log.append('Sequence and log directory validated (hardware NOT verified)')
            return True
        except Exception as exc:
            self.alert(exc)
            return False

    def add_instrument(self):
        if self.manual and self.manual.isRunning():
            self.alert('Disconnect Manual Control first')
            return
        dialog = AddInstrumentDialog(ROOT, self.bindings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            role, data = dialog.result_data()
            self.bindings[role] = data
            INSTRUMENTS_FILE.write_text(
                json.dumps(self.bindings, indent=2, ensure_ascii=False),
                encoding='utf-8',
            )
            self.sequence.set_profiles(self.bindings, ROOT)
            self.bench.clear()
            self.bench.addItems(self.bindings)
            self.settings.bind(self.bindings)
            self.bench.setCurrentRow(list(self.bindings).index(role))

    def remove_instrument(self):
        role = self.bench.currentItem().text() if self.bench.currentItem() else None
        if not role:
            return
        if self.manual and self.manual.isRunning():
            self.alert('Disconnect Manual Control first')
            return
        draft = self.sequence.data(validate=False)
        used = [s for s in draft['steps'] + draft['normal_shutdown'] if s.get('role') == role]
        if used:
            self.alert('Instrument is referenced by Sequence. Remove its steps first.')
            return
        if (
            QMessageBox.question(self, 'Remove Instrument', f'Remove {role} from Bench?')
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.bindings.pop(role)
        INSTRUMENTS_FILE.write_text(
            json.dumps(self.bindings, indent=2, ensure_ascii=False),
            encoding='utf-8',
        )
        self.sequence.set_profiles(self.bindings, ROOT)
        self.bench.clear()
        self.bench.addItems(self.bindings)
        self.settings.bind(self.bindings)
        if self.bench.count():
            self.bench.setCurrentRow(0)

    def scan_instruments(self):
        if self.manual and self.manual.isRunning():
            self.alert('Disconnect Manual Control first')
            return

        class ScanWorker(QThread):
            done = Signal(object)

            def run(self):
                try:
                    import pyvisa
                    from app.instrument_discovery import scan

                    rm = pyvisa.ResourceManager()
                    try:
                        self.done.emit(scan(rm))
                    finally:
                        rm.close()
                except Exception as exc:
                    self.done.emit(exc)

        self.scan_worker = ScanWorker(self)

        def result(value):
            if isinstance(value, Exception):
                self.alert(value)
                return
            lines = [
                f'{addr} | {v.get("vendor", "")} {v.get("model", "")} | SN: {v.get("serial", "")}'
                for addr, v in value.items()
            ]
            QMessageBox.information(
                self,
                'Discovered Instruments',
                '\n'.join(lines) if lines else 'No VISA instruments found',
            )

        self.scan_worker.done.connect(result)
        self.scan_worker.start()

    def toggle_sequence_maximize(self):
        if not self.sequence_maximized:
            self.split_sizes = self.splitter.sizes()
            self.bench_panel.hide()
            self.settings_panel.hide()
            self.maximize_button.setText('Restore Layout')
            self.sequence_maximized = True
        else:
            self.bench_panel.show()
            self.settings_panel.show()
            self.splitter.setSizes(self.split_sizes)
            self.maximize_button.setText('Maximize Sequence')
            self.sequence_maximized = False

    def open_script_folder(self):
        self._open_local(self.script_path.parent, is_dir=True)

    def open_script_settings(self):
        self._open_local(self.script_path, is_dir=False)

    def open_instruments_folder(self):
        self._open_local(INSTRUMENTS_DIR, is_dir=True)

    def open_instruments_settings(self):
        self._open_local(INSTRUMENTS_FILE, is_dir=False)

    def open_driver_profiles(self):
        self._open_local(DRIVERS_DIR, is_dir=True)

    def open_log_folder(self):
        self._open_local(self.script_path.parent / 'log', is_dir=True)

    def show_run_event(self, record):
        self.log.append(display(record, self.log_level.currentText() == 'Detail'))

    def run_script(self):
        if self.worker and self.worker.isRunning():
            return
        if self.manual and self.manual.isRunning():
            self.alert('Disconnect Manual Control before running a sequence')
            return
        if not self.validate_script():
            return
        sn = self.sn.text().strip()
        if not sn or len(sn) > 64 or not all(c.isalnum() or c in '_-' for c in sn):
            self.alert('SN required (letters/numbers/_/-, max 64)')
            return
        msg = (
            'Confirm wiring, polarity, protection, voltage/current limits, channel mapping and safe power sequencing.\n'
            'Profiles are unverified; do not enable output without manual review. Proceed?'
        )
        if (
            QMessageBox.question(self, 'Hardware Safety Confirmation', msg)
            != QMessageBox.StandardButton.Yes
        ):
            return
        if not self.save_script():
            return
        self.worker = Worker(self.script_path, sn)
        self.worker.event.connect(self.show_run_event)
        self.worker.finished_run.connect(lambda x: self.log.append('Run result: ' + x))
        self.worker.start()

    def stop_script(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop_flag.set()
            self.log.append(
                'Stop requested; waiting for current VISA operation and fallback shutdown'
            )

    def new_script(self):
        name, ok = QInputDialog.getText(self, 'New Script', 'Script Name (letters/numbers/_/-):')
        if not ok or not name:
            return
        if self.manual and self.manual.isRunning():
            self.alert('Disconnect Manual Control first')
            return
        if not all(c.isalnum() or c in '_-' for c in name):
            self.alert('Invalid script name')
            return
        dest = ROOT / 'Scripts' / name
        target = dest / 'script_settings.json'
        if target.exists():
            self.alert('Script already exists')
            return
        dest.mkdir(parents=True, exist_ok=True)
        (dest / 'log').mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self._default_settings(name), indent=2, ensure_ascii=False),
            encoding='utf-8',
        )
        self.script_path = target
        self.load_script()

    def open_script(self):
        selected, _ = QFileDialog.getOpenFileName(
            self,
            'Open Script Settings',
            str(ROOT / 'Scripts'),
            'Script Settings (script_settings.json);;JSON Files (*.json)',
        )
        if selected:
            if self.manual and self.manual.isRunning():
                self.alert('Disconnect Manual Control first')
                return
            self.script_path = Path(selected).resolve()
            self.load_script()

    def new_instrument(self):
        name, ok = QInputDialog.getText(self, 'New Instrument', 'Vendor_Model (e.g. Acme_Model1):')
        if not ok or not name:
            return
        if not all(c.isalnum() or c == '_' for c in name) or '_' not in name:
            self.alert('Use Vendor_Model')
            return
        vendor, model = name.split('_', 1)
        profile = {
            'schema_version': 1,
            'vendor': vendor,
            'model': model,
            'type': 'other',
            'channels': [],
            'connection': {
                'timeout_ms': 5000,
                'read_termination': None,
                'write_termination': '\n',
            },
            'actions': {'identify': {'query': '*IDN?', 'response': 'str'}},
            'verification_status': 'READ ONLY / UNVERIFIED',
        }
        path = DRIVERS_DIR / f'{name}.json'
        if path.exists():
            self.alert('Profile exists')
            return
        DRIVERS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(profile, indent=2), encoding='utf-8')
        self.log.append(f'Created read-only profile: {path}. Edit JSON before use.')

    def show_manual_dialog(self):
        if self.manual_dialog is not None:
            self.manual_dialog.show()
            self.manual_dialog.raise_()
            self.manual_dialog.activateWindow()
            return
        dlg = ManualDialog(self)
        self.manual_dialog = dlg
        outer = QVBoxLayout(dlg)
        form = QFormLayout()
        outer.addLayout(form)
        self.manual_role = QComboBox()
        self.manual_role.addItems(self.bindings)
        form.addRow('Instrument role', self.manual_role)
        self.manual_channel = QSpinBox()
        self.manual_channel.setRange(1, 16)
        form.addRow('Channel', self.manual_channel)
        self.manual_voltage = QDoubleSpinBox()
        self.manual_voltage.setDecimals(4)
        self.manual_voltage.setRange(0, 1000)
        self.manual_voltage.setSuffix(' V')
        form.addRow('Requested voltage', self.manual_voltage)
        self.manual_current = QDoubleSpinBox()
        self.manual_current.setDecimals(4)
        self.manual_current.setRange(0, 100)
        self.manual_current.setSuffix(' A')
        form.addRow('Requested current / limit', self.manual_current)
        self.manual_status = QLabel('Disconnected / UNKNOWN')
        self.manual_status.setWordWrap(True)
        form.addRow('Status', self.manual_status)
        grid = QGridLayout()
        outer.addLayout(grid)
        buttons = [
            ('Connect', self.manual_connect),
            ('Apply Settings', self.manual_apply),
            ('Output ON', self.manual_on),
            ('Output OFF', self.manual_off),
            ('Measure V', lambda: self.manual_measure('measure_voltage')),
            ('Measure I', lambda: self.manual_measure('measure_current')),
            ('All OFF / Disconnect', self.manual_disconnect),
        ]
        for i, (label, fn) in enumerate(buttons):
            b = QPushButton(label)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 2, i % 2)
        outer.addStretch(1)
        dlg.show()

    def request_manual_close(self):
        if self.manual_closing:
            return
        if self.manual and self.manual.isRunning():
            if self.manual_busy:
                self.alert('Hardware operation pending. Wait for completion before closing.')
                return
            self.manual_closing = True
            self.manual_status.setText('Shutting down outputs and closing VISA sessions...')
            self.manual_busy = True
            self.manual.submit('shutdown', 'shutdown')
            return
        self.finish_manual_close()

    def finish_manual_close(self):
        if self.manual_dialog is not None:
            self.manual_dialog.allow_close = True
            self.manual_dialog.close()
            self.manual_dialog.deleteLater()
            self.manual_dialog = None
        self.manual_closing = False

    def manual_ready(self):
        if self.worker and self.worker.isRunning():
            self.alert('Sequence running; manual control locked')
            return False
        if self.manual_busy:
            self.alert('Hardware operation pending')
            return False
        if not self.manual or not self.manual.isRunning():
            self.manual = ManualWorker(ROOT)
            self.manual.event.connect(self.show_manual_event)
            self.manual.reply.connect(self.manual_reply)
            self.manual.failed.connect(self.manual_failed)
            self.manual.finished.connect(self.manual_finished)
            self.manual.start()
            folder = self.script_path.parent / 'log'
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (
                f'MANUAL_{datetime.now().strftime("%Y%m%d_%H%M%S")}_{uuid.uuid4().hex[:8]}_execution.jsonl'
            )
            self.manual.submit('log', 'open_log', path)
        return True

    def manual_submit(self, method, *args):
        if not self.manual_ready():
            return
        self.manual_busy = True
        if self.manual_status is not None:
            self.manual_status.setText('Working...')
        self.manual.submit(method, method, *args)

    def manual_connect(self):
        self.manual_submit('connect', self.manual_role.currentText())

    def manual_action(self, action, params, confirmation=False):
        role = self.manual_role.currentText()
        if not role:
            self.alert('Select instrument role')
            return
        try:
            profile = load_profile(resolve_profile_path(ROOT, self.bindings[role]['profile']))
            if action not in profile['actions']:
                self.alert('Unsupported action: ' + action)
                return
            if 'channel' in params and params['channel'] not in profile.get('channels', []):
                self.alert('Unsupported channel')
                return
            if 'value' in params:
                limits = profile['actions'][action].get('value')
                if not limits or not limits['minimum'] <= params['value'] <= limits['maximum']:
                    self.alert('Value outside profile range')
                    return
            if confirmation:
                message = (
                    f'{role} CH{params["channel"]} Output ON?\n'
                    'Confirm DUT wiring, rail dependency, current/voltage protections, and applied settings.\n'
                    'Profiles are not hardware verified.'
                )
                if (
                    QMessageBox.question(self, 'Confirm Output ON', message)
                    != QMessageBox.StandardButton.Yes
                ):
                    return
            self.manual_submit('operation', role, action, params)
        except Exception as exc:
            self.alert(exc)

    def manual_apply(self):
        role = self.manual_role.currentText()
        if not role:
            self.alert('Select instrument role')
            return
        ch = self.manual_channel.value()
        try:
            profile = load_profile(resolve_profile_path(ROOT, self.bindings[role]['profile']))
            actions = []
            for name, value in [
                ('set_voltage', self.manual_voltage.value()),
                ('set_current', self.manual_current.value()),
            ]:
                if name not in profile['actions']:
                    continue
                limits = profile['actions'][name].get('value', {})
                if not limits.get('minimum', float('-inf')) <= value <= limits.get('maximum', float('inf')):
                    raise ValueError(name + ' outside profile limits')
                actions.append((name, {'channel': ch, 'value': value}))
            if not actions:
                raise ValueError('No supported setting actions')
            if (
                QMessageBox.question(
                    self,
                    'Confirm settings',
                    f'{role} CH{ch}: '
                    + ', '.join(f'{a}={v["value"]}' for a, v in actions)
                    + '\nCheck protection and hardware limits before applying.',
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            self.manual_submit('apply', role, actions)
        except Exception as exc:
            self.alert(exc)

    def manual_on(self):
        self.manual_action('output_on', {'channel': self.manual_channel.value()}, True)

    def manual_off(self):
        self.manual_action('output_off', {'channel': self.manual_channel.value()})

    def manual_measure(self, action):
        role = self.manual_role.currentText()
        if not role:
            self.alert('Select instrument role')
            return
        try:
            profile = load_profile(resolve_profile_path(ROOT, self.bindings[role]['profile']))
            params = {'channel': self.manual_channel.value()} if profile.get('channels') else {}
            self.manual_action(action, params)
        except Exception as exc:
            self.alert(exc)

    def manual_disconnect(self):
        if not self.manual or not self.manual.isRunning():
            return
        if self.manual_busy:
            self.alert('Wait for current operation to finish')
            return
        self.manual_busy = True
        self.manual.submit('shutdown', 'shutdown')

    def show_manual_event(self, event):
        self.log.append(display(event, self.log_level.currentText() == 'Detail'))

    def manual_reply(self, key, value):
        if key == 'log':
            return
        self.manual_busy = False
        if self.manual_status is not None:
            self.manual_status.setText(f'{key}: {value}')
        if key == 'shutdown':
            self.manual.submit('quit', 'quit')

    def manual_failed(self, key, message):
        self.manual_busy = False
        if self.manual_status is not None:
            self.manual_status.setText('ERROR / UNKNOWN: ' + message)
        self.log.append('ERROR | ' + message)
        if key == 'shutdown' and self.manual_closing and self.manual and self.manual.isRunning():
            self.manual.submit('quit', 'quit')

    def manual_finished(self):
        self.manual_busy = False
        if self.manual_status is not None:
            self.manual_status.setText('Disconnected / UNKNOWN')
        if self.manual_closing:
            self.finish_manual_close()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.alert('Sequence running. Press Stop and wait for shutdown.')
            event.ignore()
            return
        if self.manual and self.manual.isRunning():
            self.request_manual_close()
            event.ignore()
            return
        event.accept()


def main():
    app = QApplication([])
    w = Window()
    w.show()
    app.exec()


if __name__ == '__main__':
    main()
