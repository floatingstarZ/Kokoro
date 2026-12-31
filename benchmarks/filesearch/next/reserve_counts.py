"""Frozen evaluation inventory. Count remaining distinct public questions, never materialize a new split."""
from collections import Counter,defaultdict
from ledger2 import HERE,V,B,CORE,read,digest,save
from zpanel import past,exclude,stem,DEST,cp,norm


def distinct(pairs):
    # One id root and one normalized query per question. Only the maximum cardinality is exported.
    edges=defaultdict(set)
    for a,b in pairs:
        edges[a].add(b)
    taken={}
    def augment(v,used):
        for item in sorted(edges[v]):
            if item in used:
                continue
            used.add(item)
            if item not in taken or augment(taken[item],used):
                taken[item]=v
                return True
        return False
    return sum(augment(k,set()) for k in sorted(edges))


def remaining(s,old,z):
    ref=read(HERE/'mini700.lock.json')['panels'][s]['refs'][0]
    raw,actual=cp.blob(ref['path'])
    assert actual==ref
    items=[cp.sanitize(x) for x in raw]
    del raw
    assert len({e['id'] for e in items})==len(items)
    skip,blocked,wording=exclude(s)
    used=[e['q'] for e in old+z if e['suite']==s]
    prev={x['user'] for x in used}
    skip.update(stem(q['id']) for q in used)
    wording.update(norm(q) for q in used)
    prev.update(x['user'] for x in items if stem(x['id']) in skip)
    wording.update(norm(x) for x in items if stem(x['id']) in skip)
    if s=='replay':
        history,index=cp.persona()
    calibrated=set()
    if s=='long':
        calibrated={stem(x['key']) for x in read(B/'mini-v1/longmemeval-s.json')}
    eligible=[]
    for x in items:
        k,u=x['id'],x['user']
        if stem(k) in skip or u in blocked or norm(x) in wording:
            continue
        if s=='replay' and (k not in index or index[k]['shared_context_id']!=u or
                not 0<int(index[k]['end_index_in_shared_context'])<=len(history[u])):
            continue
        eligible.append((stem(k),norm(x),u))
    unique=distinct((a,b) for a,b,_ in eligible)
    users={u for _,_,u in eligible}
    fresh=distinct((a,b) for a,b,u in eligible if u not in prev)
    uncal=distinct((a,b) for a,b,u in eligible if a not in calibrated)
    initial=read(DEST/'selection'/(s+'.json'))
    upper=sum(initial['eligible'].values())-len(initial['ids'])
    assert fresh<=unique<=len(eligible)<=upper
    return dict(source=digest(ref),max_before_duplicate_filter=upper,eligible=len(eligible),distinct=unique,
                users=len(users),new_users=len(users-prev),fresh=fresh,exclude_calibration=uncal)


if __name__=='__main__':
    assert __debug__
    previous=past()
    z=read(DEST/'panel.json')
    assert digest(z['items'])==z['id'] and z['prior']==digest(previous)
    counts={s:remaining(s,previous,z['items']) for s in CORE}
    save(V/'proof/remaining-questions.json',dict(prior=z['prior'],z=z['id'],counts=counts))
    for s,t in counts.items():
        print(s,{k:v for k,v in t.items() if k!='source'})
