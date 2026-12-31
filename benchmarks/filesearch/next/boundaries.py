"""Verify new data, immutable indexes and overlap using only public text and identifiers."""
from fsdata import *
from reserve import base,V,N,load,cp
import library
from retrieve import connect
from audit_data import norm,signature
from unittest.mock import patch
def verify(split):
    dest=base(split); p=load(split)
    index=read(dest/'index.json')
    assert index['compiler']==filehash(SRC/'library.py') and index['panel']==p['id']
    for f,h in p['selection'].items():assert filehash(dest/f)==h
    for s,d in p['sources'].items():assert filehash(dest/'private'/(s+'.json'))==d
    prior=panel()['items']+cp.confirm()['items']+([] if split=='y' else load('y')['items'])
    assert p['prior']==digest(prior)
    assert set(map(ident,prior)).isdisjoint(map(ident,p['items']))
    data={ident(r):r for r in p['items']}; totals=Counter();views={}
    overlap={}
    for s in p['counts']:
        v=[r for r in p['items'] if r['suite']==s]
        users={r['q']['user'] for r in v};wording={norm(r['q']) for r in v}
        old=[r for r in prior if r['suite']==s]
        prev=users.intersection(r['q']['user'] for r in old)
        dev=users.intersection(r['q']['user'] for r in old if r['split']=='dev')
        copies=wording.intersection(norm(r['q']) for r in old)
        overlap[s]=dict(n=len(v),histories=len({r['bank'] for r in v}),shared_users=len(prev),dev_shared_users=len(dev),
                        n_repeated_query=sum(norm(r['q']) in copies for r in v),n_same_prefix=sum(r['prefix'] in {a['prefix'] for a in old} for r in v))
        if s in CORE:assert not copies and not dev and len(wording)==len(v)
        if s=='long':
            calibrated={x['key'].removesuffix('_abs') for x in read(B/'mini-v1/longmemeval-s.json')}
            overlap[s]['retrieval_only']=sum(r['q']['id'].removesuffix('_abs') in calibrated for r in v)
        if s=='meme':
            oldepisodes=set(read(LOCK)['meme']['episodes'])|set(read(OUT/'confirmation/selection/meme.json')['episodes'])|{z['episode'] for z in cp.audit_items()}
            assert oldepisodes.isdisjoint(read(dest/'selection/meme.json')['episodes'])
    with patch.object(library,'OUT',V),patch.object(cp,'CX',dest):
        for b in p['banks']:
            h=cp.get_history(b);bank=b['bank'];s=b['suite']
            assert (h['bank'],h['suite'])==(bank,s)
            rows=[];paths=[];n=0
            state=dict(shape=library.shape(h['docs'][0]['content']),date='')
            for i,v in enumerate(h['snapshots']):
                assert n<v['n'] and digest(h['docs'][:v['n']])==v['prefix']
                for j,d in enumerate(h['docs'][n:v['n']],n+1):
                    f=library.area(b)/'files'/('S%05d.json'%j)
                    unit=read(f);paths.append(filehash(f))
                    assert unit['source']==d['content'] and unit['date']==d['event_date']
                    parts=defaultdict(list)
                    for r in unit['lines']:
                        assert r[0]==len(rows)+1 and r[1]==j
                        rows.append(r);parts[r[2]].append(r)
                    for turn,(dt,who,body,ref) in enumerate(library.format_doc(s,d,state),1):
                        if not body.strip():continue
                        seq=parts.pop(turn)
                        assert ''.join(z[8] for z in seq)==body and all((z[4],z[5],z[7])==(dt,who,ref) for z in seq)
                    assert not parts
                n=v['n'];ref=dict(bank=bank,view=i,prefix=v['prefix'],n=n)
                views[bank+'/'+str(i)]=filehash(library.linkpath(ref))
                db,m=connect(ref)
                try:
                    assert m['table']==digest(rows)==digest([tuple(x) for x in db.execute('select * from passage order by line')])
                    assert db.execute('pragma quick_check').fetchone()[0]=='ok'
                    assert m['source_files']==paths and len(rows)==m['rows']==db.execute('select count(*) from k').fetchone()[0]
                    assert not db.execute('select 1 from k join passage p on k.rowid=p.line where k.body!=p.body or k.who!=p.who or k.dt!=p.dt or k.ref!=p.ref limit 1').fetchone()
                finally:db.close()
                for q in v['queries']:
                    r=data.pop(s+'__'+q['id'])
                    assert r==dict(**ref,suite=s,q=q,split=split)
                    ts=q['meta'].get('query_timestamp')
                    if ts:assert all(not d['event_date'] or d['event_date']<=ts for d in h['docs'][:n])
                    if s=='replay':assert q['query'].startswith(q['retrieval']+'\n\n')
            assert n==len(h['docs']);totals.update(files=n,passages=len(rows),views=len(h['snapshots']))
    assert not data and views==index['views']
    proof=dict(overlap=overlap,totals=totals,panel=filehash(dest/'panel.json'),index=filehash(dest/'index.json'),
               checks={x:filehash(N/x) for x in ('reserve_mab.py','reserve.py','boundaries.py','PLAN.md')})
    save(dest/'checked.json',proof)
    print(split,digest(proof),totals,overlap,flush=True)
if __name__=='__main__':
    for s in ('y','k'):verify(s)
