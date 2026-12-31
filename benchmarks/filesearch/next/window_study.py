"""Small blind development policy run. Only a search action can be submitted. No evaluator here."""
import argparse
from contextlib import closing
from pathlib import Path
from statistics import fmean
from time import perf_counter_ns
from types import FunctionType
import shutil

import catalogue
import wide2
import window_policy as policy
from ledger2 import V,OUT,SRC,CORE,read,digest,filehash,ident,save,stamp,quantile
from protocol import N,batch,control,dependency,rows_for,fscall,weekly,allowance
from retrieve import connect,table

STORE = V/'decisions'
BASE = V/'studies/Days189'
NAMES = ('Window45','Window104')


def items(name):
    assert name in NAMES
    first = rows_for('probe')
    keys = set(map(ident,first))
    assert len(keys)==45
    if name==NAMES[0]:
        return first
    body = read(STORE/'reports/Window45.json')
    assert body['promotion']['agent'] or body['promotion']['program']
    tail = [r for r in rows_for('dev') if r['suite'] in CORE and ident(r) not in keys]
    assert len(tail)==104
    return tail


def inputs(r):
    # Regenerate both deterministic alternatives directly. No read of a model response.
    index = catalogue.prepare(r,'program',False)[0]
    wide = wide2.prepare(r,'fixed',False)[0]
    assert not index['trace']['calls'] and not wide['trace']['calls']
    db,meta = connect(r)
    with closing(db):
        rows = table(db)
        assert len(rows)==meta['rows']
    preview,msg = policy.plan(r['q']['retrieval'],rows,index['trace']['ids'],wide['trace']['ids'],
                              index['trace']['ranking'])
    return index,wide,preview,msg


def verify_windows(r,a,b):
    hashes = []
    for arm,p in (('Index',a),('W2',b)):
        e = read(BASE/'arms'/arm/'evidence'/(ident(r)+'.json'))
        assert e['prefix']==r['prefix'] and e['body']==p['body']
        assert digest(e['trace'])==digest(p['trace'])
        hashes.append(digest(e))
    return hashes


def manifested(r,timing):
    start=perf_counter_ns()
    a,b,preview,msg = inputs(r)
    timing.append((perf_counter_ns()-start)/1e6)
    spec = fscall.make_spec('search',msg,policy.DECISION,r,'file-window')
    return dict(key=digest(spec),source=verify_windows(r,a,b),preview=preview),msg


def cohort(name):
    scope=STORE/'studies'/name
    return scope


def observed(name):
    if name==NAMES[0]:
        return True
    return read(STORE/'reports/Window45.json')['promotion']['agent']


def prepare(name,create=False):
    rows = items(name)
    folder = cohort(name)
    d = read(BASE/'lock.json')
    files = dict(d['code'])
    for name_ in ['xn','WINDOW.md','window_policy.py','window_study.py','window_check.py','test_window.py',
                  'ledger2.py','admit_audit.py','attribution.py']:
        files['next/'+name_] = filehash(N/name_)
    assert d['runtime']==dependency.dependencies() and weekly.STOP_PERCENT==20
    for f,h in files.items():
        assert filehash(SRC/f)==h
        q=folder/'source'/f
        if create and not q.exists():
            q.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(SRC/f,q)
        assert filehash(q)==h
    times = []
    messages,bindings = {},{}
    with control(name,False):
        for r in rows:
            k=ident(r)
            assert k not in bindings
            bindings[k],messages[k]=manifested(r,times)
    record=dict(name=name,model=observed(name),inputs=digest(rows),source=digest(d),code=files,
                runtime=d['runtime'],schema=policy.DECISION,weekly=weekly.STOP_PERCENT,items=bindings)
    f=folder/'frozen.json'
    if create and not f.exists():
        save(folder/'lock.json',record)
        save(f,dict(at=stamp(),digest=digest(record),n=len(rows),mean_ms=fmean(times),p95_ms=quantile(times)))
    assert read(folder/'lock.json')==record and read(f)['digest']==digest(record)
    print('frozen',name,len(rows),'available',sum(x['preview']['eligible'] for x in bindings.values()),
          'model',record['model'],digest(record),flush=True)
    return rows,record,messages


def run(name,live=False):
    rows,lock,messages=prepare(name)
    finish=cohort(name)/'done.json'
    if live and (not lock['model'] or finish.exists()):
        raise ValueError('no new model action permitted')
    if live:
        fscall.check_env()
        assert (V/'proof/z-complete.json').exists()
    with control(name,live):
        # Only move the new RPC ledger. Keep the original guarded lease, common lane directory and batch owner.
        fn=fscall.call
        call=FunctionType(fn.__code__,{**fn.__globals__,'OUT':STORE},fn.__name__,fn.__defaults__,fn.__closure__)
        assert call.__globals__['lease'] is fscall.lease
        def decide(r):
            k=ident(r)
            item=lock['items'][k]
            if not item['preview']['eligible'] or not lock['model']:
                return dict(program=item['preview']['program'],agent='stay' if lock['model'] else None)
            key,z,_=call('search',messages[k],policy.DECISION,r,'file-window',live)
            assert key==item['key']
            return dict(key=key,program=item['preview']['program'],agent=z['mode'],reason=z['reason'])
        result=batch.batch('choice',rows,decide,8)
    for f,h in lock['code'].items():
        assert filehash(SRC/f)==h
    save(cohort(name)/'decisions.json',result)
    if not finish.exists():
        save(finish,dict(at=stamp(),lock=digest(lock),actions=digest(result)))
    receipt=read(finish)
    assert receipt['actions']==digest(result) and receipt['lock']==digest(lock)
    print('closed choices',name,digest(receipt))


if __name__=='__main__':
    assert __debug__ and fscall.OUT==OUT
    p=argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument('action',choices=['freeze','run'])
    p.add_argument('name',choices=NAMES)
    p.add_argument('--live',action='store_true')
    args=p.parse_args()
    with batch.owner():
        if args.action=='freeze':
            assert not args.live
            prepare(args.name,True)
        else:
            try:
                run(args.name,args.live)
            except Exception:
                if allowance.STOP.exists():
                    raise SystemExit(10)
                raise
