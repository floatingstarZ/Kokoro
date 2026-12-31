"""One developmental ablation. No new model requests, no access to K, Y or Z."""
from ledger2 import *
from pathlib import Path
from concentration import observe,choices,choose
from evolve import folds,read_trials
N=Path(__file__).resolve().parent
LOCK2=V/'proof/action-plan.json'
def design():
    return dict(files={x:filehash(N/x) for x in ('concentration.py','action_check.py','ACTION.md','evolve.py')},
                space=list(choices()),order=digest([ident(r) for r in cases('dev') if r['suite'] in CORE]))
def features(core):
    trial=entry('VerifyW','W2')
    out={}
    for r in core:
        k=ident(r)
        e=read(trial['folder']/'evidence'/(k+'.json'))
        assert digest(e)==trial['answers'][k]['context'] and not e['trace']['calls']
        out[k]=observe(r,e['trace']['ids'])
    return out
def metric(data,ids,actions):
    by=defaultdict(list);calls=0;bill=0
    for k in ids:
        d=data[actions[k]][k]
        by[d['label']['suite']].append(float(d['value']))
        calls+=d['calls'];bill+=d['bill']
    values={s:fmean(v)*100 for s,v in by.items()}
    return dict(score=fmean(values.values()),tasks=values,calls=calls/len(ids),online=bill/len(ids),
                traffic=Counter(actions[k] for k in ids))
def feasible(data,ids,actions,rule,record,baseline):
    objections=[]
    if rule is None:return ['no new program']
    if record['score']<baseline['score']-1e-8:objections.append('quality')
    if record['online']>.9*baseline['online']:objections.append('tokens')
    if record['calls']>.25:objections.append('calls')
    for action in ('Ask',rule[0]):
        rows=[data['W2'][k]['label'] for k in ids if actions[k]==action]
        if len({r['suite'] for r in rows})<2 or len({r['bank'] for r in rows})<4:objections.append(action+' concentrated')
        different={data['W2'][k]['label']['bank'] for k in ids if actions[k]!=action}
        if not any(r['bank'] in different for r in rows):objections.append(action+' single-destination')
    return objections
def solve(data,values,a,b):
    def route(rule):return {k:choose(v,rule) for k,v in values.items()}
    origin=route(None)
    x=metric(data,a,origin);y=metric(data,b,origin);trials=[]
    for rule in choices():
        actions=route(rule)
        u=metric(data,a,actions);reject=feasible(data,a,actions,rule,u,x)
        trials.append(dict(rule=rule,train=u,reject=reject))
    valid=[v for v in trials if not v['reject']]
    win=min(valid,key=lambda v:(-round(v['train']['score'],8),v['train']['online']))['rule'] if valid else None
    selected=route(win);r=metric(data,b,selected)
    reasons=feasible(data,b,selected,win,r,y)
    return dict(start=x,base=y,offers=trials,n=len(valid),rule=win,validation=r,reject=reasons),{k:selected[k] for k in b}
def run():
    assert digest(read(LOCK2)['design'])==digest(design())
    data=read_trials();core=[r for r in cases('dev') if r['suite'] in CORE]
    a,b=folds(core);assert len(a)+len(b)==149
    values=features(core)
    main,_=solve(data,values,a,b);reverse,_=solve(data,values,b,a)
    ids=list(values);transfer={};pred={}
    for s in CORE:
        test=[k for k in ids if data['W2'][k]['label']['suite']==s]
        train=[k for k in ids if k not in test]
        test_fold,steps=solve(data,values,train,test)
        assert not set(pred)&set(steps)
        pred.update(steps)
        transfer[s]={k:test_fold[k] for k in ('rule','n','validation','base')}
    base=metric(data,ids,{k:'W2' for k in ids});out=metric(data,ids,pred)
    delta={s:out['tasks'][s]-base['tasks'][s] for s in CORE}
    reject=main['reject'].copy()
    if min(delta.values())< -2.000001:reject.append('held-out loss')
    if sum(z>1e-6 for z in delta.values())<2:reject.append('no broad gains')
    if reverse['reject']:reject.append('reverse not stable')
    proof=dict(design=digest(read(LOCK2)),features=values,data=digest(data),
               main=main,reverse=reverse,transfer=transfer,base=base,cross=out,delta=delta,decline=reject)
    save(V/'proof/action-result.json',proof)
    for z in (main,reverse):
        print('permitted',z['n'],'rule',z['rule'],'base',round(z['base']['score'],2),
              'held',round(z['validation']['score'],2),z['reject'])
    print('transfer',base['score'],out['score'],delta,reject,digest(proof))
if __name__=='__main__':
    assert sys.argv[1:] in (['freeze'],['evaluate'])
    if sys.argv[1]=='freeze':
        assert not LOCK2.exists() and not (V/'studies/Y528/done.json').exists()
        save(LOCK2,dict(at=stamp(),design=design()))
        print('sealed',digest(read(LOCK2)),len(list(choices())))
    else:run()
