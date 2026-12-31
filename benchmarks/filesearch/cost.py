"""Trace exact replay dependencies and usage. Wall time here excludes queuing and file I/O."""
from collections import defaultdict,Counter
from statistics import fmean
import math
from fsdata import *
from fscall import verify
from trial import outputs
from grade import read_answers
def stages(folder,strict=False):
    ans,man=read_answers(folder)
    ledger=read(folder/'scores.json') if (folder/'scores.json').exists() else {}
    if ledger:assert ledger['digest']==digest(ledger['rows']) and ledger['answers']==digest(ans)
    records={}
    for k,a in ans.items():
        evidence=read(folder/'evidence'/(k+'.json'))
        assert digest(evidence)==a['context'] and read(folder/'inference'/(k+'.json'))==a
        assert evidence['prefix']==a['prefix'] and evidence['memory_tokens']==a['memory']
        judge=ledger.get('rows',{}).get(k,{}).get('judge',{})
        stages=[('search',item) for item in a['calls']]+[('reader',a['key'])]+[('judge',item) for item in judge.values()]
        rec=dict(prefix=a['prefix'],suite=a['suite'],id=a['id'],bank=a['bank'],memory=a['memory'],preview=a['preview'],n=len(evidence['trace']['ids']))
        for stage in ('search','reader','judge'):rec[stage]=Counter()
        for stage,key in stages:
            base=OUT/'rpc'/stage
            obj=read(base/'calls'/(key+'.json'));attempts=obj['attempts'];spec=obj['spec']
            assert digest(spec)==key and (spec['stage'],spec['benchmark'],spec['id'],spec['prefix'])==(stage,a['suite'],a['id'],a['prefix'])
            assert obj['digest']==digest(attempts) and attempts[-1]['status']=='ok'
            if strict:verify(base,key,spec)
            rec[stage].update(calls=1,attempts=len(attempts),failures=len(attempts)-1,wall=sum(item['wall'] for item in attempts))
            for it in attempts:
                if it['status']=='ok':
                    u=it['usage']
                    assert u['inputTokens']+u['outputTokens']==u['totalTokens']
                    rec[stage].update(u)
        records[k]=rec
    return records
def summarize(records):
    values=list(records.values())
    result={}
    for stage in ('search','reader','judge'):
        result[stage]=dict(sum((r[stage] for r in values),Counter()))
    def agg(x):
        x=sorted(x)
        return dict(sum=round(sum(x),3),mean=round(fmean(x),3),min=x[0],p50=x[math.ceil(len(x)*.5)-1],p95=x[math.ceil(len(x)*.95)-1],max=x[-1])
    for key in ('memory','preview','n'):
        result[key]=agg([v[key] for v in values])
    for key in ('totalTokens','wall','calls'):
        result['answer_'+key]=agg([round(sum(v[s].get(key,0) for s in ('search','reader')),3) for v in values])
    return result
def audit(name,split,strict=False):
    folder=outputs(name,split)
    r=stages(folder,strict)
    allscores={s:summarize({k:v for k,v in r.items() if s in ('all',v['suite'])}) for s in ['all',*sorted(set(x['suite'] for x in r.values()))]}
    if (folder/'scores.json').exists():
        obj=dict(rows=r,digest=digest(r),costs=allscores)
        save(folder/'costs.json',obj)
    for s,z in allscores.items():
        print(s,'calls S R J',*[z[i].get('calls',0) for i in ('search','reader','judge')],'answer sec',z['answer_wall']['mean'],'tokens',z['answer_totalTokens']['mean'],'memory',z['memory']['mean'])
    return allscores
if __name__=='__main__': audit(sys.argv[1],sys.argv[2],'--strict' in sys.argv)
