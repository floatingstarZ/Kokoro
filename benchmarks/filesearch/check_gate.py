"""A gate is a pre-execution policy. Check the actual paths and that no answer was selected after grading."""
from collections import defaultdict,Counter
from statistics import fmean
import sys
from fsdata import *
from grade import outputs,read_answers
from compare import sealed
from confirm_panel import confirm
from check_boundary import masked
import cheap_signals,importlib

def audit(split,name):
    f=outputs(name,split);a,m=read_answers(f)
    mod=importlib.import_module(m['trial']['style'])
    paths=mod.PATHS
    ledgers={}
    for tag in paths:
        parent=outputs(tag,split)
        if (parent/'end.json').is_file():
            ledgers[tag]=read_answers(parent)[0]
    data=confirm()['items'] if split=='confirm' else cases(split)
    grouped=Counter();verified=Counter();applied=Counter();records={}
    for r in data:
        k=ident(r);actual=a[k]
        ctx=read(f/'evidence'/(k+'.json'));tr=ctx['trace']
        assert digest(ctx)==actual['context'] and k not in records
        sig=cheap_signals.inspect(masked(r))
        if hasattr(mod,'observe'):
            from role_signal import signature
            sig['roles']=list(signature(masked(r)))
        desired=mod.choose(sig)
        assert set(tr['gate'])==set(('features','path')) and tr['gate']['features']==sig and tr['gate']['path']==desired
        assert desired in paths
        grouped[desired]+=1
        if actual['calls']:applied[desired]+=1
        if desired in ledgers:
            other=ledgers[desired][k]
            for token in ('id','prefix','memory','preview','calls','key','answer'):
                assert actual[token]==other[token],(token,k)
            ctx['trace'].pop('gate')
            assert digest(ctx)==other['context']
            verified[desired]+=1
        else:
            # A standalone arm need not have been executed on every question.
            # In this case reconstruct the chosen branch only from its sealed RPCs.
            branch,mode=paths[desired]
            expected,msg,schema=branch.prepare(r,mode,False)
            from fscall import make_spec
            assert digest(make_spec('reader',msg,schema,r,'answer'))==actual['key']
            assert expected['trace']['calls']==actual['calls']
            assert expected['body']==ctx['body']
            ctx['trace'].pop('gate')
            assert ctx['trace']==expected['trace']
            verified[desired]+=1
        records[k]=dict(choice=desired,calls=len(actual['calls']),signature=digest(sig))
    stats=dict(grouped=grouped,verified=verified,applied=applied)
    assert len(records)==len(a)
    assert grouped==verified
    save(f/'gate.json',dict(rows=records,counts=stats,digest=digest(records),answers=digest(a)))
    print(split,name,stats)
if __name__=='__main__':audit(*sys.argv[1:])
