"""Actual elapsed times include file parsing and output writing. Preserve partial attempts separately."""
import math,sys,statistics
from fsdata import read,digest,OUT,save
from trial import outputs
from grade import read_answers
from compare import sealed
from collections import defaultdict,Counter

def summarize(times):
    data=sorted(times)
    if not data:return {}
    return dict(n=len(data),mean=round(statistics.fmean(data),4),median=round(data[math.ceil(.5*len(data))-1],4),
                p95=round(data[math.ceil(.95*len(data))-1],4),max=round(max(data),4))

def collect(name,split):
    f=outputs(name,split);ans,man=read_answers(f)
    c=sealed(f/'costs.json');parts=defaultdict(list)
    for sub in (OUT/'durations'/name/split).glob('*'):
        for file in sub.glob('*.json'):
            x=read(file);k=x['id']
            assert digest(ans[k])==x['answer'] and x['duration_ns']>0 and x['at']<=x['end']
            parts[k].append(x)
    assert set(parts)==set(c)==set(ans)
    outcomes=defaultdict(list);records={}
    for k,logs in parts.items():
        tries=sum(c[k][s].get('attempts',0) for s in ('search','reader'))
        full=[x for x in logs if x['admitted']==tries]
        assert len(full)<=1 and all(0<=x['admitted']<=tries for x in logs)
        measured=min(logs,key=lambda x:x['at'])
        sec=measured['duration_ns']/1e9
        key='fresh' if full else 'part_replay' if measured['admitted'] else 'all_replay'
        if full:
            assert measured==full[0]
            assert sec+.02>=sum(c[k][s].get('wall',0) for s in ('search','reader'))
        outcomes[key].append(sec);outcomes['actual'].append(sec)
        records[k]=dict(tries=tries,kind=key,record=measured,duplicates=len(logs)-1)
    obj=dict(summary={k:summarize(v) for k,v in outcomes.items()},rows=records,digest=digest(records),answers=digest(ans))
    save(f/'timing.json',obj)
    print(name,split,obj['summary'])
    return obj
if __name__=='__main__':collect(*sys.argv[1:])
