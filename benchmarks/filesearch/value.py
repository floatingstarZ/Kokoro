"""Account per-question search, downstream use and failure modes. All input must already be audited."""
from collections import Counter,defaultdict
import math
from statistics import fmean
from results import profile,detail,parts,SEVEN
from compare import sealed
from grade import outputs,read_answers
from fsdata import *
from policy_dev import q95

def row(data,keys):
    z=Counter()
    subset=[data[k] for k in keys]
    if not subset:return None
    for v in subset:z.update({stage+'_calls':v[stage].get('calls',0) for stage in ('search','reader','judge')})
    for name,stages in [('inference',('search','reader')),('all',('search','reader','judge'))]:
        for metric in ('wall','totalTokens','calls'):
            values=[sum(v[step].get(metric,0) for step in stages) for v in subset]
            z.update({name+'_'+metric+'_mean':round(fmean(values),4),name+'_'+metric+'_p95':round(q95(values),4)})
    return dict(z)

def compare(split,left,right):
    for method in [left,right]:detail(method,split)
    costs={m:{k:v for p in parts(split) for k,v in sealed(outputs(m,p)/'costs.json').items()} for m in (left,right)}
    ans={m:{k:v for p in parts(split) for k,v in read_answers(outputs(m,p))[0].items()} for m in (left,right)}
    x=profile(left,split);y=profile(right,split)
    assert set(x)==set(y)==set(costs[left])==set(costs[right])
    groups=defaultdict(list)
    for k in x:
        label='search' if ans[left][k]['calls'] else 'no_search'
        labels=['all',label,x[k]['suite'],x[k]['suite']+'_'+label]
        if x[k]['suite'] in CORE:labels+=['core','core_'+label]
        if ans[left][k]['key']==ans[right][k]['key']:
            assert x[k]['reader']==y[k]['reader']
            labels+=['same_output_request']
        for name in labels:groups[name].append(k)
    result={}
    for g,keys in groups.items():
        c=Counter()
        by=defaultdict(list)
        for k in keys:
            if x[k]['score'] is None:
                c['pre']+=1;continue
            diff=x[k]['score']-y[k]['score']
            by[x[k]['bank']].append(diff)
            c['win' if diff>1e-9 else 'loss' if diff< -1e-9 else 'tie']+=1
        subs={m:row(data,keys) for m,data in costs.items()}
        result[g]=dict(n=len(keys),comparisons=dict(c),costs=subs,clusters=len(by),
                       improved=sum(sum(z)>1e-9 for z in by.values()),worse=sum(sum(z)< -1e-9 for z in by.values()))
    rec=dict(left=left,right=right,split=split,groups=result,ledgers={left:digest(x),right:digest(y)})
    save(OUT/'analysis'/('value-'+left+'-'+right+'-'+split+'.json'),rec)
    return rec
if __name__=='__main__':
    ret=compare(*sys.argv[1:])
    for key in ('all','core_search','core_no_search','same_output_request'):
        if key not in ret['groups']:continue
        r=ret['groups'][key];print(key,r['n'],r['comparisons'],r['improved'],r['worse'])
