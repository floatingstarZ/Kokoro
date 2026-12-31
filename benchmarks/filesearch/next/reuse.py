"""Counterbalanced replication of the per-query temporal-statistics cache. Offline only."""
from ledger2 import *
from latency import validate,metrics
from protocol import N,control,bindings,rows_for
from contextlib import nullcontext
import day_reuse,fastgate
from time import perf_counter_ns
SEED='kokoro/one-query-stats/20261231'
def plan():
    hashes={x:filehash(N/x) for x in ('REUSE.md','reuse.py','day_reuse.py','fastgate.py','test_day_reuse.py','latency.py')}
    peer=Z/'search/bottleneck'
    assert hashes['day_reuse.py']==filehash(peer/'day_reuse.py')
    hashes['sample']=filehash(peer/'sample.json')
    plan=V/'proof/reuse-lock.json'
    if not plan.exists():
        assert not (V/'studies/Y528/done.json').exists()
        save(plan,dict(hashes=hashes,at=stamp(),seed=SEED))
    d=read(plan)
    assert d['hashes']==hashes
    return digest(d)
def timing(rows):
    x=[item['base'] for item in rows];y=[item['cache'] for item in rows]
    before=[fmean(v) for v in x];after=[fmean(v) for v in y]
    delta=[fmean(i[j]-k[j] for i,k in zip(x,y)) for j in (0,1)]
    return dict(n=len(x),base=metrics(before),cache=metrics(after),round_saving_ms=delta,replicates=min(delta)>0,
                mean_fraction=1-fmean(after)/fmean(before),faster=sum(i>j for i,j in zip(before,after)))
def study(key):
    lock=plan()
    if key=='dev':
        x=OUT/'experiments/Flex/dev';source=read(x/'answers.json');answers=source['rows']
        assert source['digest']==digest(answers)
        skip={r['item'] for r in read(Z/'search/bottleneck/sample.json')['subjects']}
        original=rows_for('dev');scope=nullcontext()
        assert sum(digest(ident(r)) in skip for r in original)==20
    else:
        assert key=='Y528'
        a=entry(key,'Flex');x=a['folder'];answers=a['answers']
        original=rows_for('y');scope=bindings('y',original);skip=set()
    cases=[r for r in original if answers[ident(r)]['calls'] and digest(ident(r)) not in skip]
    if key=='dev':assert len(cases)==24
    ordered=sorted(cases,key=lambda r:digest([SEED,ident(r)]))
    times={};proofs={};first=stamp()
    with control('cached-days',False),scope:
        for rd in range(2):
            for ix,r in enumerate(ordered):
                k=ident(r);times.setdefault(k,dict(base=[],cache=[]))
                target=answers[k];assert len(target['calls'])==1
                original_ctx=read(x/'evidence'/(k+'.json'))
                assert original_ctx['trace']['gate']['path']=='Q8'
                paths=['base','cache'] if (ix+rd)%2==0 else ['cache','base']
                actual={};events=[]
                def audit(raw,hit,pool):events.append((raw,hit,pool))
                for p in paths:
                    fn=fastgate.prepare if p=='base' else day_reuse.candidate(audit)
                    tick=perf_counter_ns()
                    value=fn(r,'active',False)
                    time_ms=(perf_counter_ns()-tick)/1e6
                    times[k][p].append(time_ms)
                    key_proof=validate(r,value,target,read(x/'evidence'/(k+'.json')),True)
                    actual[p]=key_proof
                assert actual['base']==actual['cache']
                assert len(events)==3 and [e[1] for e in events]==[False,True,True]
                assert events[0][0]==events[-1][0]
                assert events[0][0][1]==original_ctx['trace']['expand']['seed']
                assert events[1][0][1]==original_ctx['trace']['temporal']
                kind='bounded' if events[0][0][1]['eligible'] else 'full'
                trace=digest([actual,events])
                if rd==1:assert proofs[k]==trace
                proofs[k]=trace;times[k]['group']=kind
            print(stamp(),key,'pass',rd+1,len(ordered),flush=True)
    summary={'all':timing(list(times.values()))}
    for name in ('full','bounded'):
        group=[z for z in times.values() if z['group']==name]
        if group:summary[name]=timing(group)
    f=V/'proof'/('reuse-'+key+'.json')
    if f.exists():assert read(f)['verified']==digest(proofs) and read(f)['plan']==lock
    else:save(f,dict(plan=lock,verified=digest(proofs),start=first,end=stamp(),summary=summary,times=times))
    print(key,{k:(x['n'],[round(v,3) for v in x['round_saving_ms']],round(x['mean_fraction'],3)) for k,x in read(f)['summary'].items()})
if __name__=='__main__':
    if sys.argv[1:]==['plan']:print(plan())
    else:study(sys.argv[1])
