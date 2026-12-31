"""Constrained reflective search over previously measured program executions. No model or scheduler."""
from ledger2 import *
from routekit import TESTS,decide,evaluate
from itertools import product,combinations
from pathlib import Path
from grade import summarize
N=Path(__file__).resolve().parent
FROZEN=('W2','GF2','Q8','F8','AM8')
NEW=('Index','Ask','Gate')
def read_trials():
    d={}
    keys={ident(r) for r in cases('dev')}
    for a in (*FROZEN,*NEW):
        if a in NEW:
            e=entry('Days189',a);root=e['folder']
        else:root=OUT/'experiments'/a/'dev'
        s=read(root/'scores.json');c=read(root/'costs.json')
        assert s['digest']==digest(s['rows']) and c['digest']==digest(c['rows'])
        assert keys==s['rows'].keys()==c['rows'].keys()
        d[a]={}
        for k,z in s['rows'].items():
            v=c['rows'][k];sr=v['search'];rr=v['reader'];jj=v['judge']
            assert z['split']=='dev' and z['bank']==v['bank'] and z['suite']==v['suite']
            tokens=rr['totalTokens']+sr.get('totalTokens',0)
            d[a][k]=dict(value=z['score'],bill=tokens,all=tokens+jj.get('totalTokens',0),calls=sr.get('calls',0),
                          p95=rr['wall']+sr.get('wall',0),label=z,reader=z['reader'])
    return d
def folds(core):
    group={s:sorted({r['bank'] for r in core if r['suite']==s},key=lambda v:digest(['v2/fold',v])) for s in CORE}
    a={b for z in group.values() for b in z[::2]}
    b={b for z in group.values() for b in z[1::2]}
    assert a.isdisjoint(b)
    return ([ident(r) for r in core if r['bank'] in g] for g in (a,b))
def options():
    for n in (1,2):
        for group in combinations(TESTS,n):
            for sign in product(('','!'),repeat=n):
                yield tuple(x+y for x,y in zip(sign,group))
def metrics(selected):
    by=defaultdict(list);total=calls=0
    for z in selected:
        by[z['label']['suite']].append(z['value'])
        total+=z['bill'];calls+=z['calls']
    score=fmean(sum(v)/len(v) for v in by.values())
    return (round(score*100,9),total/len(selected),calls/len(selected))
def feasible(m,base):return m[1]<=base[1] and m[2]<=.40
def progress(m,parent):return m[0]>parent[0] or (m[0]==parent[0] and m[1]<=.95*parent[1])
def priority(m,edit):return -m[0],m[1],len(edit[0]),edit
def frontier(group):
    return [x for x in group if not any((y[0][0]>=x[0][0] and y[0][1]<=x[0][1] and y[0][:2]!=x[0][:2]) for y in group)]
def optimize(data,bits,feedback,validation):
    assert set(feedback).isdisjoint(validation)
    assert {data['W2'][k]['label']['bank'] for k in feedback}.isdisjoint(data['W2'][k]['label']['bank'] for k in validation)
    actions=sorted(data)
    def draw(ids,program):
        return [data[decide(bits[k],program)][k] for k in ids]
    program=[];audit=[];excluded=set()
    budgetA=metrics(draw(feedback,[]));budgetB=metrics(draw(validation,[]))
    masks=[]
    for c in options():
        touched=[i for i,k in enumerate(feedback) if evaluate(bits[k],c)]
        if len(touched)<5 or len({data['W2'][feedback[i]]['label']['bank'] for i in touched})<2:continue
        masks.append((c,touched))
    for step in range(3):
        current=draw(feedback,program);a=metrics(current);b=metrics(draw(validation,program))
        shortlist={};count=Counter();buffer=[]
        for action in actions:
            for c,hit in masks:
                edit=(c,action)
                if edit in excluded:continue
                remapped=current.copy()
                changed=[]
                for i in hit:
                    proposed=data[action][feedback[i]];remapped[i]=proposed
                    if proposed['reader']!=current[i]['reader'] or proposed['calls']!=current[i]['calls']:
                        changed.append(feedback[i])
                count['tried']+=1
                if len(changed)<5 or len({data['W2'][k]['label']['bank'] for k in changed})<2:
                    count['minor']+=1;continue
                stat=metrics(remapped)
                if not feasible(stat,budgetA):count['over']+=1;continue
                if not progress(stat,a):count['flat']+=1;continue
                item=(stat,edit)
                if action not in shortlist or priority(*item)<priority(*shortlist[action]):shortlist[action]=item
        contenders=sorted(frontier(list(shortlist.values())),key=lambda x:priority(*x))
        eligible=[]
        for m,edit in contenders:
            z=metrics(draw(validation,program+[edit]))
            ok=feasible(z,budgetB) and progress(z,b)
            if ok:eligible.append((z,edit))
            excluded.add(edit)
            buffer.append(dict(change=edit,training=m,validation=z,eligible=ok,
                               reason='eligible' if ok else 'cost' if not feasible(z,budgetB) else 'no validation improvement'))
        winner=min(eligible,key=lambda x:priority(*x))[1] if eligible else None
        audit.append(dict(current=list(program),feedback=a,validation=b,counts=count,
                          shortlist=shortlist,checks=buffer,accepted=winner))
        if not winner:break
        program.append(winner)
    return dict(program=program,feedback=digest(feedback),validation=digest(validation),history=audit,
                initial=[budgetA,budgetB],final=[metrics(draw(f,program)) for f in (feedback,validation)])
def details(data,bits,program,ids):
    decisions={k:decide(bits[k],program) for k in ids}
    chosen={k:data[act][k] for k,act in decisions.items()}
    scores=summarize({k:v['label'] for k,v in chosen.items()})['scores']
    by=defaultdict(Counter);pairs=Counter();costs=Counter()
    for k,act in decisions.items():
        v=chosen[k];s=v['label']['suite'];by[s][act]+=1
        for t in ('all','bill','calls'):costs[t]+=v[t]
        if s in CORE:
            margin=v['value']-data['W2'][k]['value']
            pairs['win' if margin>0 else 'loss' if margin<0 else 'same']+=1
    return dict(scores=scores,usage=by,counts=costs,n=len(ids),pair=pairs,p95=quantile([x['p95'] for x in chosen.values()]),
                choices=digest(decisions))
def train():
    data=read_trials()
    z=read(V/'proof/signals.json');bits=z['rows'];assert z['sha']==filehash(N/'routekit.py')
    rows=cases('dev');ids=[ident(r) for r in rows]
    core=[r for r in rows if r['suite'] in CORE]
    a,b=folds(core)
    primary=optimize(data,bits,a,b);reverse=optimize(data,bits,b,a)
    transfers={}
    for s in CORE:
        drop={ident(r) for r in core if r['suite']==s}
        alt=optimize(data,bits,[k for k in a if k not in drop],[k for k in b if k not in drop])
        test=sorted(drop)
        transfers[s]=dict(program=alt['program'],held=details(data,bits,alt['program'],test),base=details(data,bits,[],test))
    return dict(data=digest(data),features=digest(z),plan=filehash(N/'AUTO.md'),code=filehash(N/'evolve.py'),
                main=primary,reverse=reverse,transfer=transfers,
                results={k:details(data,bits,prog,ids) for k,prog in [('W2',[]),('Selected',primary['program']),('Reverse',reverse['program'])]})
if __name__=='__main__':
    report=train();save(V/'proof/evolution.json',report)
    print('digest',digest(report))
    for name in ('main','reverse'):
        print(name,report[name]['program'],report[name]['final'])
    for s,r in report['transfer'].items():print(s,r['program'],r['held']['scores'][s],r['base']['scores'][s])
