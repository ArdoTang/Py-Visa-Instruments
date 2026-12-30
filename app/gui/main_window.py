import json
import subprocess
import sys
from pathlib import Path

def get_app_root() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]

import threading
import uuid
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QEvent, QSettings, Qt, QThread, QUrl, Signal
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
from app.gui.i18n import (
    AVAILABLE_LANGUAGES,
    current_language,
    init_language,
    set_language,
    tr,
)
from app.gui.log_template_dialog import LogTemplateDialog

ROOT = get_app_root()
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
        last_saved = QSettings('InstrumentAutomationStudio', 'GUI').value('last_script_path', '')
        candidate = Path(str(last_saved)) if last_saved else None
        self.script_path: Path | None = (
            candidate.resolve() if candidate and candidate.is_file() else None
        )
        initial_name = self.script_path.parent.name if self.script_path else 'Untitled'
        self.script_settings = self._default_settings(initial_name)

        self._script_mtime_ns: int | None = None

        self.bindings = {}
        self.worker = None
        self.manual = None
        self.manual_busy = False
        self.manual_dialog = None
        self.manual_closing = False
        
        outer = QWidget()
        self.setCentralWidget(outer)
        layout = QVBoxLayout(outer)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.sn = QLineEdit()
        self.sn.setPlaceholderText(tr('placeholder.sn', 'Scan / enter SN'))
        bar.addWidget(QLabel(tr('label.sn', 'SN')))
        bar.addWidget(self.sn)
        for label, fn in [
            (tr('btn.run', 'Run'), self.run_script),
            (tr('btn.stop', 'Stop'), self.stop_script),
            # ('Validate', self.validate_script),
            # ('Manual Control', self.show_manual_dialog), # Pending
        ]:
            button = QPushButton(label)
            button.clicked.connect(fn)
            bar.addWidget(button)

        split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(split, 3)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel(tr('label.bench', 'Bench / Instruments')))
        self.bench = QListWidget()
        lv.addWidget(self.bench)
        row = QHBoxLayout()
        lv.addLayout(row)
        for label, fn in [
            (tr('btn.add_instrument', 'Add Instrument'), self.add_instrument),
            (tr('btn.remove', 'Remove'), self.remove_instrument),
            (tr('btn.scan', 'Scan'), self.scan_instruments),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            row.addWidget(btn)
        split.addWidget(left)

        middle = QWidget()
        mv = QVBoxLayout(middle)
        mv.addWidget(QLabel(tr('label.instrument_settings', 'Selected Instrument Settings')))
        self.settings = InstrumentEditor(ROOT)
        self.settings.profile_updated.connect(self.on_profile_updated)
        mv.addWidget(self.settings)
        btn = QPushButton(tr('btn.save_instrument', 'Save Instrument'))
        btn.clicked.connect(self.save_bindings)
        mv.addWidget(btn)
        split.addWidget(middle)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.addWidget(QLabel(tr('label.sequence_editor', 'Sequence Editor')))
        self.sequence = SequenceEditor()
        rv.addWidget(self.sequence)

        script_bar = QHBoxLayout()
        self.reload_button = QPushButton(tr('btn.reload_script', 'Reload Script'))
        self.reload_button.clicked.connect(self.reload_script)
        script_bar.addWidget(self.reload_button)
        log_cols_btn = QPushButton(tr('btn.log_columns', 'Log Columns'))
        log_cols_btn.clicked.connect(self.edit_log_columns)
        script_bar.addWidget(log_cols_btn)
        save_btn = QPushButton(tr('btn.save_script', 'Save Script'))
        save_btn.clicked.connect(self.save_script)
        script_bar.addWidget(save_btn)
        save_as_btn = QPushButton(tr('btn.save_as', 'Save As'))
        save_as_btn.clicked.connect(self.save_script_as)
        script_bar.addWidget(save_as_btn)
        rv.addLayout(script_bar)

        split.addWidget(right)
        split.setSizes([220, 340, 640])

        self.bench.currentTextChanged.connect(self.show_binding)
        self.sequence_maximized = False
        self.splitter = split
        self.bench_panel = left
        self.settings_panel = middle
        self.split_sizes = [220, 340, 640]
        maximize = QPushButton(tr('btn.maximize_sequence', 'Maximize Sequence'))
        maximize.clicked.connect(self.toggle_sequence_maximize)
        rv.insertWidget(1, maximize)
        self.maximize_button = maximize
        self.manual_role = None

        logbar = QHBoxLayout()
        layout.addLayout(logbar)
        logbar.addWidget(QLabel(tr('label.execution_log', 'Execution Log')))
        self.log_level = QComboBox()
        self.log_level.addItems(['Normal', 'Detail'])
        logbar.addWidget(self.log_level)
        clear = QPushButton(tr('btn.clear_display', 'Clear Display'))
        logbar.addWidget(clear)
        # Move to Title-Paths
        # folderbtn = QPushButton('Open Log Folder')
        # folderbtn.clicked.connect(self.open_log_folder)
        # logbar.addWidget(folderbtn)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 2)
        clear.clicked.connect(self.log.clear)

        file_menu = self.menuBar().addMenu(tr('menu.file', 'File'))
        for title, fn in [
            (tr('action.new_script', 'New Script'), self.new_script),
            (tr('action.open_script', 'Open Script'), self.open_script),
            (tr('action.save_script', 'Save Script'), self.save_script),
            (tr('action.save_script_as', 'Save Script As'), self.save_script_as),
            (tr('action.new_profile', 'New Instrument Profile'), self.new_instrument),
        ]:
            file_menu.addAction(title, fn)

        paths_menu = self.menuBar().addMenu(tr('menu.paths', 'Paths'))
        for title, fn in [
            (tr('action.open_script_folder', 'Open Script Folder'), self.open_script_folder),
            (tr('action.open_script_settings', 'Open Script Settings'), self.open_script_settings),
            (tr('action.open_instruments_folder', 'Open Instruments Folder'), self.open_instruments_folder),
            (tr('action.open_instruments_settings', 'Open Instruments Settings'), self.open_instruments_settings),
            (tr('action.open_driver_profiles', 'Open Driver Profiles'), self.open_driver_profiles),
            (tr('action.open_log_folder', 'Open Log Folder'), self.open_log_folder),
        ]:
            paths_menu.addAction(title, fn)

        lang_menu = self.menuBar().addMenu(tr('menu.language', 'Language'))
        self._lang_actions = {}
        for code, label in AVAILABLE_LANGUAGES.items():
            act = lang_menu.addAction(
                label,
                lambda checked=False, c=code: self.switch_language(c),
            )
            act.setCheckable(True)
            act.setChecked(code == current_language())
            self._lang_actions[code] = act

        self._ensure_default_files()
        self.load_script()

    def _current_script_mtime_ns(self) -> int | None:
        if self.script_path is None:
            return None
        try:
            return self.script_path.stat().st_mtime_ns
        except OSError:
            return None

    def _sync_script_mtime(self):
        self._script_mtime_ns = self._current_script_mtime_ns()
        if hasattr(self, 'reload_button'):
            self.reload_button.setText(tr('btn.reload_script', 'Reload Script'))
            self.reload_button.setEnabled(self.script_path is not None)
            self.reload_button.setToolTip(
                f'Reload {self.script_path}'
                if self.script_path is not None
                else 'No script loaded'
            )

    def _check_external_script_change(self):
        current = self._current_script_mtime_ns()
        if (
            current is not None
            and self._script_mtime_ns is not None
            and current != self._script_mtime_ns
        ):
            self.reload_button.setText(tr('btn.reload_script_dirty', 'Reload Script *'))
            self.reload_button.setToolTip(
                f'External change detected in {self.script_path.name}. Click to reload.'
            )

    def edit_log_columns(self):
        template = dict(self.script_settings.get('log_template') or DEFAULT_LOG_TEMPLATE)
        current = list(template.get('columns') or DEFAULT_LOG_TEMPLATE['columns'])
        dlg = LogTemplateDialog(current, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            template['columns'] = dlg.columns()
            self.script_settings['log_template'] = template
            self.log.append(
                f'Updated log columns: {", ".join(template["columns"])} (click Save Script to write)'
            )

    def _sync_language_checks(self):
        cur = current_language()
        for code, act in getattr(self, '_lang_actions', {}).items():
            act.setChecked(code == cur)

    def switch_language(self, code: str):
        if code == current_language():
            self._sync_language_checks()
            return
        if self.worker and self.worker.isRunning():
            self._sync_language_checks()
            self.alert('Stop the running sequence before changing language.')
            return
        if self.manual and self.manual.isRunning():
            self._sync_language_checks()
            self.alert('Disconnect Manual Control before changing language.')
            return
        set_language(code)
        QSettings('InstrumentAutomationStudio', 'GUI').sync()
        cmd = ([sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, str(ROOT / 'main.py')])
        subprocess.Popen(cmd, cwd=str(ROOT))

        self.close()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowActivate:
            self._check_external_script_change()
        super().changeEvent(event)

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
    def _remember_script_path(self, path: Path | None):
        settings = QSettings('InstrumentAutomationStudio', 'GUI')
        settings.setValue('last_script_path', str(path.resolve()) if path else '')

    def _ensure_default_files(self):
        DRIVERS_DIR.mkdir(parents=True, exist_ok=True)
        if not INSTRUMENTS_FILE.exists():
            INSTRUMENTS_FILE.write_text('{}', encoding='utf-8')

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
            self.sequence.main.load_steps([])
            self.sequence.shutdown.load_steps([])
            self.sequence.set_profiles(self.bindings, ROOT)
            if self.script_path is not None and self.script_path.is_file():
                self.script_settings = load_script_settings(self.script_path)
                self.sequence.set_criteria(dict(self.script_settings.get('criteria', {})))
                self.sequence.load_data(self.script_settings['sequence'])
                self._remember_script_path(self.script_path)
                self.setWindowTitle(f'Instrument Automation Studio | {self.script_path}')
            else:
                self.script_path = None
                self.script_settings = self._default_settings('Untitled')
                self.sequence.set_criteria({})
                self.setWindowTitle(tr('app.title_empty', 'Instrument Automation Studio | (No Script Loaded)'))
            if self.manual_dialog is not None and self.manual_role is not None:
                self.manual_role.clear()
                self.manual_role.addItems(self.bindings)
            self._sync_script_mtime()
            if self.bench.count():
                self.bench.setCurrentRow(0)
        except Exception as exc:
            self.alert(exc)

    def reload_script(self):
        if self.script_path is None:
            self.alert(tr('msg.open_or_save_first', 'Open or save a script first.'))
            return
        if self.worker and self.worker.isRunning():
            self.alert('Stop the running sequence before reloading the script.')
            return
        if not self.script_path.exists():
            self.alert(f'Script file not found: {self.script_path}')
            return
        self.load_script()
        self.log.append(f'Reloaded script: {self.script_path}')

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
        before_ids = [
            s.get('id') for s in seq_data['steps'] + seq_data['normal_shutdown']
        ]
        validate(seq_data, self.bindings, self._profiles())
        after_ids = [
            s.get('id') for s in seq_data['steps'] + seq_data['normal_shutdown']
        ]
        if after_ids != before_ids:
            self.sequence.load_data(seq_data)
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
        if self.script_path is None:
            return self.save_script_as()
        try:
            payload = self._build_script_payload(self.script_path)
            self.script_path.parent.mkdir(parents=True, exist_ok=True)
            self.script_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding='utf-8',
            )
            self.script_settings = payload
            self._remember_script_path(self.script_path)
            self._sync_script_mtime()
            self.log.append(f'Saved script: {self.script_path}')
            return True
        except Exception as exc:
            self.alert(exc)
            return False

    def save_script_as(self):
        folder = QFileDialog.getExistingDirectory(
            self, 'Select Folder for Script', str(self.script_path.parent if self.script_path else ROOT / 'Scripts')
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
            self._remember_script_path(target)
            self._sync_script_mtime()

            self.setWindowTitle(f'Instrument Automation Studio | {self.script_path}')
            self.log.append(f'Saved script as: {self.script_path}')
            return True
        except Exception as exc:
            self.alert(exc)
            return False

    def validate_script(self):
        if self.script_path is None:
            self.alert(tr('msg.open_or_save_first', 'Open or save a script first.'))
            return False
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
            self.maximize_button.setText(tr('btn.restore_layout', 'Restore Layout'))
            self.sequence_maximized = True
        else:
            self.bench_panel.show()
            self.settings_panel.show()
            self.splitter.setSizes(self.split_sizes)
            self.maximize_button.setText(tr('btn.maximize_sequence', 'Maximize Sequence'))
            self.sequence_maximized = False

    def open_script_folder(self):
        target = self.script_path.parent if self.script_path is not None else ROOT / 'Scripts'
        self._open_local(target, is_dir=True)

    def open_script_settings(self):
        if self.script_path is None:
            self.alert(tr('msg.open_or_save_first', 'Open or save a script first.'))
            return
        self._open_local(self.script_path, is_dir=False)

    def open_instruments_folder(self):
        self._open_local(INSTRUMENTS_DIR, is_dir=True)

    def open_instruments_settings(self):
        self._open_local(INSTRUMENTS_FILE, is_dir=False)

    def open_driver_profiles(self):
        self._open_local(DRIVERS_DIR, is_dir=True)

    def open_log_folder(self):
        if self.script_path is None:
            self.alert(tr('msg.open_or_save_first', 'Open or save a script first.'))
            return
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
        start_dir = self.script_path.parent if self.script_path is not None else ROOT / 'Scripts'
        selected, _ = QFileDialog.getOpenFileName(
            self,
            'Open Script Settings',
            str(start_dir),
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
            folder = (
                self.script_path.parent / 'log'
                if self.script_path is not None
                else ROOT / 'Scripts' / '_manual_log'
            )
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
                cmd_tpl = profile['actions'][name].get('command', '')
                params = {'channel': ch, 'value': value} if '{channel}' in cmd_tpl else {'value': value}
                actions.append((name, params))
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
    init_language()
    w = Window()
    w.show()
    app.exec()


if __name__ == '__main__':
    main()
