import json,threading,uuid
from datetime import datetime
from gui.manual_worker import ManualWorker
from gui.sequence_editor import SequenceEditor
from gui.instrument_editor import InstrumentEditor,AddInstrumentDialog
from gui.log_formatter import display
from pathlib import Path
from PySide6.QtCore import QObject,Signal,QThread,Qt
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QListWidget,QTextEdit,QPushButton,QLabel,QLineEdit,QFileDialog,QMessageBox,QInputDialog,QFormLayout,QDialog,QDialogButtonBox,QComboBox,QSpinBox,QDoubleSpinBox,QTabWidget,QGridLayout)
from core.sequence_engine import execute,validate
from core.instrument_driver import load_profile
ROOT=Path(__file__).resolve().parent.parent
class Worker(QThread):
    event=Signal(dict);finished_run=Signal(str)
    def __init__(self,folder,sn):super().__init__();self.folder=folder;self.sn=sn;self.stop_flag=threading.Event()
    def run(self):
        try:
            result=execute(self.folder,self.sn,self.stop_flag,self.event.emit,confirm=True)
            self.finished_run.emit(str(result))
        except Exception as e:self.finished_run.emit('ERROR: '+str(e))
class ManualDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        self.allow_close=False
        self.setWindowTitle('Manual Control')
        self.resize(640,440)
        self.setMinimumSize(520,360)
        self.setModal(False)
    def closeEvent(self,event):
        if self.allow_close:
            event.accept();return
        self.owner.request_manual_close()
        event.ignore()

class Window(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('Instrument Automation Studio | Initial MVP');self.resize(1200,750)
        self.folder=ROOT/'projects'/'example';self.worker=None;self.manual=None;self.manual_busy=False;self.manual_dialog=None;self.manual_closing=False
        outer=QWidget();self.setCentralWidget(outer);layout=QVBoxLayout(outer)
        bar=QHBoxLayout();layout.addLayout(bar)
        self.sn=QLineEdit();self.sn.setPlaceholderText('Scan / enter SN');bar.addWidget(QLabel('SN'));bar.addWidget(self.sn)
        for label,fn in [('Run',self.run_script),('Stop',self.stop_script),('Validate',self.validate_script),('Manual Control',self.show_manual_dialog)]:
            b=QPushButton(label);b.clicked.connect(fn);bar.addWidget(b)
        split=QSplitter(Qt.Horizontal);layout.addWidget(split,3)
        left=QWidget();lv=QVBoxLayout(left);lv.addWidget(QLabel('Bench / Instruments'))
        self.bench=QListWidget();lv.addWidget(self.bench)
        row=QHBoxLayout();lv.addLayout(row)
        for label,fn in [('Add Instrument',self.add_instrument),('Remove',self.remove_instrument),('Scan',self.scan_instruments)]:
            btn=QPushButton(label);btn.clicked.connect(fn);row.addWidget(btn)
        split.addWidget(left)
        middle=QWidget();mv=QVBoxLayout(middle);mv.addWidget(QLabel('Selected Instrument Settings'))
        self.settings=InstrumentEditor(ROOT);mv.addWidget(self.settings)
        btn=QPushButton('Save Instrument');btn.clicked.connect(self.save_bindings);mv.addWidget(btn)
        split.addWidget(middle)
        right=QWidget();rv=QVBoxLayout(right);rv.addWidget(QLabel('Sequence Editor'))
        self.sequence=SequenceEditor();rv.addWidget(self.sequence)
        btn=QPushButton('Save Project / Sequence');btn.clicked.connect(self.save_script);rv.addWidget(btn)
        split.addWidget(right);split.setSizes([220,340,640])
        self.bench.currentTextChanged.connect(self.show_binding)
        self.sequence_maximized=False;self.splitter=split;self.bench_panel=left;self.settings_panel=middle
        self.split_sizes=[220,340,640]
        maximize=QPushButton('Maximize Sequence');maximize.clicked.connect(self.toggle_sequence_maximize)
        rv.insertWidget(1,maximize);self.maximize_button=maximize
        self.manual_role=None
        logbar=QHBoxLayout();layout.addLayout(logbar)
        logbar.addWidget(QLabel('Execution Log'))
        self.log_level=QComboBox();self.log_level.addItems(['Normal','Detail']);logbar.addWidget(self.log_level)
        clear=QPushButton('Clear Display');logbar.addWidget(clear)
        folderbtn=QPushButton('Open Log Folder');folderbtn.clicked.connect(self.open_log_folder);logbar.addWidget(folderbtn)
        self.log=QTextEdit();self.log.setReadOnly(True);layout.addWidget(self.log,2);clear.clicked.connect(self.log.clear)
        menu=self.menuBar().addMenu('File')
        for title,fn in [('New Project',self.new_project),('Open Project',self.open_project),('Save Project',self.save_project),('New Instrument Profile',self.new_instrument)]:menu.addAction(title,fn)
        self.load_project()
    def alert(self,e):QMessageBox.warning(self,'Validation / Error',str(e))
    def read(self,name):return json.loads((self.folder/name).read_text(encoding='utf-8'))
    def write(self,name,data):(self.folder/name).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
    def load_project(self):
        try:
            self.bindings=self.read('instruments.json')
            self.bench.clear();self.bench.addItems(self.bindings)
            self.settings.bind(self.folder,self.bindings)
            self.sequence.main.load_steps([]);self.sequence.shutdown.load_steps([])
            self.sequence.set_profiles(self.bindings,self.folder)
            self.sequence.load_data(self.read('sequence.json'))
            self.sequence.set_criteria(self.read('criteria.json'))
            if self.manual_dialog is not None:
                self.manual_role.clear();self.manual_role.addItems(self.bindings)
            self.setWindowTitle('Instrument Automation Studio | '+str(self.folder))
            if self.bench.count():self.bench.setCurrentRow(0)
        except Exception as e:self.alert(e)
    def show_binding(self,role):
        if role:self.settings.select(role)
    def save_bindings(self):
        # Instrument identity must be saved independently of unfinished Sequence drafts.
        try:
            self.settings.save()
            self.write('instruments.json',self.bindings)
            self.sequence.set_profiles(self.bindings,self.folder)
            self.log.append('Instrument information saved')
            return True
        except Exception as e:self.alert(e);return False
    def save_script(self):
        try:
            data=self.sequence.data();data['project_id']=self.read('project.json')['id']
            from core.sequence_engine import validate
            profiles={role:load_profile(self.folder/spec['profile']) for role,spec in self.bindings.items()}
            validate(data,self.bindings,profiles)
            self.write('sequence.json',data)
            self.write('criteria.json',self.sequence.criteria_data())
            self.log.append('Project sequence and criteria saved')
            return True
        except Exception as e:self.alert(e);return False
    def save_project(self):
        return self.save_script()
    def validate_script(self):
        try:
            data=self.sequence.data()
            profiles={role:load_profile(self.folder/spec['profile']) for role,spec in self.bindings.items()}
            validate(data,self.bindings,profiles)
            self.log.append('Sequence validated (hardware NOT verified)')
            return True
        except Exception as e:self.alert(e);return False
    def add_instrument(self):
        if self.manual and self.manual.isRunning():self.alert('Disconnect Manual Control first');return
        dialog=AddInstrumentDialog(ROOT,self.bindings,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            role,data=dialog.result_data(self.folder)
            self.bindings[role]=data
            self.write('instruments.json',self.bindings)
            self.sequence.set_profiles(self.bindings,self.folder)
            self.bench.clear();self.bench.addItems(self.bindings);self.settings.bind(self.folder,self.bindings)
            self.bench.setCurrentRow(list(self.bindings).index(role))
    def remove_instrument(self):
        role=self.bench.currentItem().text() if self.bench.currentItem() else None
        if not role:return
        if self.manual and self.manual.isRunning():self.alert('Disconnect Manual Control first');return
        draft=self.sequence.data(validate=False)
        used=[s for s in draft['steps']+draft['normal_shutdown'] if s.get('role')==role]
        if used:self.alert('Instrument is referenced by Sequence. Remove its steps first.');return
        if QMessageBox.question(self,'Remove Instrument',f'Remove {role} from Bench?')!=QMessageBox.StandardButton.Yes:return
        self.bindings.pop(role);self.write('instruments.json',self.bindings)
        self.sequence.set_profiles(self.bindings,self.folder)
        self.bench.clear();self.bench.addItems(self.bindings);self.settings.bind(self.folder,self.bindings)
        if self.bench.count():self.bench.setCurrentRow(0)
    def scan_instruments(self):
        if self.manual and self.manual.isRunning():self.alert('Disconnect Manual Control first');return
        from PySide6.QtCore import QThread
        class ScanWorker(QThread):
            done=Signal(object)
            def run(self):
                try:
                    import pyvisa
                    from instrument_discovery import scan
                    rm=pyvisa.ResourceManager()
                    try:self.done.emit(scan(rm))
                    finally:rm.close()
                except Exception as e:self.done.emit(e)
        self.scan_worker=ScanWorker(self)
        def result(value):
            if isinstance(value,Exception):self.alert(value);return
            lines=[f'{addr} | {v.get("vendor", "")} {v.get("model", "")} | SN: {v.get("serial", "")}' for addr,v in value.items()]
            QMessageBox.information(self,'Discovered Instruments','\n'.join(lines) if lines else 'No VISA instruments found')
        self.scan_worker.done.connect(result);self.scan_worker.start()
    def toggle_sequence_maximize(self):
        if not self.sequence_maximized:
            self.split_sizes=self.splitter.sizes()
            self.bench_panel.hide();self.settings_panel.hide()
            self.maximize_button.setText('Restore Layout')
            self.sequence_maximized=True
        else:
            self.bench_panel.show();self.settings_panel.show()
            self.splitter.setSizes(self.split_sizes)
            self.maximize_button.setText('Maximize Sequence')
            self.sequence_maximized=False
    def open_log_folder(self):
        import os
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        folder=ROOT/'log'/self.folder.name
        folder.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder.resolve())))
    def show_run_event(self,record):
        self.log.append(display(record,self.log_level.currentText()=='Detail'))
    def run_script(self):
        if self.worker and self.worker.isRunning():return
        if self.manual and self.manual.isRunning():self.alert('Disconnect Manual Control before running a sequence');return
        if not self.validate_script():return
        sn=self.sn.text().strip()
        if not sn or len(sn)>64 or not all(c.isalnum() or c in '_-' for c in sn):self.alert('SN required (letters/numbers/_/-, max 64)');return
        msg='Confirm wiring, polarity, protection, voltage/current limits, channel mapping and safe power sequencing.\nProfiles are unverified; do not enable output without manual review. Proceed?'
        if QMessageBox.question(self,'Hardware Safety Confirmation',msg)!=QMessageBox.Yes:return
        
        if not self.save_script():return
        self.worker=Worker(self.folder,sn);self.worker.event.connect(self.show_run_event);self.worker.finished_run.connect(lambda x:self.log.append('Run result: '+x));self.worker.start()
    def stop_script(self):
        if self.worker and self.worker.isRunning():self.worker.stop_flag.set();self.log.append('Stop requested; waiting for current VISA operation and fallback shutdown')
    def new_project(self):
        name,ok=QInputDialog.getText(self,'New Project','Project ID (letters/numbers/_/-):')
        if not ok or not name:return
        if self.manual and self.manual.isRunning():self.alert('Disconnect Manual Control first');return
        if not all(c.isalnum() or c in '_-' for c in name):self.alert('Invalid project ID');return
        dest=ROOT/'projects'/name
        if dest.exists():self.alert('Project exists');return
        import shutil
        shutil.copytree(ROOT/'projects'/'example',dest);p=json.loads((dest/'project.json').read_text());p['id']=name;(dest/'project.json').write_text(json.dumps(p,indent=2));q=json.loads((dest/'sequence.json').read_text());q['project_id']=name;(dest/'sequence.json').write_text(json.dumps(q,indent=2));self.folder=dest;self.load_project()
    def open_project(self):
        folder=QFileDialog.getExistingDirectory(self,'Open Project',str(ROOT/'projects'))
        if folder:
            if self.manual and self.manual.isRunning():self.alert('Disconnect Manual Control first');return
            self.folder=Path(folder);self.load_project()
    def new_instrument(self):
        name,ok=QInputDialog.getText(self,'New Instrument','Vendor_Model (e.g. Acme_Model1):')
        if not ok or not name:return
        if not all(c.isalnum() or c=='_' for c in name) or '_' not in name:self.alert('Use Vendor_Model');return
        vendor,model=name.split('_',1);p={'schema_version':1,'vendor':vendor,'model':model,'type':'other','channels':[],'connection':{'timeout_ms':5000,'read_termination':None,'write_termination':'\n'},'actions':{'identify':{'query':'*IDN?','response':'str'}},'verification_status':'READ ONLY / UNVERIFIED'}
        path=ROOT/'drivers'/'profiles'/f'{name}.json'
        if path.exists():self.alert('Profile exists');return
        path.write_text(json.dumps(p,indent=2),encoding='utf-8');self.log.append(f'Created read-only profile: {path}. Edit JSON before use.')
    def import_export(self):
        self.log.append('Use Open Project / Load Script; project files are portable JSON. Export by copying the project folder.')
    def show_manual_dialog(self):
        if self.manual_dialog is not None:
            self.manual_dialog.show();self.manual_dialog.raise_();self.manual_dialog.activateWindow();return
        dlg=ManualDialog(self);self.manual_dialog=dlg
        outer=QVBoxLayout(dlg)
        form=QFormLayout();outer.addLayout(form)
        self.manual_role=QComboBox();self.manual_role.addItems(self.bindings);form.addRow('Instrument role',self.manual_role)
        self.manual_channel=QSpinBox();self.manual_channel.setRange(1,16);form.addRow('Channel',self.manual_channel)
        self.manual_voltage=QDoubleSpinBox();self.manual_voltage.setDecimals(4);self.manual_voltage.setRange(0,1000);self.manual_voltage.setSuffix(' V');form.addRow('Requested voltage',self.manual_voltage)
        self.manual_current=QDoubleSpinBox();self.manual_current.setDecimals(4);self.manual_current.setRange(0,100);self.manual_current.setSuffix(' A');form.addRow('Requested current / limit',self.manual_current)
        self.manual_status=QLabel('Disconnected / UNKNOWN');self.manual_status.setWordWrap(True);form.addRow('Status',self.manual_status)
        grid=QGridLayout();outer.addLayout(grid)
        # buttons=[('Connect',self.manual_connect),('Apply Settings',self.manual_apply),('Output ON',self.manual_on),('Output OFF',self.manual_off),('Measure V',lambda:self.manual_measure('measure_voltage')),('Measure I',lambda:self.manual_measure('measure_current')),('All OFF / Disconnect',self.manual_disconnect),('Run Selected Step',self.run_selected_step)]
        buttons=[('Connect',self.manual_connect),('Apply Settings',self.manual_apply),('Output ON',self.manual_on),('Output OFF',self.manual_off),('Measure V',lambda:self.manual_measure('measure_voltage')),('Measure I',lambda:self.manual_measure('measure_current')),('All OFF / Disconnect',self.manual_disconnect)]
        for i,(label,fn) in enumerate(buttons):
            b=QPushButton(label);b.clicked.connect(fn);grid.addWidget(b,i//2,i%2)
        outer.addStretch(1)
        dlg.show()
    def request_manual_close(self):
        if self.manual_closing:return
        if self.manual and self.manual.isRunning():
            if self.manual_busy:
                self.alert('Hardware operation pending. Wait for completion before closing.')
                return
            self.manual_closing=True
            self.manual_status.setText('Shutting down outputs and closing VISA sessions...')
            self.manual_busy=True
            self.manual.submit('shutdown','shutdown')
            return
        self.finish_manual_close()
    def finish_manual_close(self):
        if self.manual_dialog is not None:
            self.manual_dialog.allow_close=True
            self.manual_dialog.close()
            self.manual_dialog.deleteLater()
            self.manual_dialog=None
        self.manual_closing=False
    def manual_ready(self):
        if self.worker and self.worker.isRunning():self.alert('Sequence running; manual control locked');return False
        if self.manual_busy:self.alert('Hardware operation pending');return False
        if not self.manual or not self.manual.isRunning():
            self.manual=ManualWorker(self.folder)
            self.manual.event.connect(self.show_manual_event)
            self.manual.reply.connect(self.manual_reply)
            self.manual.failed.connect(self.manual_failed)
            self.manual.finished.connect(self.manual_finished)
            self.manual.start()
            folder=ROOT/'log'/self.folder.name/'manual';folder.mkdir(parents=True,exist_ok=True)
            path=folder/(datetime.now().strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex+'_execution.jsonl')
            self.manual.submit('log','open_log',path)
        return True
    def manual_submit(self,method,*args):
        if not self.manual_ready():return
        self.manual_busy=True
        if self.manual_status is not None:self.manual_status.setText('Working...')
        self.manual.submit(method,method,*args)
    def manual_connect(self):self.manual_submit('connect',self.manual_role.currentText())
    def manual_action(self,action,params,confirmation=False):
        role=self.manual_role.currentText()
        if not role:self.alert('Select instrument role');return
        try:
            profile=load_profile(self.folder/self.bindings[role]['profile'])
            if action not in profile['actions']:self.alert('Unsupported action: '+action);return
            if 'channel' in params and params['channel'] not in profile.get('channels',[]):self.alert('Unsupported channel');return
            if 'value' in params:
                limits=profile['actions'][action].get('value')
                if not limits or not limits['minimum']<=params['value']<=limits['maximum']:self.alert('Value outside profile range');return
            if confirmation:
                message=f'{role} CH{params["channel"]} Output ON?\nConfirm DUT wiring, rail dependency, current/voltage protections, and applied settings.\nProfiles are not hardware verified.'
                if QMessageBox.question(self,'Confirm Output ON',message)!=QMessageBox.Yes:return
            self.manual_submit('operation',role,action,params)
        except Exception as e:self.alert(e)
    def manual_apply(self):
        role=self.manual_role.currentText();ch=self.manual_channel.value()
        try:
            profile=load_profile(self.folder/self.bindings[role]['profile'])
            actions=[]
            for name,value in [('set_voltage',self.manual_voltage.value()),('set_current',self.manual_current.value())]:
                if name not in profile['actions']:continue
                limits=profile['actions'][name].get('value',{})
                if not limits.get('minimum',float('-inf'))<=value<=limits.get('maximum',float('inf')):raise ValueError(name+' outside profile limits')
                actions.append((name,{'channel':ch,'value':value}))
            if not actions:raise ValueError('No supported setting actions')
            if QMessageBox.question(self,'Confirm settings',f'{role} CH{ch}: '+', '.join(f'{a}={v["value"]}' for a,v in actions)+'\nCheck protection and hardware limits before applying.')!=QMessageBox.Yes:return
            if not self.manual_ready():return
            if self.manual_busy:self.alert('Operation pending');return
            self.manual_busy=True
            self.manual.submit('apply','apply',role,actions)
        except Exception as e:self.alert(e)
    def manual_on(self):self.manual_action('output_on',{'channel':self.manual_channel.value()},True)
    def manual_off(self):self.manual_action('output_off',{'channel':self.manual_channel.value()})
    def manual_measure(self,action):
        role=self.manual_role.currentText()
        try:
            p=load_profile(self.folder/self.bindings[role]['profile']);params={'channel':self.manual_channel.value()} if p.get('channels') else {}
            self.manual_action(action,params)
        except Exception as e:self.alert(e)
    def manual_disconnect(self):
        if not self.manual or not self.manual.isRunning():return
        if self.manual_busy:self.alert('Wait for current operation to finish');return
        self.manual_busy=True;self.manual.submit('shutdown','shutdown')
    def show_manual_event(self,event):
        self.log.append(display(event,self.log_level.currentText()=='Detail'))
    def manual_reply(self,key,value):
        if key=='log':return
        self.manual_busy=False
        if self.manual_status is not None:self.manual_status.setText(f'{key}: {value}')
        if key=='shutdown':
            self.manual.submit('quit','quit')
    def manual_failed(self,key,message):
        self.manual_busy=False
        if self.manual_status is not None:self.manual_status.setText('ERROR / UNKNOWN: '+message);self.log.append('ERROR | '+message)
        if key=='shutdown' and self.manual_closing and self.manual and self.manual.isRunning():self.manual.submit('quit','quit')
    def manual_finished(self):
        self.manual_busy=False
        if self.manual_status is not None:self.manual_status.setText('Disconnected / UNKNOWN')
        if self.manual_closing:self.finish_manual_close()
    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            self.alert('Sequence running. Press Stop and wait for shutdown.');event.ignore();return
        if self.manual and self.manual.isRunning():
            self.request_manual_close();event.ignore();return
        event.accept()
def main():
    app=QApplication([]);w=Window();w.show();app.exec()
