"""Synchronous admission control. Reads Weekly on demand. Never initiates jobs or schedules itself."""
from contextlib import contextmanager
from pathlib import Path
import json,os,runpy,sys,threading,time
from datetime import datetime
import weekly
from fsdata import W,SRC,stamp
STOP=W/'STOP'
HISTORY=W/'weekly.jsonl'
def log(entry):
    W.mkdir(parents=True,exist_ok=True)
    with HISTORY.open('a') as f:
        f.write(json.dumps(entry,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())

class Admission:
    def __init__(self,task,lookup=weekly.lookup,path=STOP,record=log):
        self.task=task;self.lookup=lookup;self.path=path;self.record=record
        self.lock=threading.Lock()
        self.left=0;self.until=0;self.suspended=False;self.admitted=0
    def check(self):
        if self.suspended or self.path.exists():
            self.suspended=True
            raise RuntimeError('New model work suspended. Read fs900/STOP and verify recovery.')
    def poll(self):
        self.check()
        try:
            reply=self.lookup()
        except Exception as e:
            reply=dict(at=stamp(),source='account/rateLimits/read',weekly=None,error=type(e).__name__)
        reply.update(task=self.task,admitted=self.admitted)
        self.record(reply)
        value=reply['weekly']
        print('Weekly',reply['at'],value,'remaining %',self.admitted,'calls admitted',flush=True)
        if value is None:
            self.suspended=True
            raise RuntimeError('Could not verify current Weekly. No new calls admitted.')
        margin=value-weekly.STOP_PERCENT
        if margin<=0:
            self.suspended=True
            try:
                with self.path.open('x') as f:f.write(json.dumps(reply,ensure_ascii=False)+'\n')
            except FileExistsError:pass
            raise RuntimeError(f'Weekly at or below {weekly.STOP_PERCENT}%. Safe checkpoint, do not resume without verification.')
        self.left=64 if margin>8 else 24 if margin>2 else 8 if margin>1 else 1
        self.until=time.monotonic()+150
    def take(self):
        with self.lock:
            self.check()
            if not self.left or time.monotonic()>=self.until:self.poll()
            self.check()
            self.left-=1;self.admitted+=1

def run(argv):
    command=argv[0]
    assert command in ('engine.py','grade.py','locked.py') and '--run' in argv
    assert '--lanes' not in argv or int(argv[argv.index('--lanes')+1])<=8
    a=Admission(argv)
    a.poll()
    import fscall
    lease=fscall.lease
    @contextmanager
    def admit():
        with lease() as lane:
            a.take()
            yield lane
    fscall.lease=admit
    saved=sys.argv
    try:
        sys.argv=argv
        runpy.run_path(str(SRC/command),run_name='__main__')
    finally:
        fscall.lease=lease;sys.argv=saved
        print('Admitted',a.admitted,flush=True)
if __name__=='__main__':run(sys.argv[1:])
