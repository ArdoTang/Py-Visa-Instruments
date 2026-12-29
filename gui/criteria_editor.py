"""Per-measurement criteria editor. No instrument I/O."""
from PySide6.QtWidgets import (QDialog,QFormLayout,QComboBox,QDoubleSpinBox,QCheckBox,
    QDialogButtonBox,QLabel)

TYPES=['range','maximum','minimum','target_tolerance','equal','not_equal']
class CriteriaDialog(QDialog):
    def __init__(self,measurement_id,unit,existing=None,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Criteria: '+measurement_id)
        self.resize(410,290)
        self.unit=unit
        old=(existing or {}).get('criteria') or {}
        form=QFormLayout(self)
        form.addRow('Measurement',QLabel(measurement_id))
        form.addRow('Unit',QLabel(unit or '(none)'))
        self.kind=QComboBox();self.kind.addItems(TYPES)
        self.kind.setCurrentText(old.get('type','range'));form.addRow('Type',self.kind)
        self.numbers={}
        for key in ['minimum','maximum','target','tolerance','value']:
            spin=QDoubleSpinBox();spin.setDecimals(8);spin.setRange(-1e12,1e12)
            spin.setValue(float(old.get(key,0)))
            form.addRow(key.replace('_',' ').title(),spin);self.numbers[key]=spin
        self.inclusive=QCheckBox('Include boundary');self.inclusive.setChecked(old.get('inclusive',True));form.addRow(self.inclusive)
        self.fail=QComboBox();self.fail.addItem('Stop & Shutdown','stop_shutdown');self.fail.addItem('Continue','continue')
        self.fail.setCurrentIndex(max(0,self.fail.findData((existing or {}).get('fail_action','stop_shutdown'))))
        form.addRow('On FAIL',self.fail)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
        self.kind.currentTextChanged.connect(self.update_fields);self.update_fields()
    def update_fields(self,*_):
        kind=self.kind.currentText()
        used={'range':{'minimum','maximum'},'minimum':{'minimum'},'maximum':{'maximum'},
              'target_tolerance':{'target','tolerance'},'equal':{'value'},'not_equal':{'value'}}[kind]
        for key,widget in self.numbers.items():widget.setEnabled(key in used)
        self.inclusive.setEnabled(kind in ('range','minimum','maximum'))
    def accept(self):
        from PySide6.QtWidgets import QMessageBox
        try:self.data()
        except ValueError as exc:QMessageBox.warning(self,'Invalid Criteria',str(exc));return
        super().accept()
    def data(self):
        kind=self.kind.currentText()
        keys={'range':['minimum','maximum'],'minimum':['minimum'],'maximum':['maximum'],
              'target_tolerance':['target','tolerance'],'equal':['value'],'not_equal':['value']}[kind]
        criteria={'type':kind,**{k:self.numbers[k].value() for k in keys}}
        if kind in ('range','minimum','maximum'):criteria['inclusive']=self.inclusive.isChecked()
        if kind=='range' and criteria['minimum']>criteria['maximum']:raise ValueError('Minimum must be <= maximum')
        if kind=='target_tolerance' and criteria['tolerance']<0:raise ValueError('Tolerance must be >= 0')
        return {'unit':self.unit,'criteria':criteria,'fail_action':self.fail.currentData()}

def summary(entry):
    if not entry:return 'Set Criteria'
    c=entry.get('criteria',{});t=c.get('type','');unit=entry.get('unit','')
    if t=='range':s=f"{c.get('minimum')} ~ {c.get('maximum')}"
    elif t=='maximum':s=f"<= {c.get('maximum')}"
    elif t=='minimum':s=f">= {c.get('minimum')}"
    elif t=='target_tolerance':s=f"{c.get('target')} +/- {c.get('tolerance')}"
    elif t=='equal':s=f"= {c.get('value')}"
    elif t=='not_equal':s=f"!= {c.get('value')}"
    else:s='Set Criteria'
    return f'{s} {unit}'.strip()
