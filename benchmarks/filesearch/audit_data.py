"""Offline snapshot integrity, prefix isolation and cross-subset overlap; no labels."""
import re
from fsdata import *
from library import area,linkpath,format_doc,shape
from retrieve import connect,table
from collections import defaultdict,Counter
def signature(s,raw):
    if s in ('long','meme','locomo','life') or (s=='mab' and raw.startswith('[{')):
        try:
            items=json.loads(raw)
            return digest([(x.get('role',x.get('speaker')),x.get('content',x.get('text'))) for x in items])
        except (ValueError,TypeError,AttributeError):pass
    return sha(raw.encode())
def norm(q):
    text=q['retrieval']
    if 'Now Answer the Question:' in text:text=text.split('Now Answer the Question:')[-1]
    return re.sub(r'\W+','',text.casefold())
def run():
    p=panel();seen=Counter();roots={};totals=Counter();docs=defaultdict(lambda:defaultdict(set));hist=defaultdict(set);queries=defaultdict(set)
    for r in p['items']:
        s=r['suite'];role=(s,r['split']);hist[role].add(r['bank']);queries[role].add(norm(r['q']))
        if s=='replay':
            assert r['q']['query'].startswith(r['q']['retrieval']+'\n\n')
    for b in p['banks']:
        h=history(b);s=h['suite']
        bank=h['bank'];state={'date':'','shape':shape(h['docs'][0]['content'])}
        paths=[];rows=[];n=0
        for no,v in enumerate(h['snapshots']):
            r=dict(bank=bank,view=no,n=v['n'],prefix=v['prefix'])
            assert v['prefix']==digest(h['docs'][:v['n']]) and n<v['n']
            for j,d in enumerate(h['docs'][n:v['n']],n+1):
                file=area(b)/'files'/(d['document_id']+'.json')
                unit=read(file);paths.append(filehash(file))
                assert unit['source']==d['content'] and unit['date']==d['event_date']
                parts=unit['lines'];assert all(i[1]==j for i in parts)
                groups=defaultdict(list)
                for z in parts:groups[z[2]].append(z)
                for i,(date,who,body,ref) in enumerate(format_doc(s,d,state),1):
                    if not body.strip():continue
                    chunks=groups[i]
                    assert ''.join(x[8] for x in chunks)==body
                    assert all(x[4]==date and x[5]==who and x[7]==ref for x in chunks)
                rows.extend(parts)
                for split in ('dev','test'):
                    if bank in hist[s,split]:docs[s,split][signature(s,d['content'])].add(bank)
            n=v['n']
            db,m=connect(r)
            try:
                dbrows=[tuple(z) for z in db.execute('select * from passage order by line')]
                assert m['table']==digest(dbrows)==digest(rows)
                assert m['source_files']==paths and m['rows']==len(rows)
                assert all(z[0]==i and z[1]<=n for i,z in enumerate(dbrows,1))
                assert db.execute('pragma quick_check').fetchone()[0]=='ok'
                assert db.execute('select count(*) from k').fetchone()[0]==len(rows)
                assert not db.execute('select 1 from k join passage p on k.rowid=p.line where k.body != p.body or k.who != p.who or k.dt!=p.dt or k.ref!=p.ref limit 1').fetchone()
                roots[bank+':'+str(no)]=filehash(linkpath(r))
                totals['snapshots']+=1
            finally:db.close()
            for q in v['queries']:
                if s=='replay':assert q['retrieval']!=q['query']
                stamp=q['meta'].get('query_timestamp')
                assert not stamp or all(not d['event_date'] or d['event_date']<=stamp for d in h['docs'][:n])
                seen[s]+=1
        assert n==len(h['docs'])
        totals.update(files=n,lines=len(rows),banks=1,tokens=sum(r[9] for r in rows))
    assert dict(seen)==TOTAL
    pairs={}
    for sd in TOTAL:
        d=(sd,'dev')
        for st in TOTAL:
            t=(st,'test')
            bs=hist[d]&hist[t];qs=queries[d]&queries[t]
            overlap=docs[d].keys()&docs[t].keys()
            if sd==st:assert not bs or sd=='mab'
            if bs or qs or overlap or sd==st:
                pairs[sd+'→'+st]=dict(banks=len(bs),normalized_questions=len(qs),same_documents=len(overlap),
                    test_banks_with_any_shared_document=len({b for k in overlap for b in docs[t][k]}))
    result=dict(totals=totals,questions=seen,overlap=pairs,index=digest(roots),records=roots,panel=p['id'])
    save(OUT/'index-audit.json',result)
    print(totals,seen,flush=True)
    for k,v in pairs.items():print(k,*v.values())
if __name__=='__main__':run()
