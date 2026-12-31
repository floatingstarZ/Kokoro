"""Describe how predictive the suite is of routing. No model use, no policy changes."""
from ledger2 import *
from protocol import rows_for,bindings,control
from reserve import load
from retrieve import connect
from fastgate import inspect as short,route_inputs
from rollup import devset
import flex,flexfixed,g4

def current(stage):
    if stage=='D189':
        old=devset()
        for a in ('Flex','FlexF'):
            old[a]['folder']=OUT/'experiments'/a/'dev'
            old[a]['answers']=read(old[a]['folder']/'answers.json')['rows']
        return 'dev',old['Flex'],old['FlexF']
    assert stage in ('Y528','K100')
    a=entry(stage,'Flex');b=entry(stage,'FlexF')
    return a['split'],a,b

def volume(row):
    masked={k:row[k] for k in ('n','bank','view','prefix')}
    base=short(masked)
    db,m=connect(masked)
    try:
        parts={s:(count,x) for s,count,x in db.execute(
            'select role,sum(1+(nt>=2)),sum(nt) from passage group by role')}
        broken=route_inputs(m['shape'],parts,g4.CAP)
        assert base['archive']==broken['archive']
        return base,broken
    finally:db.close()

def controls(name):
    sp,a,b=current(name)
    rows=rows_for(sp)
    assert set(map(ident,rows))==set(a['rows'])==set(b['rows'])
    per=defaultdict(Counter);ways=defaultdict(Counter);banks=defaultdict(set);switch=defaultdict(set)
    changed=defaultdict(set);cache={};records={}
    with control(name,False),bindings(sp,rows):
        for r in rows:
            k=ident(r);s=r['suite'];key=r['bank'],r['view']
            if key not in cache:cache[key]=volume(r)
            base,alt=cache[key]
            path=flex.choose(base)
            other=flex.choose(alt)
            for method,target in [(a,path),(b,flexfixed.choose(base))]:
                raw=read(method['folder']/'evidence'/(k+'.json'))
                assert digest(raw)==method['answers'][k]['context']
                gate=raw['trace']['gate']
                assert gate['path']==target and all(gate['features'][j]==v for j,v in base.items())
            ask=len(a['answers'][k]['calls'])
            assert not b['answers'][k]['calls'] and ask==int(path=='Q8')
            left=a['rows'][k]['score'];right=b['rows'][k]['score']
            assert (left is None)==(right is None)
            diff=None if left is None else float(left)-float(right)
            if not ask:assert a['answers'][k]['key']==b['answers'][k]['key']
            for label in [s,'all']+(['core'] if s in CORE else []):
                cost=a['costs'][k]['search'].get('totalTokens',0)
                per[label].update(n=1,planned=ask,change=int(path!=other),tokens=cost)
                if ask and diff is not None:
                    per[label].update(scored=1,win=int(diff>0),tie=int(diff==0),loss=int(diff<0),net=diff)
                    if diff:changed[label].add(key[0])
                ways[label][path]+=1
                banks[label].add(key[0])
                if path!=other:switch[label].add(key[0])
            records[k]=dict(route=path,split_route=other)
    for k in per:per[k].update(histories=len(banks[k]),affected=len(switch[k]),different=len(changed[k]))
    proxy=dict(overall=max(ways['core'].values())/per['core']['n'],
               by_suite=sum(max(ways[k].values()) for k in CORE)/per['core']['n'],
               sources=[s for s in CORE if per[s]['planned']])
    out=dict(counts=per,paths=ways,proxy=proxy,records=digest(records))
    if name=='Y528':
        krows=load('k')['items'];d={}
        for s in CORE:
            earlier=[r for r in krows if r['suite']==s]
            test=[r for r in rows if r['suite']==s]
            d[s]=dict(same_k_prefix=sum(r['prefix'] in {q['prefix'] for q in earlier} for r in test),
                      same_k_user=sum(r['q']['user'] in {q['q']['user'] for q in earlier} for r in test))
        out.update(overlap=d)
    save(V/'proof/rollup'/(name+'-traffic.json'),out)
    print(name,dict(per['core']),proxy,dict(ways['core']),out.get('overlap',{}))
    return out
if __name__=='__main__':
    for n in sys.argv[1:]:controls(n)
