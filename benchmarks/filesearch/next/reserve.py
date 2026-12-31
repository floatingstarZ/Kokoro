"""Deterministic, disjoint blind evaluation panels. No predictions are loaded."""
from fsdata import *
from pathlib import Path
from audit_data import norm
from unittest.mock import patch
import confirm_panel as cp
import library,re
N=Path(__file__).resolve().parent
V=OUT/'v2'
Y=V/'panels/y'
K=V/'panels/k'
SEED='kokoro/files/v2/'
def base(split):
    assert split in ('k','y')
    return V/'panels'/split
def draw(s,qs,refs):
    dest=cp.CX; prior=panel()['items']+read(OUT/'confirmation/panel.json')['items']
    if dest==K:prior+=read(Y/'panel.json')['items']
    stem=lambda key:key.removesuffix('_abs')
    skip=set(stem(r['q']['id']) for r in prior if r['suite']==s)
    skip.update(stem(k) for k in read(B/'alignment/manifest.json')['panels'][s]['ids'])
    if s=='long':
        skip.update(read(Y/'mab/qa_only.json'))
        skip.update(read(Y/'mab/driver.json')['long_stems'])
    skip_users={r['q']['user'] for r in prior if r['suite']==s and r['split']=='dev'}
    wording={norm(r['q']) for r in prior if r['suite']==s}
    wording.update(norm(cp.sanitize(q)) for q in qs if stem(q['id']) in skip)
    if s=='replay':hist,idx=cp.persona()
    pool=defaultdict(list);drop=Counter()
    for q in qs:
        k=q['id'];u=q['user_id']
        if stem(k) in skip:drop['id']+=1;continue
        if u in skip_users:drop['dev_history']+=1;continue
        if norm(cp.sanitize(q)) in wording:drop['text']+=1;continue
        if s=='replay' and (k not in idx or idx[k]['shared_context_id']!=u or not 0<int(idx[k]['end_index_in_shared_context'])<=len(hist[u])):
            drop['unverifiable']+=1;continue
        pool[cp.group(q)].append(q)
    target=80 if dest==Y else 20
    counts={g:len(v) for g,v in pool.items()};total=sum(counts.values())
    quota={g:n*target//total for g,n in counts.items()}
    for g in sorted(counts,key=lambda g:(-(counts[g]*target%total),g))[:target-sum(quota.values())]:
        quota[g]+=1
    usage=Counter();chosen=[]
    for g in sorted(pool,key=lambda g:(counts[g],g)):
        for _ in range(quota[g]):
            available=[q for q in pool[g] if stem(q['id']) not in skip and norm(cp.sanitize(q)) not in wording]
            assert available,(s,g,counts,quota)
            q=min(available,key=lambda a:(usage[a['user_id']],cp.rank([s,a['id']])))
            skip.add(stem(q['id']));wording.add(norm(cp.sanitize(q)))
            chosen.append(q);usage[q['user_id']]+=1
    assert len(chosen)==target and not skip_users.intersection(usage)
    log=dict(population=len(qs),drop=drop,eligible=counts,quota=quota,ids=[q['id'] for q in chosen],histories=len(usage))
    assert not set(log['ids'])&set(refs['ids'])
    return chosen,log
def reserve_meme():
    from confirm_panel import episodes,audit_items,mm,mmencode,mmdecode,CX,SEED,History,doc,content
    old=set(read(LOCK)['meme']['episodes'])|{q['episode'] for q in audit_items()}
    pool=defaultdict(list)
    for z in episodes():
        if z['episode_id'] not in old:pool[z['domain'],len(z['after_questions']['questions'])].append(z)
    design={('personal_life',6):2,('personal_life',8):1,('software_project',7):2,('software_project',8):1}
    assert set(pool)==set(design)
    sampled=[x for k,v in sorted(pool.items()) for x in sorted(v,key=lambda e:cp.rank(['meme',e['episode_id']]))[:design[k]]]
    assert len(sampled)==6
    driver,keys=mm.project(sampled,namespace=[SEED,'filler32k'])
    assert len(keys)==72
    save(CX/'selection/meme.json',dict(episodes=[e['episode_id'] for e in sampled],driver=digest(driver.events)))
    path=CX/'private/meme.json';data=mmencode(keys)
    if not path.exists():path.write_bytes(data)
    assert data==path.read_bytes() and mmdecode(data)==keys
    stores=[];store=None;pending=[];queries=[];n=0
    for e in driver.events+[dict(op='reset')]:
        op=e['op']
        if op in ('write','reset') and queries:
            store.add(pending,queries,n);pending=[];queries=[]
        if op=='reset':store=None;n=0
        elif op=='write':
            session=e['session'];pending.append(doc(content(session['conversation']),mm.timestamp(session['timestamp'])))
            n+=len(session['conversation'])
        elif op=='finalize':
            uid=e['user'];assert n==len(driver.history[uid])
            if store is None:
                store=History('meme',uid);stores.append(store)
        else:
            assert op=='query'
            key=e['id'];q=driver.blind[key];assert q['user']==uid
            queries.append(dict(id=key,**{k:q[k] for k in ('user','query','retrieval','meta')}))
    assert all(len(h.snapshots)==2 for h in stores)
    return stores

def build(split):
    dest=base(split);seed=SEED+split
    expect=dict.fromkeys(CORE,80 if split=='y' else 20)
    if split=='y':expect.update(meme=72,mab=read(Y/'mab/driver.json')['tasks'])
    banks=[];data=[];seen=set()
    blocked=set(read(OUT/'confirmation/selection/meme.json')['episodes'])
    episodes=cp.episodes
    with patch.multiple(cp,CX=dest,SEED=seed,sample=draw,episodes=lambda:(e for e in episodes() if e['episode_id'] not in blocked)):
        for s in expect:
            group=cp.core(s) if s in CORE else reserve_meme() if s=='meme' else cp.extra_mab()
            for h in group:
                h.bank='v2'+split+'-'+cp.rank([s,h.user])[:24]
                assert h.bank not in seen;seen.add(h.bank)
                f=dest/'inputs'/(h.bank+'.json');save(f,vars(h))
                banks.append(dict(bank=h.bank,suite=s,sha=filehash(f)))
                for i,v in enumerate(h.snapshots):
                    assert digest(h.docs[:v['n']])==v['prefix']
                    for q in v['queries']:
                        assert set(q)=={'id','user','query','retrieval','meta'} and re.fullmatch(r'[\w.-]+',q['id'])
                        assert set(q['meta'])<={'speaker_a','speaker_b','query_timestamp'}
                        ts=q['meta'].get('query_timestamp')
                        if ts:assert not any(d['event_date'] and d['event_date']>ts for d in h.docs[:v['n']])
                        data.append(dict(bank=h.bank,suite=s,view=i,n=v['n'],prefix=v['prefix'],split=split,q=q))
            print(stamp(),split,s,len(group),'histories',flush=True)
        data.sort(key=lambda r:cp.rank(ident(r)))
    assert len(set(map(ident,data)))==len(data) and Counter(r['suite'] for r in data)==expect
    prior=panel()['items']+cp.confirm()['items']+([] if split=='y' else read(Y/'panel.json')['items'])
    assert set(map(ident,data)).isdisjoint(map(ident,prior))
    for s in CORE:
        new={norm(x['q']) for x in data if x['suite']==s}
        assert len(new)==expect[s] and not new.intersection(norm(x['q']) for x in prior if x['suite']==s)
    p=dict(id=digest(data),items=data,banks=banks,seed=seed,counts=expect,policy=filehash(N/'PLAN.md'),
           sources={s:filehash(dest/'private'/(s+'.json')) for s in expect},prior=digest(prior),
           selection={str(f.relative_to(dest)):filehash(f) for d in ('selection','mab') for f in sorted((dest/d).glob('*.json'))})
    if split=='y':save(dest/'schedule.json',dict(mab=dict(driver=read(dest/'mab/driver.json')['events'])))
    save(dest/'panel.json',p)
    print(stamp(),split,len(data),p['id'],flush=True)
def load(split):
    p=read(base(split)/'panel.json')
    assert digest(p['items'])==p['id'] and p['policy']==filehash(N/'PLAN.md')
    assert p['counts']==Counter(r['suite'] for r in p['items'])
    return p
def index(split):
    dest=base(split);p=load(split)
    with patch.multiple(library,OUT=V,history=cp.get_history),patch.object(cp,'CX',dest):
        index=[library.build(b) for b in p['banks']]
        hashes={r['bank']+'/'+str(r['view']):filehash(library.linkpath(r)) for r in p['items']}
    save(dest/'index.json',dict(panel=p['id'],views=hashes,compiler=filehash(SRC/'library.py')))
    perf=dest/'compile.json'
    if not perf.exists():save(perf,index)
    print(stamp(),split,len(hashes),'views',sum(z['rows'] for z in index),'lines',digest(hashes),flush=True)
if __name__=='__main__':
    for s in ('y','k'):build(s)
    for s in ('y','k'):index(s)
