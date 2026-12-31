"""Hardware verification dialog for actions defined in a Driver Profile JSON."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app.core.instrument_driver import Instrument, load_profile
from app.core.safety_manager import SafetyManager
from app.core.visa.instrument_discovery import parse_idn
from app.gui.locales.i18n import tr

OUTPUT_ACTIONS = {'output_on', 'output_off'}

def classify_action(name: str, spec: dict) -> str:
    if name in OUTPUT_ACTIONS:
        return 'output'
    if 'query' in spec:
        return 'query'
    return 'command'

def choose_safe_value(spec: dict) -> float | int:
    limits = spec.get('value') or {}
    low = limits.get('minimum', 0)
    high = limits.get('maximum', low)
    if isinstance(low, (int, float)) and isinstance(high, (int, float)) and low <= high:
        return low
    return 0

def drain_error_queue(inst: Instrument, max_reads: int = 8) -> tuple[list[str], list[str]]:
    """Return (negative_scpi_errors, positive_device_notices) from SYST:ERR?."""
    syntax_errors: list[str] = list()
    notices: list[str] = list()
    for _ in range(max_reads):
        try:
            raw = inst.query('SYST:ERR?').strip()
        except Exception:
            break
        if not raw:
            break
        code_part = raw.split(',', 1)[0].strip()
        try:
            code = int(float(code_part))
        except ValueError:
            if 'no error' in raw.casefold():
                break
            notices.append(raw)
            break
        if code == 0:
            break
        if code < 0:
            syntax_errors.append(raw)
        else:
            notices.append(raw)
    return syntax_errors, notices

def build_trimmed_profile(profile: dict, supported_actions: set[str]) -> dict:
    """Keep only verified actions and valid readback links."""
    trimmed = copy.deepcopy(profile)
    kept: dict[str, dict] = {}
    for name, spec in profile.get('actions', {}).items():
        if name not in supported_actions:
            continue
        item = copy.deepcopy(spec)
        rb = item.get('readback')
        if rb and rb not in supported_actions:
            item.pop('readback', None)
        kept[name] = item
    trimmed['actions'] = kept
    trimmed['verification_status'] = 'VERIFIED SUBSET - generated from live profile check'
    return trimmed

def verify_profile_on_hardware(
    address: str,
    profile: dict,
    selected_actions: list[str],
    progress=None,
    instrument_factory=Instrument,
) -> dict:
    """Check command acceptance only (ignore response format and positive status codes)."""
    def log(msg: str) -> None:
        if progress is not None:
            progress(msg)

    inst = instrument_factory(address, profile)
    results: dict[str, dict] = {}
    safety: SafetyManager | None = None
    cleanup_errors: list[str] = list()
    channels = list(profile.get('channels') or list())

    try:
        inst.connect()
        idn_raw = inst.query('*IDN?').strip()
        parsed = parse_idn(idn_raw)
        actual_model = parsed[1] if parsed else ''
        expected_model = str(profile.get('model', '')).strip()
        if not actual_model or actual_model.casefold() != expected_model.casefold():
            raise RuntimeError(
                f'Model mismatch: expected "{expected_model}", got "{actual_model or idn_raw}"'
            )
        log(f'IDN OK: {idn_raw}')

        try:
            inst.write('*CLS')
            log('Sent *CLS to clear existing error queue.')
        except Exception as exc:
            log(f'Skip *CLS: {exc}')

        safety = SafetyManager({'target': inst}, lambda *a, **k: None)
        actions = profile.get('actions', {})

        for name in selected_actions:
            spec = actions.get(name)
            if not isinstance(spec, dict):
                continue
            is_query = 'query' in spec
            template = spec.get('query' if is_query else 'command', '')
            needs_ch = '{channel}' in template or (name in OUTPUT_ACTIONS and bool(channels))
            ch_targets: list[int | None] = channels if needs_ch else list((None,))
            reasons: list[str] = list()
            status = 'SUPPORTED'

            for ch in ch_targets:
                label = f'{name} CH{ch}' if ch is not None else name
                val: float | int | None = None
                if '{value}' in template:
                    val = choose_safe_value(spec)
                    if isinstance(val, float) and not math.isfinite(val):
                        val = 0.0
                rendered = template.format(channel=ch, value=val)

                try:
                    if name == 'output_on' and ch is not None:
                        if ch not in safety.active:
                            safety.active.append(('target', ch))
                        inst.write(rendered)
                        out = 'SENT'
                    elif name == 'output_off' and ch is not None:
                        inst.write(rendered)
                        if ('target', ch) in safety.active:
                            safety.active.remove(('target', ch))
                        out = 'SENT'
                    elif is_query:
                        out = inst.query(rendered).strip()
                    else:
                        inst.write(rendered)
                        out = 'SENT'

                    syntax_errors, notices = drain_error_queue(inst)
                    if syntax_errors:
                        status = 'UNSUPPORTED'
                        reasons.append(f'{label}: SCPI error {"; ".join(syntax_errors)}')
                        log(f'UNSUPPORTED {label}: {"; ".join(syntax_errors)}')
                    elif notices:
                        reasons.append(f'{label}: notice {"; ".join(notices)}')
                        log(f'PASS (notice) {label} -> {out!r} ({"; ".join(notices)})')
                    else:
                        log(f'PASS {label} -> {out!r}')
                except Exception as exc:
                    drain_error_queue(inst)
                    status = 'UNSUPPORTED'
                    reasons.append(f'{label}: {exc}')
                    log(f'UNSUPPORTED {label}: {exc}')

            results[name] = {'status': status, 'details': reasons}
    finally:
        if safety is not None:
            try:
                for ch in reversed(channels):
                    if 'output_off' in profile.get('actions', {}):
                        try:
                            tpl = profile['actions']['output_off'].get('command', '')
                            if tpl:
                                inst.write(tpl.format(channel=ch, value=None))
                        except Exception:
                            pass
                if not channels and 'output_off' in profile.get('actions', {}):
                    try:
                        tpl = profile['actions']['output_off'].get('command', '')
                        if tpl:
                            inst.write(tpl)
                    except Exception:
                        pass
                cleanup_errors.extend(safety.fallback())
            except Exception as exc:
                cleanup_errors.append(str(exc))
        if getattr(inst, '_inst', None) is not None:
            try:
                inst.write('*RST')
                log('Sent *RST to reset instrument.')
            except Exception as exc:
                cleanup_errors.append(f'*RST: {exc}')
        try:
            inst.close()
            log('Disconnected instrument.')
        except Exception as exc:
            cleanup_errors.append(f'close: {exc}')

    supported = list(k for k, v in results.items() if v['status'] == 'SUPPORTED')
    unsupported = list(k for k, v in results.items() if v['status'] != 'SUPPORTED')
    return {
        'results': results,
        'supported': supported,
        'unsupported': unsupported,
        'cleanup_errors': cleanup_errors,
    }

class ProfileVerifyWorker(QThread):
    progress = Signal(str)
    done = Signal(object)

    def __init__(self, address: str, profile: dict, selected_actions: list[str], parent=None):
        super().__init__(parent)
        self.address = address
        self.profile = profile
        self.selected_actions = selected_actions

    def run(self):
        try:
            summary = verify_profile_on_hardware(
                self.address,
                self.profile,
                self.selected_actions,
                progress=self.progress.emit,
            )
            self.done.emit((True, summary))
        except Exception as exc:
            self.done.emit((False, str(exc)))

class ProfileVerifierDialog(QDialog):
    profile_saved = Signal(str)

    def __init__(self, profile_path: Path, visa_address: str, parent=None):
        super().__init__(parent)
        self.profile_path = Path(profile_path).resolve()
        self.visa_address = visa_address.strip()
        self.profile = load_profile(self.profile_path)
        self.worker: ProfileVerifyWorker | None = None
        self.last_summary: dict | None = None

        self.setWindowTitle(f'Verify Profile Commands | {self.profile_path.name}')
        self.resize(680, 560)

        layout = QVBoxLayout(self)
        info = QLabel(
            f'Profile: {self.profile_path.name} (Model: {self.profile["model"]}, '
            f'Channels: {self.profile.get("channels", list())})\n'
            f'VISA Address: {self.visa_address}'
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.action_list = QListWidget()
        for name, spec in self.profile.get('actions', {}).items():
            kind = classify_action(name, spec)
            tpl = spec.get('command', spec.get('query', ''))
            item = QListWidgetItem(f'[{kind}] {name} -> {tpl}')
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.action_list.addItem(item)
        layout.addWidget(self.action_list, 2)

        layout.addWidget(
            QLabel(
                tr(
                    'label.unsupported_commands',
                    'Unsupported / Failed Commands (editable & copyable)',
                )
            )
        )
        self.unsupported_box = QTextEdit()
        self.unsupported_box.setReadOnly(False)
        self.unsupported_box.setPlaceholderText(
            'Unsupported command names and details will appear here...'
        )
        layout.addWidget(self.unsupported_box, 1)

        layout.addWidget(QLabel(tr('label.verification_log', 'Verification Log')))
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        layout.addWidget(self.log_box, 1)

        btn_row = QHBoxLayout()
        layout.addLayout(btn_row)
        self.run_btn = QPushButton(tr('btn.start_verification', 'Run Full Verification'))
        self.run_btn.clicked.connect(self.start_verification)
        btn_row.addWidget(self.run_btn)
        self.rebuild_btn = QPushButton(
            tr('btn.rebuild_driver', 'Rebuild Driver (Supported Only)...')
        )
        self.rebuild_btn.setEnabled(False)
        self.rebuild_btn.clicked.connect(self.rebuild_driver)
        btn_row.addWidget(self.rebuild_btn)
        close_btn = QPushButton(tr('btn.close', 'Close'))
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(close_btn)

    def _selected_actions(self) -> list[str]:
        selected: list[str] = list()
        for i in range(self.action_list.count()):
            item = self.action_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return selected

    def start_verification(self):
        if self.worker is not None and self.worker.isRunning():
            return
        selected = self._selected_actions()
        if not selected:
            QMessageBox.warning(self, 'No Actions', 'Select at least one action to test.')
            return
        actions = self.profile.get('actions', {})
        has_risky = any(
            classify_action(name, actions[name]) in ('command', 'output')
            for name in selected
        )
        if has_risky:
            reply = QMessageBox.warning(
                self,
                tr('title.disconnect_load', 'Disconnect Load Confirmation'),
                tr(
                    'msg.disconnect_load',
                    'Please disconnect all loads / DUT before running full command verification.\n'
                    'Outputs will be turned off and *RST will be sent after testing. Continue?',
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.last_summary = None
        self.unsupported_box.clear()
        self.log_box.clear()
        self.run_btn.setEnabled(False)
        self.rebuild_btn.setEnabled(False)
        self.worker = ProfileVerifyWorker(self.visa_address, self.profile, selected, self)
        self.worker.progress.connect(self.log_box.append)
        self.worker.done.connect(self._on_done)
        self.worker.start()

    def _on_done(self, payload):
        self.run_btn.setEnabled(True)
        ok, data = payload
        if not ok:
            self.log_box.append(f'ABORTED: {data}')
            self.unsupported_box.setPlainText(str(data))
            QMessageBox.warning(self, 'Verification Aborted', str(data))
            return
        self.last_summary = data
        lines: list[str] = list()
        for name in data['unsupported']:
            entry = data['results'][name]
            detail = '; '.join(entry['details'])
            lines.append(f'{name} ({entry["status"]}): {detail}' if detail else name)
        self.unsupported_box.setPlainText('\n'.join(lines))
        self.rebuild_btn.setEnabled(bool(data['supported']))
        if data['cleanup_errors']:
            self.log_box.append('Cleanup warnings: ' + '; '.join(data['cleanup_errors']))
        self.log_box.append(
            f'Done. Supported: {len(data["supported"])}, '
            f'Unsupported: {len(data["unsupported"])}'
        )

    def rebuild_driver(self):
        if not self.last_summary or not self.last_summary.get('supported'):
            return
        suggested = self.profile_path.with_name(f'{self.profile_path.stem}_verified.json')
        target_str, _ = QFileDialog.getSaveFileName(
            self,
            'Save Verified Driver Profile',
            str(suggested),
            'JSON Files (*.json)',
        )
        if not target_str:
            return
        target = Path(target_str)
        trimmed = build_trimmed_profile(self.profile, set(self.last_summary['supported']))
        backup = target.read_text(encoding='utf-8') if target.exists() else None
        target.write_text(
            json.dumps(trimmed, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8',
        )
        try:
            load_profile(target)
        except Exception as exc:
            if backup is not None:
                target.write_text(backup, encoding='utf-8')
            else:
                target.unlink(missing_ok=True)
            QMessageBox.warning(self, 'Profile Validation Failed', str(exc))
            return
        self.log_box.append(f'Saved verified profile: {target}')
        self.profile_saved.emit(str(target.resolve()))

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.warning(self, 'Busy', 'Wait for hardware verification to finish.')
            event.ignore()
            return
        super().closeEvent(event)
