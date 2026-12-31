"""Lock disjoint extra public questions. No model output or scoring here."""
from fsdata import *
import itertools, re, functools
from datetime import datetime
from hs900_prepare import History,doc,content
from codex_amb import blob
from audit_data import norm
from bad_cases import persona
from benchmarks.expansion.meme import adapter as mm
from benchmarks.expansion.meme.sources import audit_items,episodes,encode as mmencode,decode as mmdecode
import library
CX=OUT/'confirmation'
SEED='fs-confirm-v1'
def rank(z):return digest([SEED,z])
def group(q):
    m=q['meta']
    return m.get('question_type') or m.get('category') or m['question_category']
def sanitize(q):
    m=q['meta']
    return dict(id=q['id'],user=q['user_id'],query=q['query'],retrieval=m.get('retrieval_query') or q['query'],
        meta={k:v for k,v in m.items() if k in ('query_timestamp','speaker_a','speaker_b')})
def sample(s,qs,base):
    seen=cases('all',s)
    skip_ids={r['q']['id'].removesuffix('_abs') for r in seen}
    skip_ids.update(k.removesuffix('_abs') for k in read(B/'alignment/manifest.json')['panels'][s]['ids'])
    if s=='long':
        skip_ids.update(read(CX/'mab/driver.json')['long_stems'])
        key=read(B/'expansion/mab/pilots/mini900-v1/private/key.json')
        skip_ids.update(v['question_id'].removesuffix('_abs') for v in key.values() if 'question_id' in v)
    skip_q={norm(r['q']) for r in seen}
    skip_u={r['q']['user'] for r in seen if r['split']=='dev'}
    drop=Counter();pool=defaultdict(list)
    if s=='replay':hist,idx=persona()
    for q in qs:
        u=q['user_id'];i=q['id']
        if i.removesuffix('_abs') in skip_ids:drop['id']+=1;continue
        if u in skip_u:drop['dev_history']+=1;continue
        if norm(sanitize(q)) in skip_q:drop['text']+=1;continue
        if s=='replay' and (i not in idx or idx[i]['shared_context_id']!=u or not 0<int(idx[i]['end_index_in_shared_context'])<=len(hist[u])):
            drop['unverifiable']+=1;continue
        pool[group(q)].append(q)
    counts={g:len(v) for g,v in pool.items()};total=sum(counts.values())
    quota={g:n*40//total for g,n in counts.items()}
    for g in sorted(quota,key=lambda g:(-(counts[g]*40%total),g))[:40-sum(quota.values())]:
        quota[g]+=1
    usage=Counter();selected=[];roots=set()
    for g in sorted(pool,key=lambda g:(counts[g],g)):
        for _ in range(quota[g]):
            left=[x for x in pool[g] if x['id'].removesuffix('_abs') not in roots]
            q=min(left,key=lambda z:(usage[z['user_id']],rank([s,z['id']])))
            selected.append(q);usage[q['user_id']]+=1;roots.add(q['id'].removesuffix('_abs'))
    assert len(selected)==40 and not (set(usage)&skip_u)
    log=dict(population=len(qs),drop=drop,eligible=counts,quota=quota,ids=[q['id'] for q in selected],histories=len(usage))
    assert set(log['ids']).isdisjoint(base['ids'])
    return selected,log
def core(s):
    base=read(HERE/'mini700.lock.json')['panels'][s]
    qs,ref=blob(base['refs'][0]['path']);assert ref==base['refs'][0]
    selected,log=sample(s,qs,base)
    by=defaultdict(list);records=defaultdict(list)
    for q in selected:by[q['user_id']].append(sanitize(q))
    docs,ref=blob(base['refs'][1]['path']);assert ref==base['refs'][1]
    for d in docs:
        if d['user_id'] in by:records[d['user_id']].append(d)
    if s=='replay':original,idx=persona()
    result=[]
    for u,qs in sorted(by.items()):
        ds=records[u];h=History(s,u)
        if s=='replay':
            n=0;ends=set();batches=defaultdict(list)
            for d in sorted(ds,key=lambda x:int(x['id'].rsplit('_',1)[1])):
                seq=re.split(r'\n\n(?=\[(?:USER|ASSISTANT|SYSTEM)\] )',d['content'])
                assert original[u][n:n+len(seq)]==seq
                n+=len(seq);ends.add(n)
            assert n==len(original[u])
            for q in qs:
                end=int(idx[q['id']]['end_index_in_shared_context'])
                assert 0<end<=n and q['query'].startswith(q['retrieval']+'\n\n')
                batches[end].append(q)
            start=0
            for end,items in sorted(batches.items()):
                parts=[]
                for j in sorted({i for i in ends if start<i<end}|{end}):
                    parts.append(doc('\n\n'.join(original[u][start:j])));start=j
                h.add(parts,items,end)
        else:
            if s=='long':ds.sort(key=lambda d:datetime.fromisoformat(d['timestamp']))
            if s=='locomo':
                ds.sort(key=lambda d:int(d['id'].rsplit('_',1)[1]))
                latest=max(d['timestamp'] for d in ds)
                assert ds[-1]['timestamp']==latest
                for q in qs:q['meta']['query_timestamp']=latest
                for d in ds:
                    d['content']=content([{k:v for k,v in x.items() if k in ('speaker','dia_id','text','blip_caption')} for x in json.loads(d['content'])])
            h.add([doc(d['content'],d.get('timestamp')) for d in ds],qs,len(ds))
        result.append(h)
    gold={q['id']:dict(answers=q['gold_answers'],meta=q['meta']) for q in selected}
    save(CX/'private'/(s+'.json'),gold)
    save(CX/'selection'/(s+'.json'),log)
    return result

def extra_meme():
    old=set(read(LOCK)['meme']['episodes'])|{q['episode'] for q in audit_items()}
    pool=defaultdict(list)
    for z in episodes():
        if z['episode_id'] not in old:pool[z['domain'],len(z['after_questions']['questions'])].append(z)
    sampled=[min(v,key=lambda e:rank(['meme',e['episode_id']])) for k,v in sorted(pool.items())]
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

def extra_mab():
    events=read(CX/'mab/blind.json');assert digest(events)==read(CX/'mab/driver.json')['events']
    stores=[]
    for reset,group in itertools.groupby(events,key=lambda e:e['op']=='reset'):
        if reset:
            e,=group;h=History('mab',e['user_id']);n=0;pending=[]
            continue
        for mode,items in itertools.groupby(group,key=lambda e:e['op']):
            if mode=='write':
                for stamp,turns in itertools.groupby(items,key=lambda e:e['timestamp']):
                    seq=list(turns);n+=len(seq);assert n==seq[-1]['seq']
                    if stamp:pending.append(doc(content([dict(role=x['role'],content=x['content']) for x in seq]),stamp))
                    else:pending.extend(doc(x['content']) for x in seq)
            else:
                assert mode=='query'
                q=[]
                for e in items:
                    assert n==e['through']
                    q.append(dict(id=e['id'],user=h.user,query=e['query'],retrieval=e['retrieval'],meta=dict(query_timestamp=e['timestamp']) if e['timestamp'] else {}))
                h.add(pending,q,n);pending=[]
        assert not pending;stores.append(h)
    return stores
def get_history(spec):
    p=CX/'inputs'/(spec['bank']+'.json');assert filehash(p)==spec['sha']
    return read(p)
def confirm():
    f=read(CX/'panel.json')
    assert digest(f['items'])==f['id'] and f['main']==panel()['id'] and len(f['items'])==300
    assert not {ident(r) for r in f['items']}&{ident(r) for r in panel()['items']}
    return f
def build():
    data=[];banks=[];seen=set();expected=dict(**dict.fromkeys(CORE,40),meme=72,mab=28)
    for s in (*CORE,'meme','mab'):
        stores=core(s) if s in CORE else extra_meme() if s=='meme' else extra_mab()
        for h in stores:
            h.bank='cx-'+rank([s,h.user])[:24];assert h.bank not in seen;seen.add(h.bank)
            f=CX/'inputs'/(h.bank+'.json');save(f,vars(h))
            banks.append(dict(bank=h.bank,suite=s,sha=filehash(f)))
            for i,v in enumerate(h.snapshots):
                assert digest(h.docs[:v['n']])==v['prefix']
                for q in v['queries']:
                    assert set(q.keys())=={'id','user','query','retrieval','meta'} and re.fullmatch(r'[\w.-]+',q['id'])
                    assert set(q['meta'])<={'speaker_a','speaker_b','query_timestamp'}
                    ts=q['meta'].get('query_timestamp')
                    if ts:assert not any(d['event_date'] and d['event_date']>ts for d in h.docs[:v['n']])
                    data.append(dict(bank=h.bank,suite=s,view=i,n=v['n'],prefix=v['prefix'],split='confirm',q=q))
        print(stamp(),s,len(stores),'histories',flush=True)
    data.sort(key=lambda r:rank(ident(r)));assert Counter(r['suite'] for r in data)==expected
    assert len(data)==len(set(map(ident,data)))==300
    out=dict(id=digest(data),main=panel()['id'],items=data,banks=banks,sources={s:filehash(CX/'private'/(s+'.json')) for s in expected},policy=filehash(SRC/'CONFIRM.md'))
    save(CX/'panel.json',out)
    assert out==confirm()
    print('confirmation sealed',len(data),out['id'],flush=True)
    old=library.history
    try:
        library.history=get_history
        index=[library.build(b) for b in banks]
    finally:library.history=old
    save(CX/'compilation'/('perf-'+str(time.time_ns())+'.json'),index)
    print(stamp(),sum(g['rows'] for g in index),'passages',flush=True)
if __name__=='__main__':build()
