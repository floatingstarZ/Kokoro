"""Fresh, independent question holdout. Only input and label materializers open source datasets."""
from fsdata import *
from reserve import cp,V,N,load,library,norm
from unittest.mock import patch
from retrieve import connect
import re
DEST=V/'panels/z'
SEED='kokoro/files/v2/standard-reader/z'
COUNT=40

def past():
    with patch.object(cp,'CX',OUT/'confirmation'):
        return panel()['items']+cp.confirm()['items']+load('y')['items']+load('k')['items']
def stem(k):
    return k.removesuffix('_abs')
def exclude(s):
    rows=[r for r in past() if r['suite']==s]
    ids={stem(r['q']['id']) for r in rows}
    ids.update(stem(k) for k in read(B/'alignment/manifest.json')['panels'][s]['ids'])
    if s=='long':
        for path,key in [('qa_only.json',None),('driver.json','long_stems')]:
            item=read(V/'panels/y/mab'/path)
            ids.update(stem(k) for k in (item[key] if key else item))
    return ids,{r['q']['user'] for r in rows if r['split']=='dev'},{norm(r['q']) for r in rows}

def draw(s,qs,refs):
    skip,users,text=exclude(s)
    text.update(norm(cp.sanitize(q)) for q in qs if stem(q['id']) in skip)
    if s=='replay':history,idx=cp.persona()
    pool=defaultdict(list);drop=Counter()
    for q in qs:
        k=q['id'];u=q['user_id']
        if stem(k) in skip:drop['id']+=1;continue
        if u in users:drop['dev_history']+=1;continue
        if norm(cp.sanitize(q)) in text:drop['text']+=1;continue
        if s=='replay' and (k not in idx or idx[k]['shared_context_id']!=u or not 0<int(idx[k]['end_index_in_shared_context'])<=len(history[u])):
            drop['unverifiable']+=1;continue
        pool[cp.group(q)].append(q)
    counts={g:len(v) for g,v in pool.items()};n=sum(counts.values())
    assert n>=COUNT
    quota={g:v*COUNT//n for g,v in counts.items()}
    for g in sorted(quota,key=lambda g:(-(counts[g]*COUNT%n),g))[:COUNT-sum(quota.values())]:quota[g]+=1
    chosen=[];used=Counter()
    for g in sorted(pool,key=lambda g:(counts[g],g)):
        for _ in range(quota[g]):
            available=[q for q in pool[g] if stem(q['id']) not in skip and norm(cp.sanitize(q)) not in text]
            assert available,(s,g,counts,quota)
            q=min(available,key=lambda x:(used[x['user_id']],cp.rank([s,x['id']])))
            chosen.append(q);used[q['user_id']]+=1
            skip.add(stem(q['id']));text.add(norm(cp.sanitize(q)))
    assert len(chosen)==COUNT and not set(used)&users
    info=dict(population=len(qs),drop=drop,eligible=counts,quota=quota,ids=[x['id'] for x in chosen],histories=len(used))
    assert set(info['ids']).isdisjoint(refs['ids'])
    return chosen,info

def build():
    assert not (V/'proof/z-once.json').exists()
    banks=[];items=[];counts={s:COUNT for s in CORE}
    with patch.multiple(cp,CX=DEST,SEED=SEED,sample=draw):
        for s in CORE:
            group=cp.core(s)
            for h in group:
                h.bank='v2z-'+cp.rank([s,h.user])[:24]
                p=DEST/'inputs'/(h.bank+'.json')
                save(p,vars(h))
                banks.append(dict(bank=h.bank,suite=s,sha=filehash(p)))
                for i,v in enumerate(h.snapshots):
                    assert digest(h.docs[:v['n']])==v['prefix']
                    for q in v['queries']:
                        assert set(q)=={'id','user','query','retrieval','meta'} and re.fullmatch(r'[\w.-]+',q['id'])
                        assert set(q['meta'])<={'speaker_a','speaker_b','query_timestamp'}
                        t=q['meta'].get('query_timestamp')
                        if t:assert all(not d['event_date'] or d['event_date']<=t for d in h.docs[:v['n']])
                        if s=='life':assert t==max(d['event_date'] for d in h.docs[:v['n']])
                        items.append(dict(bank=h.bank,suite=s,view=i,n=v['n'],prefix=v['prefix'],q=q,split='z'))
            print(stamp(),s,len(group),flush=True)
        items.sort(key=lambda r:cp.rank(ident(r)))
    assert len({b['bank'] for b in banks})==len(banks)
    assert len({ident(r) for r in items})==len(items) and counts==Counter(r['suite'] for r in items)
    lock=dict(id=digest(items),seed=SEED,items=items,banks=banks,counts=counts,prior=digest(past()),
              source={k:filehash(N/k) for k in ('ZPLAN.md','zpanel.py','NEXT-QUESTION.md')},
              labels={s:filehash(DEST/'private'/(s+'.json')) for s in CORE},
              selection={s:filehash(DEST/'selection'/(s+'.json')) for s in CORE})
    save(DEST/'panel.json',lock)
    print('z',len(items),lock['id'],flush=True)
    with patch.multiple(library,OUT=V,history=cp.get_history),patch.object(cp,'CX',DEST):
        timings=[library.build(b) for b in banks]
        hashes={r['bank']+'/'+str(r['view']):filehash(library.linkpath(r)) for r in items}
    save(DEST/'index.json',dict(panel=lock['id'],views=hashes,compiler=filehash(SRC/'library.py')))
    if not (DEST/'compile.json').exists():save(DEST/'compile.json',timings)

def frozen():
    p=read(DEST/'panel.json')
    assert p['id']==digest(p['items']) and p['prior']==digest(past()) and p['seed']==SEED
    assert p['counts']==Counter(r['suite'] for r in p['items'])==dict.fromkeys(CORE,COUNT)
    for f,v in p['source'].items():assert filehash(N/f)==v
    for s in CORE:
        assert filehash(DEST/'private'/(s+'.json'))==p['labels'][s]
        assert filehash(DEST/'selection'/(s+'.json'))==p['selection'][s]
    return p
def check():
    data=frozen();prior=past();overlap={};views=read(DEST/'index.json')
    assert views['compiler']==filehash(SRC/'library.py') and views['panel']==data['id']
    for s in CORE:
        hist=[r for r in prior if r['suite']==s]
        skip,blocked,text=exclude(s)
        group=[r for r in data['items'] if r['suite']==s]
        words={norm(r['q']) for r in group}
        assert len(words)==COUNT and not words&text
        assert not any(stem(r['q']['id']) in skip or r['q']['user'] in blocked for r in group)
        overlap[s]=dict(n=COUNT,histories=len({r['bank'] for r in group}),
                        same_prefix=sum(r['prefix'] in {x['prefix'] for x in hist} for r in group),
                        same_user=sum(r['q']['user'] in {x['q']['user'] for x in hist} for r in group))
        if s=='long':
            old={stem(x['key']) for x in read(B/'mini-v1/longmemeval-s.json')}
            overlap[s]['retrieval_only']=sum(stem(r['q']['id']) in old for r in group)
    still={ident(r):r for r in data['items']}
    total=Counter()
    with patch.multiple(library,OUT=V),patch.object(cp,'CX',DEST):
        for b in data['banks']:
            h=cp.get_history(b);n=0;s=b['suite'];rows=[];docs=[]
            assert h['bank']==b['bank'] and s==h['suite']
            state=dict(shape=library.shape(h['docs'][0]['content']),date='')
            for i,v in enumerate(h['snapshots']):
                ref=dict(bank=b['bank'],suite=s,view=i,n=v['n'],prefix=v['prefix'])
                assert n<v['n'] and digest(h['docs'][:v['n']])==v['prefix']
                for j,d in enumerate(h['docs'][n:v['n']],n+1):
                    f=library.area(ref)/'files'/('S%05d.json'%j)
                    docs.append(filehash(f));unit=read(f);expected=[]
                    assert unit['source']==d['content'] and unit['date']==d['event_date']
                    for turn,(dt,who,body,id_) in enumerate(library.format_doc(s,d,state),1):
                        if not body.strip():continue
                        for part,txt in enumerate(library.split(body)):
                            expected.append([len(rows)+len(expected)+1,j,turn,part,dt,who,library.clean_role(who),id_,txt,library.nt(txt)])
                    assert expected==unit['lines']
                    rows.extend(map(tuple,expected))
                    total.update(files=1,lines=len(expected))
                n=v['n']
                assert views['views'][b['bank']+'/'+str(i)]==filehash(library.linkpath(ref))
                conn,m=connect(ref)
                try:
                    assert m['source_files']==docs and m['table']==digest(rows)
                    assert [tuple(x) for x in conn.execute('select * from passage order by line')]==rows
                    assert conn.execute('pragma quick_check').fetchone()[0]=='ok'
                    assert len(rows)==conn.execute('select count(*) from k').fetchone()[0]
                    assert not conn.execute('select 1 from k join passage p on k.rowid=p.line where k.body!=p.body or k.who!=p.who or k.dt!=p.dt or k.ref!=p.ref limit 1').fetchone()
                finally:conn.close()
                total.update(views=1)
                for q in v['queries']:
                    assert still.pop(s+'__'+q['id'])==dict(**ref,split='z',q=q)
    assert not still
    save(DEST/'checked.json',dict(panel=filehash(DEST/'panel.json'),index=filehash(DEST/'index.json'),overlap=overlap,totals=total))
    print('checked',total,overlap)
if __name__=='__main__':
    if sys.argv[1:]==['build']:build()
    check()
