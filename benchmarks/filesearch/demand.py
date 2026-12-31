"""Scale observed, exact-key dev demand by sample counts. Never reads a withheld question or result."""
from fsdata import *
from grade import outputs,read_answers
from compare import sealed
from math import ceil
from statistics import fmean
from results import SEVEN,emit_csv
from functools import cache

# Expansion counts per split fixed by sampling, independent of labels.
DEV=dict(zip(SEVEN,(28,30,29,32,30,26,14),strict=True))
SIZES={'test':{s:TOTAL[s]-DEV[s] for s in SEVEN},
       'confirm':dict(zip(SEVEN,(40,40,40,40,40,72,28),strict=True))}
assert sum(DEV.values())==189 and sum(SIZES['test'].values())==711 and sum(SIZES['confirm'].values())==300

@cache
def metric(k):
    stage,uid=k
    rec=read(OUT/'rpc'/stage/'calls'/(uid+'.json'))
    assert digest(rec['spec'])==uid and digest(rec['attempts'])==rec['digest']
    a=rec['attempts']
    return rec['spec']['benchmark'],Counter(calls=len(a),tokens=sum(r.get('usage',{}).get('totalTokens',0) for r in a),
                                          seconds=sum(r['wall'] for r in a))
@cache
def uses(method):
    folder=outputs(method,'dev')
    rows,man=read_answers(folder);s=sealed(folder/'scores.json')
    assert set(rows)==set(s) and Counter(x['suite'] for x in rows.values())==DEV
    calls=set()
    for k,rec in rows.items():
        calls.add(('reader',rec['key']))
        for key in rec['calls']:calls.add(('search',key))
        for key in s[k]['judge'].values():calls.add(('judge',key))
    return calls

def forecast(stages,show=True):
    prior=set();total=Counter();table=[]
    for sp,n in stages:
        new={x for x in uses(n) if (sp,*x) not in prior}
        added=Counter()
        for key in sorted(new):
            s,v=metric(key)
            factor=SIZES[sp][s]/DEV[s]
            for stat,amount in v.items():added[stat]+=factor*amount
            added[key[0]]+=factor
            prior.add((sp,*key))
        total.update(added)
        row=dict(split=sp,arm=n,requests=round(added['calls']),search=round(added['search']),reader=round(added['reader']),judge=round(added['judge']),
                million_tokens=round(added['tokens']/1e6,2),ideal_hours=round(added['seconds']/8/3600,3),
                through_million=round(total['tokens']/1e6,2),through_ideal_hours=round(total['seconds']/8/3600,3))
        table.append(row)
        if show:print(sp,n,row['requests'],row['million_tokens'],row['ideal_hours'],'→',row['through_million'],row['through_ideal_hours'])
    return table
if __name__=='__main__':
    P=[(sp,n) for block in sys.argv[1:] for sp,ns in [block.split(':',1)] for n in ns.split(',')]
    rows=forecast(P)
    (W/'demand.csv').write_text(emit_csv(list(rows[0]),rows))
