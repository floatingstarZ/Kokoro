"""Conditional comparison on matched supplied evidence. Always report denominator and missing coverage."""
from ledger2 import *
from differences import delta_stats,raw_usage
from verify2 import audit
from zflow import arms,verify_pair,group_rows,zpanel,zproject
def compare():
    closed=read(V/'proof/z-complete.json')
    assert all(digest(read(V/'studies'/name/'done.json'))==closed[name] for name in arms())
    assert set(closed)==set(arms())
    records={}
    for n,m in arms().items():
        lock=read(V/'studies'/n/'lock.json')
        assert lock['arms']==m and lock['split']=='z' and lock['weekly']==20
        for f,h in lock['code'].items():
            assert filehash(SRC/f)==filehash(V/'studies'/n/'source'/f)==h
        records[n]=(lock,m,group_rows(n))
    inputs=verify_pair(records)
    sealed=read(zproject.BOX/'seal.json')
    x=entry('ZFiles','W2std')
    y=entry('ZArchive','HReplay')
    assert inputs['n']==len(x['rows'])==200
    assert inputs['pairs']==len(y['rows'])==len(sealed['records'])
    assert not any(r['suite']=='replay' for r in y['rows'].values())
    assert not set(y['rows'])&set(sealed['excluded'])
    assert set(y['rows'])<=set(x['rows'])
    assert read(V/'proof/z-once.json')=={n:read(V/'studies'/n/'done.json')['lock'] for n in arms()}
    proof={n:audit(n) for n in arms()}
    last=max(read(V/'studies'/n/'arms'/a/'end.json')['at'] for n,v in arms().items() for a in v)
    seals=[]
    for arm in [x,y]:
        for r in arm['rows'].values():
            for j in r['judge'].values():
                rec=read(V/'rpc/judge/calls'/(j+'.json'))
                for a in rec['attempts']:seals.append(a['start'])
    assert last<=min(seals)
    trials={}
    for s in CORE:
        base={k:z for k,z in x['rows'].items() if z['suite']==s}
        local=agg({k:x['costs'][k] for k in base})
        assert len(base)==40
        pair={k:z for k,z in y['rows'].items() if z['suite']==s}
        subset={k:base[k] for k in pair}
        trials[s]=dict(n=len(pair),total=len(base),file_all=100*fmean(z['score'] for z in base.values()),full_cost=local)
        if not pair:continue
        estimate=delta_stats(subset,pair,s)
        left=100*fmean(z['score'] for z in subset.values())
        right=100*fmean(z['score'] for z in pair.values())
        assert abs(left-right-estimate['pp'])<1e-8
        trials[s].update(file=left,archive=right,pair=estimate,
                         empty=sum(not y['answers'][k]['memory'] for k in pair),
                         reader={n:agg({k:g['costs'][k] for k in pair}) for n,g in [('file',x),('archive',y)]})
    assert not trials['replay']['n']
    assert sum(v['n'] for v in trials.values())+len(sealed['excluded'])==160
    cost=raw_usage(tuple(arms()),True)
    for stage,v in cost['stages'].items():assert v.get('old',0)==0
    assert cost['stages'].get('search',{}).get('logical',0)==0
    out=dict(closed=closed,selection=filehash(zpanel.DEST/'checked.json'),boundary=read(zpanel.DEST/'checked.json')['overlap'],
             archive=sealed['summary'],projected=digest(sealed),first_judge=min(seals),last_answer=last,
             local_core=100*x['report']['scores']['core'],literal=100*fmean(z['literal'] for z in x['rows'].values() if z['suite']=='replay'),
             prompts=inputs,independent=proof,suites=trials,cost=cost,
             interpretation='Same standard Reader on different sources. No matching guarantee for upstream history, no combined win claim.')
    save(V/'proof/rollup/Z200.json',out)
    print('Z200',digest(out),'verified',inputs['pairs'],'pairs',inputs['empty'],'empty')
    for s,v in trials.items():
        print(s,v['n'],round(v['file_all'],3),round(v.get('archive',0),3) if v['n'] else 'excluded',v.get('pair',{}).get('interval'))
    return out
if __name__=='__main__':
    assert __debug__
    compare()
