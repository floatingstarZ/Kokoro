"""Cross-check frozen arms against raw frames using an independent standard-library auditor."""
from ledger2 import *
from differences import raw_usage
from datetime import datetime
from audit_costs import audit as independent_audit
from pathlib import Path

DEV=('VerifyW','Read45','Links45','Read189','Days45','Days189','Unread45')
PANEL=('K100','Y528')
ALL=DEV+PANEL

def manifest(name):
    assert name in (*ALL,'ZFiles','ZArchive')
    path=V/'studies'/name
    lock=read(path/'lock.json');closed=read(path/'done.json')
    assert set(lock['arms'])==set(closed['receipts'])
    assert digest(lock)==closed['lock']==read(path/'frozen.json')['digest']
    if name in PANEL:
        assert read(V/'proof'/(lock['split']+'-once.json'))==dict(study=name,digest=digest(lock))
        for f,h in lock['code'].items():
            assert filehash(path/'source'/f)==filehash(SRC/f)==h
    return lock

def audit(name):
    lock=manifest(name); result={}
    folder=V/'proof/independent'/name
    for a in lock['arms']:
        b='W2' if 'W2' in lock['arms'] and a!='W2' else None
        body=independent_audit(name,a,b)
        assert body['ok'] and body['lock_sha256']==digest(lock)
        checks=body['arm']
        item=entry(name,a); fees=agg(item['costs'])
        for s,v in item['report']['scores'].items():
            assert abs(checks['scores_pct'][s]-100*v)<1e-6
        for section,tokens,p95 in [('inference','online','p95'),('with_judge','tokens','withjudge_p95')]:
            evidence=checks[section]
            assert abs(evidence['total_tokens']/fees['n']-fees[tokens])<1e-6
            assert abs(evidence['per_question']['serial_s']['p95']-fees[p95])<1e-5
            assert evidence['calls']==fees['search']+fees['reader']+(fees['judge'] if section=='with_judge' else 0)
        save(folder/(a+'.json'),body);result[a]=digest(body)
        print(name,a,'OK',digest(body)[:12],flush=True)
    save(folder/'checked.json',result)
    return result

def check_timeline(name):
    assert name in PANEL
    t=datetime.fromisoformat
    d=manifest(name);root=V/'studies'/name
    start=t(read(root/'frozen.json')['at']);end=t(read(root/'done.json')['at'])
    latest=max(t(read(root/'arms'/a/'end.json')['at']) for a in d['arms'])
    first=end;last=start;unique=set();count=Counter();models=defaultdict(set)
    for a in d['arms']:
        arm=entry(name,a)
        for k,r in arm['answers'].items():
            y=arm['rows'][k]
            calls=[('reader',r['key'])]+[('search',z) for z in r['calls']]+[('judge',z) for z in y['judge'].values()]
            for stage,key in calls:
                if (stage,key) in unique:continue
                unique.add((stage,key))
                z=read(V/'rpc'/stage/'calls'/(key+'.json'))
                assert not (V/'imports'/stage/(key+'.json')).exists()
                models[stage].add(z['spec']['model'])
                assert digest(z['spec'])==key
                for at in z['attempts']:
                    assert start<=t(at['start'])<=t(at['end'])<=end
                    assert 0<=at['slot']<8
                    if stage=='judge':first=min(first,t(at['start']))
                    else:last=max(last,t(at['end']))
                    count[stage]+=1
    assert start<=last<=latest<=first<=end
    return dict(frozen=start.isoformat(),inference_end=last.isoformat(),last_arm=latest.isoformat(),
                first_judge=first.isoformat(),done=end.isoformat(),seconds=(end-start).total_seconds(),
                physical=count,models={k:sorted(v) for k,v in models.items()})

def study(name):
    audit(name)
    if name in PANEL:
        p=check_timeline(name);save(V/'proof'/(name+'-time.json'),p);print(p)
    usage=raw_usage([name],True)
    save(V/'proof'/(name+'-rpc.json'),usage)
    print(name,usage['n'],'distinct',usage['total']['totalTokens'],'tokens on v2 calls')
def total():
    dates={}
    for name in ALL:
        d=manifest(name)
        assert set(read(V/'proof/independent'/name/'checked.json'))==set(d['arms'])
        if name in PANEL:
            dates[name]=check_timeline(name)
            assert dates[name]==read(V/'proof'/(name+'-time.json'))
    assert dates['K100']['done']<=dates['Y528']['frozen']
    usage=raw_usage(ALL,True)
    save(V/'proof/usage.json',usage)
    if (V/'proof/z-once.json').exists():
        if not (V/'proof/z-complete.json').exists():
            print('Y complete. Z is provisional. Only verified groups counted.')
            return
        usage=raw_usage((*ALL,'ZFiles','ZArchive'),True)
        save(V/'proof/usage-with-z.json',usage)
    used=0
    for stage,d in usage['stages'].items():
        paths={p.stem for p in (V/'rpc'/stage/'calls').glob('*.json')}
        assert paths=={p.name for p in (V/'rpc'/stage/'raw').iterdir() if p.is_dir()}
        assert len(paths)==d.get('old',0)+d['charged']
        used+=len(paths)
    assert usage['n']==used
    print(used,usage['stages'],usage['total'])
if __name__=='__main__':
    assert __debug__
    for name in sys.argv[1:]:
        if name=='all':total()
        elif name=='dev':
            for n in DEV:study(n)
        else:study(name)
