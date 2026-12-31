"""Development-only diagnostics for deciding whether to pay for extra lookups."""
from collections import Counter,defaultdict
from statistics import fmean
import math
from policy_dev import get,collect,paired,flags,programs
from fsdata import *
from results import SEVEN,emit_csv

def inspect(active='A8',base='F8'):
    _,y,_=get(active);_,x,_=get(base)
    records=read(OUT/'analysis'/'features-dev.json')['rows']
    features=flags()
    assert set(x)==set(y)==set(records)==set(features)
    groups=defaultdict(list)
    for k in x:
        v=records[k]['features'];s=x[k]['suite']
        groups['all'].append(k);groups[s].append(k)
        for tag,triggers in [
            ('core',s in CORE),
            ('small',v['archive']+26*v['records']<=47000),
            ('fits',v['fits']),
            ('scattered',v['interleaved']),
            ('low_coverage',v['coverage']<.8),
            ('weak_single_hit',v['single']<.45),
            ('shortlist_spans_5+',v['fanout']>=5),
            ('dates',v['asks_date']),
            ('asks_many',v['broad']),
            ('advice',v['advice']),
            ('no_selection_table',v['shape'] in ('dialogues','relations','prose','examples')),
            *[('rule_'+m,vv) for m,vv in features[k].items()]
        ]:
            groups[tag+('_yes' if triggers else '_no')].append(k)
    rows={};ledger={}
    for gname,keys in groups.items():
        l=collect({k:active for k in keys});r=collect({k:base for k in keys})
        diffs={k:float(y[k]['score'])-float(x[k]['score']) for k in keys if y[k]['score'] is not None}
        by_bank=defaultdict(list)
        for k,d in diffs.items():by_bank[x[k]['bank']].append(d)
        positives=sum(sum(v)>1e-9 for v in by_bank.values());negatives=sum(sum(v)<-1e-9 for v in by_bank.values())
        item=dict(name=gname,cases=len(keys),scored=len(diffs),positive_histories=positives,negative_histories=negatives,histories=len(by_bank),
           gain=sum(v>1e-9 for v in diffs.values()),tie=sum(abs(v)<=1e-9 for v in diffs.values()),loss=sum(v< -1e-9 for v in diffs.values()),
           delta_points_sum=round(sum(diffs.values()),5),
           calls_active=l['inference_calls_mean'],calls_base=r['inference_calls_mean'],
           tokens_active=l['inference_totalTokens_mean'],tokens_base=r['inference_totalTokens_mean'],
           p95_active=l['inference_wall_p95'],p95_base=r['inference_wall_p95'])
        assert item['scored']==sum(item[m] for m in ('gain','tie','loss'))
        rows[gname]=item
        ledger[gname]=dict(item=item,keys=keys,win=[k for k,v in diffs.items() if v>1e-9],loss=[k for k,v in diffs.items() if v< -1e-9])
    file='gate-dev-'+active+'-'+base
    save(OUT/'analysis'/(file+'.json'),dict(groups=ledger,digest=digest(ledger),left=digest(y),right=digest(x)))
    path=W/(file+'.csv')
    text=emit_csv(list(rows['all']),rows.values())
    if path.exists():assert path.read_text()==text
    path.write_text(text)
    print(active,'vs',base,'N + = -  banks+ banks-  Δ avg inference token')
    for n in ['all',*SEVEN,'small_yes','small_no','scattered_yes','scattered_no','fits_yes','fits_no','weak_single_hit_yes','weak_single_hit_no']:
        if n not in rows:continue
        u=rows[n]
        print(n,*[u[k] for k in ('cases','gain','tie','loss','positive_histories','negative_histories')],round(u['tokens_active']-u['tokens_base']))
if __name__=='__main__':inspect(*sys.argv[1:])
