"""Score/cost reader. Inspect only fully closed arm groups."""
from fsdata import *
import math,statistics
from statistics import fmean
V=OUT/'v2';Z=W/'v2'
def entry(name,arm):
    root=V/'studies'/name;d=read(root/'lock.json')
    done=read(root/'done.json')
    assert done['lock']==read(root/'frozen.json')['digest']==digest(d)
    folder=root/'arms'/arm
    scores=read(folder/'scores.json');costs=read(folder/'costs.json');answers=read(folder/'answers.json')
    assert done['receipts'][arm]==digest(costs)
    assert scores['digest']==digest(scores['rows']) and scores['answers']==answers['digest']==digest(answers['rows'])
    assert costs['answers']==filehash(folder/'answers.json') and costs['scores']==filehash(folder/'scores.json')
    assert costs['digest']==digest(costs['rows']) and costs['rows'].keys()==scores['rows'].keys()
    assert len(scores['rows'])==d['inputs']['count']
    return dict(study=name,arm=arm,folder=folder,split=d['split'],costs=costs['rows'],rows=scores['rows'],report=scores['report'],answers=answers['rows'])
def quantile(vals,target=.95):
    return sorted(vals)[math.ceil(target*len(vals))-1]
def agg(costs):
    rows=list(costs.values());n=len(rows)
    def by(metric,stages):
        return [sum(r[k].get(metric,0) for k in stages) for r in rows]
    online=['search','reader'];allstages=online+['judge']
    stages={k:sum(by('calls',[k])) for k in allstages}
    return dict(n=n,**stages,total=sum(stages.values()),calls=sum(stages.values())/n,
        memory=fmean(x['memory'] for x in rows),preview=fmean(x['preview'] for x in rows),
        tokens=fmean(by('totalTokens',allstages)),online=fmean(by('totalTokens',online)),
        p95=quantile(by('wall',online)),mean=fmean(by('wall',online)),withjudge_p95=quantile(by('wall',allstages)))
def paired(a,b,suite):
    v=[]
    for k,t in a['rows'].items():
        if not (t['suite']==suite or (suite=='core' and t['suite'] in CORE)):continue
        z=b['rows'][k]
        if t['score'] is None or z['score'] is None:assert t['score']==z['score'];continue
        v.append(float(t['score'])-float(z['score']))
    return [sum(t>0 for t in v),sum(t==0 for t in v),sum(t<0 for t in v)]
def inspect(study):
    d=read(V/'studies'/study/'lock.json');arms=list(d['arms'])
    if 'W2' in arms:arms.insert(0,arms.pop(arms.index('W2')))
    b=entry(study,arms[0]);suites=[s for s in ('core',*CORE,'meme','mab') if s in b['report']['scores']]
    print(study,' '.join(suites),'| mean_online mean_total p95 S R J | core wins/ties/losses against',arms[0])
    for arm in arms:
        x=entry(study,arm)
        c=agg(x['costs'])
        print(arm,*[f"{100*x['report']['scores'][s]:.2f}" for s in suites],
            '|',round(c['online']),round(c['tokens']),round(c['p95'],3),*[c[k] for k in ('search','reader','judge')],
            '|',paired(x,b,'core'))
if __name__=='__main__':
    for study in sys.argv[1:]:inspect(study)
