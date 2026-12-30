"""Visual sequence editor. Draft operations never validate incomplete numeric fields."""
import math
import uuid
from pathlib import Path
from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from app.core.instrument_driver import load_profile
from app.core.sequence_engine import resolve_profile_path
from app.gui.criteria_editor import CriteriaDialog, summary
from app.gui.i18n import tr

SYSTEM_ACTIONS = {'delay': 'Delay', 'log': 'Log Message', 'stop': 'Stop', 'check_limit': 'Check Limit'}
LABELS = {
    'set_voltage': 'Set Voltage',
    'set_current': 'Set Current',
    'output_on': 'Output ON',
    'output_off': 'Output OFF',
    'measure_voltage': 'Measure Voltage',
    'measure_current': 'Measure Current',
    'get_output_state': 'Read Output State',
    'set_ocp': 'Enable OCP',
    'disable_coupling': 'Disable Coupling',
}
WIDTHS = [75, 170, 100, 180, 140, 65, 130, 190, 110]

def normalize_step_ids(steps: list[dict], used: set[str] | None = None) -> list[dict]:
    seen = used if used is not None else set()
    normalized = []
    for step in steps:
        copy = dict(step)
        sid = str(copy.get('id') or '').strip()
        while not sid or sid in seen:
            sid = uuid.uuid4().hex[:8]
        seen.add(sid)
        copy['id'] = sid
        normalized.append(copy)
    return normalized

class StepTable(QWidget):
    changed = Signal()

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.profiles = {}
        self.loading = False
        self.criteria = {}
        self.measurement_names = {}
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            tr('col.enabled', 'Enabled'),
            tr('col.instrument', 'Instrument'),
            tr('col.channel', 'Channel'),
            tr('col.action', 'Action'),
            tr('col.value', 'Value / Text'),
            tr('col.unit', 'Unit'),
            tr('col.save_as', 'Save As'),
            tr('col.criteria', 'Criteria'),
            tr('col.step_id', 'Step ID'),
        ])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        settings = QSettings('InstrumentAutomationStudio', 'GUI')
        widths = settings.value('widths/' + key, WIDTHS)
        self.table.setColumnHidden(8, True)
        if not isinstance(widths, list) or len(widths) != 9:
            widths = WIDTHS
        for i, width in enumerate(widths):
            try:
                self.table.setColumnWidth(i, max(55, int(width)))
            except (ValueError, TypeError):
                self.table.setColumnWidth(i, WIDTHS[i])
        header.sectionResized.connect(self.save_widths)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        for label, fn in [
            (tr('btn.add_step', 'Add Step'), self.add_step),
            (tr('btn.delete', 'Delete'), self.delete_step),
            (tr('btn.duplicate', 'Duplicate'), self.duplicate),
            (tr('btn.up', 'Up'), lambda: self.move(-1)),
            (tr('btn.down', 'Down'), lambda: self.move(1)),
        ]:
            button = QPushButton(label)
            button.clicked.connect(fn)
            bar.addWidget(button)
        self.table.itemChanged.connect(self.item_changed)

    def item_changed(self, item):
        if self.loading:
            return
        # if item.column() == 6:
        #     row = item.row()
        #     sid = self.table.item(row, 8).text()
        #     old = self.measurement_names.get(sid, sid)
        #     new = self.measurement_id(row)
        #     if old != new and old in self.criteria and new not in self.criteria:
        #         self.criteria[new] = self.criteria.pop(old)
        #     self.measurement_names[sid] = new
        #     self.update_criteria_label(row)
        self.changed.emit()

    def save_widths(self, *_):
        QSettings('InstrumentAutomationStudio', 'GUI').setValue(
            'widths/' + self.key,
            [self.table.columnWidth(i) for i in range(9)],
        )

    def set_profiles(self, bindings, app_root):
        drafts = self.to_steps(validate=False) if self.table.rowCount() else []
        root = Path(app_root)
        self.profiles = {
            role: load_profile(resolve_profile_path(root, spec['profile']))
            for role, spec in bindings.items()
        }
        self.load_steps(drafts)

    def action_spec(self, role, action):
        return self.profiles.get(role, {}).get('actions', {}).get(action, {})

    def create_combo(self):
        return QComboBox()

    def add_step(self, step=None):
        if isinstance(step, bool):
            step = None
        step = step or {'id': uuid.uuid4().hex[:8], 'action': 'delay', 'params': {'seconds': 1}, 'enabled': True}
        row = self.table.rowCount()
        was_loading = self.loading
        self.loading = True
        self.table.insertRow(row)
        check = QTableWidgetItem()
        check.setFlags(
            Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable
        )
        check.setCheckState(
            Qt.CheckState.Checked if step.get('enabled', True) else Qt.CheckState.Unchecked
        )
        self.table.setItem(row, 0, check)
        role = step.get('role', 'System')
        inst = self.create_combo()
        inst.addItem('System', 'System')
        for r, p in self.profiles.items():
            inst.addItem(f'{r} ({p["model"]})', r)
        if inst.findData(role) < 0:
            inst.addItem(f'Missing: {role}', role)
        inst.setCurrentIndex(inst.findData(role))
        self.table.setCellWidget(row, 1, inst)
        channel = self.create_combo()
        self.table.setCellWidget(row, 2, channel)
        action = self.create_combo()
        self.table.setCellWidget(row, 3, action)
        self.table.setItem(row, 4, QTableWidgetItem(''))
        unit = QTableWidgetItem('')
        unit.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.table.setItem(row, 5, unit)
        self.table.setItem(row, 6, QTableWidgetItem(step.get('save_as', '')))
        criterion = QPushButton('Set Criteria')
        self.table.setCellWidget(row, 7, criterion)
        sid = QTableWidgetItem(step.get('id') or uuid.uuid4().hex[:8])
        sid.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.table.setItem(row, 8, sid)

        inst.currentIndexChanged.connect(lambda _, w=inst: self.update_actions(self.widget_row(w)))
        action.currentIndexChanged.connect(lambda _, w=action: self.update_fields(self.widget_row(w)))
        criterion.clicked.connect(lambda _, w=criterion: self.edit_criteria(self.widget_row(w)))
        self.update_actions(row, step.get('action'), step.get('params', {}))
        self.loading = was_loading
        if not self.loading:
            self.changed.emit()

    def widget_row(self, widget):
        for row in range(self.table.rowCount()):
            if any(self.table.cellWidget(row, col) is widget for col in (1, 2, 3, 7)):
                return row
        return -1

    def update_actions(self, row, selected=None, params=None):
        if row < 0:
            return
        role = self.table.cellWidget(row, 1).currentData()
        combo = self.table.cellWidget(row, 3)
        selected = selected or combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        options = SYSTEM_ACTIONS if role == 'System' else self.profiles.get(role, {}).get('actions', {})
        for action in options:
            combo.addItem(LABELS.get(action, action.replace('_', ' ').title()), action)
        if selected and combo.findData(selected) < 0:
            combo.addItem(f'Unsupported: {selected}', selected)
        if combo.count():
            combo.setCurrentIndex(max(0, combo.findData(selected)))
        combo.blockSignals(False)
        self.update_fields(row, params)

    def update_fields(self, row, params=None):
        if row < 0:
            return
        role = self.table.cellWidget(row, 1).currentData()
        action = self.table.cellWidget(row, 3).currentData()
        spec = self.action_spec(role, action)
        template = spec.get('command', spec.get('query', ''))
        channel = self.table.cellWidget(row, 2)
        old_ch = (params or {}).get('channel', channel.currentData())
        channel.blockSignals(True)
        channel.clear()
        profile_channels = self.profiles.get(role, {}).get('channels', [])
        needs_channel = '{channel}' in template or (
            action in ('output_on', 'output_off') and bool(profile_channels)
        )
        if needs_channel:
            for c in profile_channels:
                channel.addItem(f'CH{c}', c)
            if old_ch is not None and channel.findData(old_ch) < 0:
                channel.addItem(f'CH{old_ch} (unknown)', old_ch)
            channel.setCurrentIndex(max(0, channel.findData(old_ch)))

        channel.blockSignals(False)

        item = self.table.item(row, 4)
        if params is not None:
            if action == 'delay':
                raw = params.get('seconds', 1)
            elif action == 'log':
                raw = params.get('message', '')
            elif action == 'check_limit':
                raw = params.get('measurement_id', '')
            else:
                raw = params.get('value', '')
            item.setText(str(raw))
        else:
            item.setText('1' if action == 'delay' else '')
        editable = (
            action in SYSTEM_ACTIONS and action in ('delay', 'log', 'check_limit')
            or '{value}' in template
        )
        item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | (Qt.ItemFlag.ItemIsEditable if editable else Qt.ItemFlag.NoItemFlags)
        )
        unit = 's' if action == 'delay' else spec.get('value', {}).get('unit', spec.get('unit', ''))
        self.table.item(row, 5).setText(unit)
        save = self.table.item(row, 6)
        measuring = bool(action and action.startswith('measure_'))
        save.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | (Qt.ItemFlag.ItemIsEditable if measuring else Qt.ItemFlag.NoItemFlags)
        )
        if not measuring:
            save.setText('')
        button = self.table.cellWidget(row, 7)
        button.setEnabled(measuring)
        self.update_criteria_label(row)
        if not self.loading:
            self.changed.emit()

    def step_id(self, row):
        return self.table.item(row, 8).text()

    def measurement_id(self, row):
        return self.table.item(row, 6).text().strip() or self.table.item(row, 8).text()

    def update_criteria_label(self, row):
        button = self.table.cellWidget(row, 7)
        if button:
            sid = self.step_id(row)
            mid = self.measurement_id(row)
            rule = self.criteria.get(sid) or self.criteria.get(mid)
            button.setText(summary(rule))

    def edit_criteria(self, row):
        if row < 0:
            return
        action = self.table.cellWidget(row, 3).currentData()
        if not action or not action.startswith('measure_'):
            return
        sid = self.step_id(row)
        mid = self.measurement_id(row)
        unit = self.table.item(row, 5).text()
        current = self.criteria.get(sid) or self.criteria.get(mid)
        dlg = CriteriaDialog(mid, unit, current, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                self.criteria[sid] = dlg.data()
            except ValueError as exc:
                QMessageBox.warning(self, 'Invalid Criteria', str(exc))
                return
            self.update_criteria_label(row)
            self.changed.emit()

    def to_steps(self, validate=True):
        steps = []
        for r in range(self.table.rowCount()):
            role = self.table.cellWidget(r, 1).currentData()
            action = self.table.cellWidget(r, 3).currentData()
            if not action:
                raise ValueError(f'Row {r + 1}: no Action')
            spec = self.action_spec(role, action)
            template = spec.get('command', spec.get('query', ''))
            if validate and role != 'System' and action not in self.profiles.get(role, {}).get('actions', {}):
                raise ValueError(f'Row {r + 1}: unsupported {role}.{action}')
            params = {}
            channel = self.table.cellWidget(r, 2).currentData()
            profile_channels = self.profiles.get(role, {}).get('channels', [])
            needs_channel = '{channel}' in template or (
                action in ('output_on', 'output_off') and bool(profile_channels)
            )
            if needs_channel:
                if validate and channel not in profile_channels:
                    raise ValueError(f'Row {r + 1}: invalid channel')
                if channel is not None:
                    params['channel'] = channel
            raw = self.table.item(r, 4).text().strip()
            if '{value}' in template:
                if validate:
                    try:
                        value = float(raw)
                    except ValueError:
                        raise ValueError(f'Row {r + 1}: numeric value required')
                    if not math.isfinite(value):
                        raise ValueError(f'Row {r + 1}: finite value required')
                    limits = spec.get('value', {})
                    if not limits.get('minimum', -math.inf) <= value <= limits.get('maximum', math.inf):
                        raise ValueError(f'Row {r + 1}: outside Profile limits')
                    params['value'] = value
                else:
                    params['value'] = raw
            elif action == 'delay':
                if validate:
                    try:
                        seconds = float(raw)
                    except ValueError:
                        raise ValueError(f'Row {r + 1}: invalid delay')
                    if not math.isfinite(seconds) or not 0 <= seconds <= 3600:
                        raise ValueError(f'Row {r + 1}: delay must be 0..3600 s')
                    params['seconds'] = seconds
                else:
                    params['seconds'] = raw
            elif action == 'log':
                params['message'] = raw
            elif action == 'check_limit':
                if validate and not raw:
                    raise ValueError(f'Row {r + 1}: measurement ID required')
                params['measurement_id'] = raw
            step = {
                'id': self.table.item(r, 8).text(),
                'action': action,
                'params': params,
                'enabled': self.table.item(r, 0).checkState() == Qt.CheckState.Checked,
            }
            if role != 'System':
                step['role'] = role
            if action.startswith('measure_'):
                name = self.table.item(r, 6).text().strip()
                if name:
                    step['save_as'] = name
                sid = step['id']
                rule = self.criteria.get(sid) or self.criteria.get(name)
                if rule:
                    step['criteria'] = rule
            steps.append(step)
        return steps

    def load_steps(self, steps):
        self.loading = True
        self.table.setRowCount(0)
        for step in normalize_step_ids(steps):
            self.add_step(step)
            if step.get('criteria'):
                self.criteria[step['id']] = step['criteria']
        self.loading = False
        self.measurement_names = {
            self.table.item(row, 8).text(): self.measurement_id(row)
            for row in range(self.table.rowCount())
        }
        for row in range(self.table.rowCount()):
            self.update_criteria_label(row)

    def delete_step(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self.changed.emit()

    def duplicate(self):
        row = self.table.currentRow()
        if row < 0:
            return
        step = dict(self.to_steps(validate=False)[row])
        step['id'] = uuid.uuid4().hex[:8]
        self.add_step(step)

    def move(self, delta):
        row = self.table.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.table.rowCount():
            return
        drafts = self.to_steps(validate=False)
        drafts[row], drafts[target] = drafts[target], drafts[row]
        self.load_steps(drafts)
        self.table.selectRow(target)


class SequenceEditor(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.main = StepTable('main')
        self.shutdown = StepTable('shutdown')
        self.tabs.addTab(self.main, tr('tab.main_sequence', 'Main Sequence'))
        self.tabs.addTab(self.shutdown, tr('tab.normal_shutdown', 'Normal Shutdown'))

    def set_profiles(self, bindings, app_root):
        self.main.set_profiles(bindings, app_root)
        self.shutdown.set_profiles(bindings, app_root)

    def load_data(self, sequence_data):
        used: set[str] = set()
        main_steps = normalize_step_ids(sequence_data.get('steps', []), used)
        shutdown_steps = normalize_step_ids(sequence_data.get('normal_shutdown', []), used)
        self.main.load_steps(main_steps)
        self.shutdown.load_steps(shutdown_steps)

    def data(self, validate=True):
        return {
            'steps': self.main.to_steps(validate=validate),
            'normal_shutdown': self.shutdown.to_steps(validate=validate),
        }

    def set_criteria(self, criteria):
        self.main.criteria = criteria
        self.shutdown.criteria = criteria
        for table in (self.main, self.shutdown):
            for row in range(table.table.rowCount()):
                table.update_criteria_label(row)

    def criteria_data(self):
        return self.main.criteria
