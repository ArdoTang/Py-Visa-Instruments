"""Dialog to edit log_template.columns stored in script_settings.json."""
from app.gui.locales.i18n import tr
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

AVAILABLE_COLUMNS = ['SN', 'Step', 'Item', 'Value', 'Unit', 'Criteria', 'Result']


class LogTemplateDialog(QDialog):
    def __init__(self, columns: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('title.edit_log_columns', 'Edit Log Columns'))
        self.resize(380, 360)

        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        self.list_widget.addItems(columns)
        layout.addWidget(self.list_widget)

        bar = QHBoxLayout()
        for label, fn in [
            (tr('btn.add', 'Add'), self.add_column),
            (tr('btn.remove', 'Remove'), self.remove_column),
            (tr('btn.up', 'Up'), lambda: self.move_column(-1)),
            (tr('btn.down', 'Down'), lambda: self.move_column(1)),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            bar.addWidget(btn)
        layout.addLayout(bar)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add_column(self):
        name, ok = QInputDialog.getItem(
            self,
            'Add Log Column',
            'Column name (or type custom):',
            AVAILABLE_COLUMNS,
            0,
            True,
        )
        name = name.strip()
        if not ok or not name:
            return
        if name in self.columns():
            QMessageBox.warning(self, 'Duplicate Column', f'Column "{name}" already exists.')
            return
        self.list_widget.addItem(name)

    def remove_column(self):
        row = self.list_widget.currentRow()
        if row >= 0:
            self.list_widget.takeItem(row)

    def move_column(self, delta: int):
        row = self.list_widget.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.list_widget.count():
            return
        item = self.list_widget.takeItem(row)
        self.list_widget.insertItem(target, item)
        self.list_widget.setCurrentRow(target)

    def columns(self) -> list[str]:
        return [self.list_widget.item(i).text() for i in range(self.list_widget.count())]

    def accept(self):
        if not self.columns():
            QMessageBox.warning(self, 'Columns Required', 'Keep at least one CSV column.')
            return
        super().accept()
