"""Pre-specified paired results. A sample is a public question. Resample whole histories per suite."""
from ledger2 import *
import numpy as np
def delta_stats(left,right,part,iterations=10000):
    suites=CORE if part=='core' else [part]
    assert set(left)==set(right)
    rng=np.random.default_rng(20261231)
    controls=[];samples=[];delta=[];deletes=[];tops=[];weights=[];summary={};wins=ties=losses=0
    for s in suites:
        groups=defaultdict(list)
        for k,a in sorted(left.items()):
            if a['suite']!=s:continue
            b=right[k]
            assert (a['bank'],a['suite'],a['id'])==(b['bank'],b['suite'],b['id'])
            d=float(a['score'])-float(b['score'])
            groups[a['bank']].append(d)
            wins+=int(d>0);losses+=int(d<0);ties+=int(d==0)
        values=np.asarray([sum(v) for v in groups.values()])
        counts=np.asarray([len(v) for v in groups.values()])
        n=len(groups);assert n>0
        selected=rng.integers(0,n,size=(iterations,n))
        draws=values[selected].sum(1)/counts[selected].sum(1)
        actual=values.sum()/counts.sum()
        effects=[(values.sum()-a)/(counts.sum()-b)-actual for a,b in zip(values,counts) if b<counts.sum()]
        delta.append(float(actual))
        summary[s]=dict(n=int(counts.sum()),histories=n,changed=int((values!=0).sum()),delta=float(100*actual))
        deletes.extend(effects);samples.append(draws)
        weights.extend([float(x/counts.sum()/len(suites)) for x in values if abs(x)>1e-10])
    effect=fmean(delta)
    lo,hi=np.quantile(np.mean(samples,axis=0)*100,[.025,.975],method='linear')
    fixed=[100*(effect+v/len(suites)) for v in deletes]
    return dict(pp=100*effect,interval=[float(lo),float(hi)],unit='suite/history',draws=iterations,
                win=wins,tie=ties,loss=losses,hist=sum(z['histories'] for z in summary.values()),by=summary,
                drop_history_range=[float(min(fixed)),float(max(fixed))] if fixed else None,
                leave_suite={s:100*fmean(x for j,x in enumerate(delta) if i!=j) for i,s in enumerate(suites)} if len(suites)>1 else {})
def raw_usage(studies,check=False):
    all_ids=set();counts=defaultdict(Counter);bill=Counter();detail={}
    for study in studies:
        root=V/'studies'/study
        for arm in read(root/'lock.json')['arms']:
            e=entry(study,arm)
            for k,z in e['answers'].items():
                refs=[('reader',z['key'])]+[('search',key) for key in z['calls']]+[('judge',key) for key in e['rows'][k]['judge'].values()]
                for stage,key in refs:
                    counts[stage]['logical']+=1
                    if (stage,key) in all_ids:continue
                    all_ids.add((stage,key));f=V/'rpc'/stage/'calls'/(key+'.json')
                    o=read(f)
                    assert digest(o['spec'])==key and digest(o['attempts'])==o['digest']
                    assert o['attempts'][-1]['status']=='ok'
                    if check:
                        from fscall import verify
                        verify(f.parent.parent,key,o['spec'])
                    detail[stage+'/'+key]=filehash(f)
                    imported=V/'imports'/stage/(key+'.json')
                    if imported.exists():
                        assert read(imported)['source']==filehash(f)==filehash(OUT/'rpc'/stage/'calls'/f.name)
                        counts[stage]['old']+=1
                        continue
                    for a in o['attempts']:
                        counts[stage]['attempts']+=1
                        if a['status']!='ok':counts[stage]['failed']+=1
                        u=a.get('usage',{})
                        if not u:counts[stage]['unknown']+=1
                        for col in ('inputTokens','outputTokens','totalTokens','cachedInputTokens','reasoningOutputTokens'):
                            bill[col]+=u.get(col,0);counts[stage][col]+=u.get(col,0)
                    counts[stage]['charged']+=1
    return dict(stages=counts,total=bill,n=len(all_ids),manifest=digest(detail))
def comparison(study,arm,base):
    a=entry(study,arm);b=entry(study,base)
    diff=delta_stats(a['rows'],b['rows'],'core')
    detail={s:delta_stats(a['rows'],b['rows'],s) for s in CORE}
    for s,v in [('core',diff),*detail.items()]:
        assert abs(v['pp']-100*(a['report']['scores'][s]-b['report']['scores'][s]))<1e-6
    return dict(core=diff,details=detail)
def stats(study,base):
    x=V/'studies'/study
    result={}
    for arm in read(x/'lock.json')['arms']:
        a=entry(study,arm)
        item=dict(report=a['report'],costs=agg(a['costs']),
                  parts={s:agg({k:x for k,x in a['costs'].items() if x['suite']==s}) for s in a['report']['denominators']})
        if arm!=base:item['diff']=comparison(study,arm,base)
        result[arm]=item
    return result
if __name__=='__main__':
    for name in sys.argv[1:]:
        summary=stats(name,'W2')
        print(name,[(a,round(v['diff']['core']['pp'],3),[round(z,2) for z in v['diff']['core']['interval']]) for a,v in summary.items() if 'diff' in v])
