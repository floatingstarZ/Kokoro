"""The only K-to-Y promotion step. It never reads Y inputs or results."""
from ledger2 import *
from pathlib import Path
N=Path(__file__).resolve().parent
def core_result(scores,costs):
    group={k:v for k,v in costs.items() if v['suite'] in CORE}
    assert group and group.keys()=={k for k,x in scores.items() if x['suite'] in CORE}
    score=100*fmean(fmean(z['score'] for z in scores.values() if z['suite']==s) for s in CORE)
    return dict(score=score,cost=agg(group)['online'],n=len(group))
def dev():
    from evolve import read_trials
    from routekit import decide
    p=read(V/'proof/evolution.json');q=read(V/'proof/compiled.json')
    assert q['proof']==digest(p)
    tables=read_trials();assert digest(tables)==p['data']
    v={}
    for arm in ('W2','FlexF','Flex'):
        x=OUT/'experiments'/arm/'dev'
        s=read(x/'scores.json');c=read(x/'costs.json')
        assert s['digest']==digest(s['rows']) and c['digest']==digest(c['rows'])
        v[arm]=core_result(s['rows'],c['rows'])
    for arm in ('Ask','Index'):
        t=entry('Days189',arm);v[arm]=core_result(t['rows'],t['costs'])
    bits=read(V/'proof/signals.json')['rows']
    data={k:tables[decide(b,p['main']['program'])][k] for k,b in bits.items() if tables['W2'][k]['label']['suite'] in CORE}
    assert all(q['rows'][k]['key']==r['reader'] for k,r in data.items())
    v['Auto']=dict(score=p['results']['Selected']['scores']['core']*100,cost=fmean(r['bill'] for r in data.values()),n=len(data))
    assert all(t['n']==149 for t in v.values())
    return v
def select(train,val):
    order=['Ask','Auto','Flex'];details={}
    for a in order:
        d=train[a]['score']-train['W2']['score'];k=val[a]['score']-val['W2']['score']
        cheap=all(x[a]['cost']<=x['W2']['cost'] for x in (train,val))
        details[a]=dict(dev=d,k=k,minimum=min(d,k),cost=cheap,accept=cheap and min(d,k)>1e-9)
    eligible=[a for a in order if details[a]['accept']]
    focus=eligible or [a for a in order if details[a]['cost']] or order
    choice=min(focus,key=lambda a:(-round(details[a]['minimum'],9),-round(val[a]['score'],9),val[a]['cost'],a))
    return dict(primary=choice,passed=bool(eligible),comparison=details)
def decide_once():
    frozen=read(V/'studies/K100/lock.json');assert frozen['split']=='k'
    assert frozen['code']['next/CHOICE.md']==filehash(N/'CHOICE.md')
    design=read(V/'proof/choice.json')
    assert all(filehash(N/f)==h for f,h in design['source'].items())
    train=dev();assert design['dev']==train
    val={}
    for name in frozen['arms']:
        g=entry('K100',name);val[name]=core_result(g['rows'],g['costs'])
    assert train.keys()==val.keys() and all(z['n']==100 for z in val.values())
    out=dict(plan=digest(design),k=digest(read(V/'studies/K100/done.json')),dev=train,validation=val,**select(train,val))
    save(V/'proof/promotion.json',out)
    print('K',out['primary'],out['passed'],out['comparison'],digest(out),flush=True)
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:
        assert not (V/'proof/k-once.json').exists()
        design=dict(dev=dev(),source={f:filehash(N/f) for f in ('CHOICE.md','choose.py','differences.py','ledger2.py','compiled.py','evolve.py','AUTO.md','routekit.py')})
        save(V/'proof/choice.json',design)
        print('pre-K',digest(design),design['dev'])
    elif sys.argv[1:]==['select']:decide_once()
    else:raise SystemExit('use freeze or select')
