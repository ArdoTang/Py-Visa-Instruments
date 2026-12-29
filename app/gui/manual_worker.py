"""Queued, single-owner hardware I/O thread."""
from queue import Queue
from PySide6.QtCore import QThread, Signal
from app.core.manual_control import ManualBench
class ManualWorker(QThread):
    event=Signal(dict);reply=Signal(str,object);failed=Signal(str,str)
    def __init__(self,folder):
        super().__init__();self.folder=folder;self.queue=Queue();self.session=None
    def submit(self,key,method,*args):self.queue.put((key,method,args))
    def run(self):
        self.session=ManualBench(self.folder,self.event.emit)
        while True:
            key,method,args=self.queue.get()
            if method=='quit':
                try:self.session.shutdown()
                except Exception as e:self.failed.emit(key,str(e))
                return
            try:
                if method=='open_log':self.session.log_path=args[0];result=str(args[0])
                else:result=getattr(self.session,method)(*args)
                self.reply.emit(key,result)
            except Exception as e:
                self.session.emit('error',operation=method,message=str(e))
                self.failed.emit(key,str(e))
