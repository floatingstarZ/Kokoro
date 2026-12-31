"""Collect end-to-end per-case wall intervals around unchanged frozen inference. Always uses Weekly admission."""
from contextlib import contextmanager
from unittest.mock import patch
import sys,time,uuid,threading
from collections import Counter
from datetime import datetime
from pathlib import Path
from fsdata import OUT,save,read,ident,digest,stamp
def run(argv):
    assert argv[0] in ('all','infer') and '--run' in argv
    import allowance,engine,fscall
    name,split=argv[1:3]
    assert name.replace('_','').replace('-','').isalnum() and split in ('test','confirm')
    from trial import outputs
    if (outputs(name,split)/'answers.json').exists():
        return allowance.run(['locked.py',*argv])
    batch=OUT/'durations'/name/split/str(uuid.uuid4())
    state=threading.local()
    engine_exec=engine.execute
    begin_lease=fscall.lease
    @contextmanager
    def measured_slot():
        with begin_lease() as slot:
            if getattr(state,'timed',False):state.calls+=1
            yield slot
    def timed(row,folder,method,mode,live):
        start=time.monotonic_ns();at=stamp()
        state.timed=True;state.calls=0
        try:
            record=engine_exec(row,folder,method,mode,live)
            elapsed=time.monotonic_ns()-start
        finally:state.timed=False
        key=ident(row)
        receipt=dict(duration_ns=elapsed,at=at,end=stamp(),id=key,admitted=state.calls,answer=digest(record))
        save(batch/(key+'.json'),receipt)
        return record
    with patch.object(engine,'execute',timed),patch.object(fscall,'lease',measured_slot):
        allowance.run(['locked.py',*argv])
if __name__=='__main__':run(sys.argv[1:])
