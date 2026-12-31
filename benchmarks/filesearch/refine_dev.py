"""Development-only failure list for a prespecified file program. Reuse real request addresses."""
from fsdata import *
from policy_dev import get
from grade import outputs
from pick import book
from role_signal import signature
import importlib

def unresolved(strategy='flex',alternative='Spec',limit=155):
    mod=importlib.import_module(strategy)
    signals=book()
    info={};counts=Counter()
    for x in cases('dev'):
        k=ident(x)
        sig=signals[k]
        if hasattr(mod,'observe'):sig['roles']=list(signature(x))
        n=mod.choose(sig)
        a,s,c=get(n)
        b,y,_=get(alternative)
        q=s[k]['score'];r=y[k]['score']
        if q is None or q==1:continue
        data=dict(path=n,trigger=sig['interleaved'],shape=sig['shape'],suite=x['suite'],score=q,alternative=r,question=x['q']['retrieval'],
                  output=a[k]['answer'],alt_output=b[k]['answer'],key=a[k]['key'],alternative_key=b[k]['key'])
        info[k]=data
        counts[x['suite']]+=1
        print(k,n,str(round(q,3)),str(round(r,3)),data['question'].replace('\n',' ')[:limit])
    save(OUT/'analysis'/('refine-'+strategy+'-'+alternative+'-dev.json'),dict(rows=info,digest=digest(info),code=filehash(SRC/'refine_dev.py')))
    print(counts)
if __name__=='__main__':unresolved(*sys.argv[1:])
