"""Batch public evaluation stages. Independent of KoKoRo runtime and old score directories."""
import os,sys,time,traceback,fcntl,threading,contextlib,collections
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from fsdata import *
from fsplan import plan,ACTION
from fscall import call,check_env
@contextlib.contextmanager
def owner():
    with (OUT/"batch.lock").open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
def batch(name,items,worker,lanes=8):
    assert 1<=lanes<=8
    ans={};failed=[];start=time.monotonic();seq=iter(items)
    print(stamp(),name,'start',len(items),'lanes',lanes,flush=True)
    with ThreadPoolExecutor(max_workers=lanes) as pool:
        awaiting={}
        while True:
            while len(awaiting)<lanes and len(failed)<3:
                try:entry=next(seq)
                except StopIteration:break
                awaiting[pool.submit(worker,entry)]=entry
            if not awaiting:break
            done,_=wait(awaiting,return_when=FIRST_COMPLETED)
            for fut in done:
                r=awaiting.pop(fut)
                try:ans[ident(r)]=fut.result()
                except Exception as err:
                    print(stamp(),ident(r),type(err).__name__,str(err)[:200],flush=True)
                    traceback.print_exc()
                    failed.append(ident(r))
                if len(ans)%20==0 or len(ans)==len(items):
                    print(stamp(),name,len(ans),'/',len(items),'s',round(time.monotonic()-start,2),'fail',len(failed),flush=True)
    if failed or len(ans)!=len(items):raise RuntimeError(repr(failed))
    return ans
def decide(row,variant,live):
    key,out,cache=call('search',plan(row,variant),ACTION,row,'first',live)
    return {'key':key,'action':out}
if __name__=="__main__":
    with owner():
        check_env()
        split,variant=sys.argv[1:3]
        live='--run' in sys.argv
        rows=cases(split)
        res=batch('search-'+variant,rows,lambda r: decide(r,variant,live))
        save(OUT/'plans'/f'{split}-{variant}.json',res)
        print('decision counts',collections.Counter(v['action']['mode'] for v in res.values()))
