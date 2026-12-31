"""Get an exact count of uncached Reader requests before a dev-only change. No new calls."""
from collections import Counter
import importlib,sys
from fsdata import *
from fscall import make_spec,digest,verify

def forecast(name,mode='active'):
    pkg=importlib.import_module(name)
    tally=Counter();revised=Counter()
    for r in cases('dev'):
        obj,prompt,schema=pkg.prepare(r,mode,False)
        calls=obj['trace']['calls']
        tally['search']+=len(calls)
        spec=make_spec('reader',prompt,schema,r,'answer')
        path=OUT/'rpc/reader/calls'/(digest(spec)+'.json')
        if path.exists():
            verify(OUT/'rpc/reader',digest(spec),spec)
            tally['reader_reuse']+=1
        else:revised[r['suite']]+=1
    print(name,mode,tally,'new reader',sum(revised.values()),revised,flush=True)
if __name__=='__main__':forecast(*sys.argv[1:])
