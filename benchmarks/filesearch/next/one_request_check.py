"""Reproduce the two official Reader inputs from one call. Local wall time is never added to model costs."""
from statistics import fmean
from time import perf_counter_ns
import sys

import catalogue
from latency import metrics,validate
from ledger2 import SRC,V,read,save,entry,ident,stamp,digest,filehash
from one_request import windows
from protocol import rows_for,bindings,control

PANELS={'Days45':'probe','Days189':'dev','Y528':'y'}
SEED='ask-reuse/v2'
ROOT=V/'proof/one-request'


def summary(rows):
    first,fast=[[[r[k][turn] for r in rows] for turn in (0,1)] for k in ('original','shared')]
    before=[fmean(z) for z in zip(*first)]
    after=[fmean(z) for z in zip(*fast)]
    rounds=[fmean(x)-fmean(y) for x,y in zip(first,fast)]
    return dict(original=metrics(before),shared=metrics(after),each_saved_ms=rounds,
                fraction=1-fmean(after)/fmean(before),faster=sum(a>b for a,b in zip(before,after)),both=min(rounds)>0)


def lock():
    items=('REUSE_ASK.md','day_reuse.py','one_request.py','one_request_check.py','test_one_request.py',
           'catalogue.py','latency.py','../neighborhoods.py','../directio.py','../evidence.py','../g2.py')
    inputs={k:filehash(SRC/'next'/k) for k in items}
    path=ROOT/'plan.json'
    sig=dict(seed=SEED,panels=PANELS,hashes=inputs)
    if not path.exists():
        save(path,dict(at=stamp(),plan=sig))
    assert read(path)['plan']==sig
    return digest(read(path))


def proof(name):
    split=PANELS[name]
    fixed=entry(name,'Index')
    active=entry(name,'Ask')
    records=rows_for(split)
    assert set(map(ident,records))==set(fixed['answers'])==set(active['answers'])
    order=sorted(records,key=lambda r:digest([SEED,ident(r)]))
    timing={};receipts={}
    before=stamp()
    with control('one-request',False),bindings(split,records):
        for turn in range(1 if name=='Days45' else 2):
            for i,row in enumerate(order):
                k=ident(row)
                times=timing.setdefault(k,dict(original=[],shared=[],used=bool(active['answers'][k]['calls'])))
                def check(pair,arm):
                    original=read(arm['folder']/'evidence'/(k+'.json'))
                    return validate(row,pair,arm['answers'][k],original,False)
                def original():
                    start=perf_counter_ns()
                    a=catalogue.prepare(row,'seek',False)
                    times['original'].append((perf_counter_ns()-start)/1e6)
                    b=catalogue.prepare(row,'program',False)
                    return [check(b,fixed),check(a,active)]
                def shared():
                    start=perf_counter_ns()
                    b,a=windows(row)
                    times['shared'].append((perf_counter_ns()-start)/1e6)
                    return [check(b,fixed),check(a,active)]
                f,g=(original,shared) if (turn+i)%2 else (shared,original)
                p=f()
                assert p==g()
                if turn:
                    assert p==receipts[k]
                receipts[k]=p
            print(stamp(),name,'round',turn+1,len(receipts),'pairs',flush=True)
    assert name!='Days45' or len(receipts)==45
    signature=dict(lock=lock(),responses=digest(read(V/'studies'/name/'done.json')),
                   pairs=digest(receipts),order=digest([ident(r) for r in order]))
    target=ROOT/(name+'.json')
    if name=='Days45':
        save(target,dict(signature=signature,count=len(receipts)))
        return
    groups={'all':list(timing.values()),'on':[v for v in timing.values() if v['used']],
            'off':[v for v in timing.values() if not v['used']]}
    report={k:summary(vals) for k,vals in groups.items()}
    if target.exists():
        assert read(target)['signature']==signature
    else:
        save(target,dict(signature=signature,start=before,end=stamp(),summary=report,times=timing))
    print('verified',name,digest(signature),flush=True)
    for k,v in read(target)['summary'].items():
        print(k,v['original']['n'],[round(v[p][metric],3) for metric in ('mean_ms','p95_ms')
              for p in ('original','shared')],[round(x,2) for x in v['each_saved_ms']],v['faster'],round(v['fraction'],4))


if __name__=='__main__':
    assert __debug__
    for item in sys.argv[1:]:
        assert item in ('freeze',*PANELS)
        if item=='freeze':
            print(lock())
        else:
            lock()
            proof(item)
