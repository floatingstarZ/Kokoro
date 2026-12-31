"""Summarize an executable, per-request routing rule on fully sealed development components."""
from collections import Counter
import importlib
from pick import book
from policy_dev import *

def check(mod):
    agency=importlib.import_module(mod)
    features=book()
    if hasattr(agency,'observe'):
        role=read(OUT/'analysis'/'roles-dev.json')
        assert role['digest']==digest(role['rows']) and role['code']==filehash(SRC/'role_signal.py')
        for k,v in features.items():v['roles']=list(role['rows'][k]['top'])
    keymap={k:agency.choose(v) for k,v in features.items()}
    assert set(keymap.values())<=set(agency.PATHS)
    ref=agency.CONTROL
    first=evaluate(mod,keymap,ref)
    comparison={}
    for ctrl in agency.BASES:
        comparison[ctrl]=evaluate(mod,keymap,ctrl)['delta']
    record=dict(data=first,comparison=comparison,decisions=keymap,code=filehash(SRC/(mod+'.py')))
    save(OUT/'analysis'/('simulation-'+mod+'-dev.json'),record)
    print(mod,Counter(keymap.values()),' '.join(str(round(first['scores'][s]*100,2)) for s in (*CORE,'core','meme','mab')))
    print({k:round(v,2) for k,v in first['costs'].items() if k in ('inference_totalTokens_mean','inference_calls_mean','inference_wall_p95','full_totalTokens_mean')})
    print('Compared with', {k:round(100*v['core']['delta'],2) for k,v in comparison.items()})
    return first
if __name__=='__main__':check(sys.argv[1])
