"""Paired robustness. Treat each history as the indivisible block. Do not pool extensions into a score."""
from collections import Counter,defaultdict
from statistics import fmean
import numpy as np
import math,sys
from fsdata import *
from compare import paired
from results import profile,parts,compare_names
from grade import outputs,read_answers

def cluster_info(x,y):
    data=defaultdict(lambda:defaultdict(list))
    for k in sorted(set(x)&set(y)):
        u=x[k];v=y[k]
        assert u['suite']==v['suite'] and u['bank']==v['bank']
        if u['suite'] in CORE:data[u['suite']][u['bank']].append(float(u['score'])-float(v['score']))
    return data

def sensitivity(x,y):
    data=cluster_info(x,y)
    deltas={};effects=[];observed={};result={}
    for s in CORE:
        by=data[s];n=sum(len(v) for v in by.values());sums=[sum(v) for v in by.values()]
        ds=sum(sums);observed[s]=ds/n
        effects.extend(a/(n*len(CORE)) for a in sums if abs(a)>1e-12)
        dropped=[(ds-sum(v))/(n-len(v)) for v in by.values() if n>len(v)]
        result[s]=dict(n=n,banks=len(by),better=sum(d>1e-12 for d in sums),worse=sum(d< -1e-12 for d in sums),
                       point=observed[s],loo=[min(dropped),max(dropped)] if dropped else None)
    point=fmean(observed.values())
    assert abs(sum(effects)-point)<1e-9
    without=[point+(z-observed[s])/len(CORE) for s,r in result.items() for z in r['loo'] or []]
    if len(effects)<=19:
        flips=np.array([0.])
        for d in effects:flips=np.concatenate((flips+d,flips-d))
        fraction=float(np.mean(np.abs(flips)>=abs(point)-1e-12))
        trials=len(flips);kind='enumerated'
    else:
        rng=np.random.default_rng(20261230);trials=100000;large=0
        for _ in range(trials//1000):
            draws=(2*rng.integers(0,2,size=(1000,len(effects)))-1)@np.asarray(effects)
            large+=int(np.sum(np.abs(draws)>=abs(point)-1e-12))
        fraction=(large+1)/(trials+1);kind='sampled'
    return dict(core=point,by_suite=result,omit_one_history=[min(without),max(without)] if without else None,
        omit_one_suite={s:fmean(v for k,v in observed.items() if k!=s) for s in CORE},
        flipped=dict(method=kind,n_histories=len(effects),trials=trials,absolute_tail=fraction))

def assess(split,left,right):
    x,y=[profile(n,split) for n in (left,right)]
    s=sensitivity(x,y)
    c=compare_names(left,right,split)['core']
    assert abs(c['delta']-s['core'])<1e-9 and all(abs(c['drop_one'][k]-s['omit_one_suite'][k])<1e-10 for k in CORE)
    rec=dict(split=split,left=left,right=right,ledger=[digest(x),digest(y)],summary=s)
    save(OUT/'analysis'/('sensitivity-clusters-'+split+'-'+left+'-'+right+'.json'),rec)
    print(split,left,right,'net %.3f'%(100*s['core']),'drop one bank',[round(v*100,3) for v in s['omit_one_history']],
          'flipped',round(s['flipped']['absolute_tail'],5),'nonzero clusters',s['flipped']['n_histories'])
    return s
if __name__=='__main__':assess(*sys.argv[1:])
