"""Validate the second panel and quantify re-use from the main panel without opening any answer files."""
from collections import defaultdict,Counter
from fsdata import *
from confirm_panel import CX,confirm,get_history
from audit_data import signature,norm
from library import area,linkpath,format_doc,shape
from retrieve import connect

def inspect():
    p=confirm()
    assert p['policy']==filehash(SRC/'CONFIRM.md')
    prior=panel();stats=Counter();roots={}
    partitions=defaultdict(set);questions=defaultdict(set)
    owner=defaultdict(set);shared=defaultdict(lambda:defaultdict(set));whole=defaultdict(set)
    for rec in prior['items']+p['items']:
        partitions[rec['bank']].add(rec['split'])
        questions[rec['suite'],rec['split']].add(norm(rec['q']))
        owner[rec['suite'],rec['split']].add(rec['q']['user'])
    expected={ident(r):r for r in p['items']}
    assert len(expected)==300
    for b in prior['banks']+p['banks']:
        bank=b['bank'];s=b['suite'];extra=partitions[bank]=={'confirm'}
        h=get_history(b) if extra else history(b)
        assert h['suite']==s and h['bank']==bank
        fingerprint=[]
        for doc in h['docs']:
            sig=signature(s,doc['content']);fingerprint.append(sig)
            for part in partitions[bank]:shared[s,part][sig].add(bank)
        for part in partitions[bank]:whole[s,part].add(digest(fingerprint))
        if not extra:continue
        rows=[];paths=[];n=0
        fmt=dict(shape=shape(h['docs'][0]['content']),date='')
        for v,version in enumerate(h['snapshots']):
            assert n<version['n'] and digest(h['docs'][:version['n']])==version['prefix']
            for j,d in enumerate(h['docs'][n:version['n']],n+1):
                path=area(b)/'files'/(d['document_id']+'.json')
                block=read(path);assert (block['source'],block['date'])==(d['content'],d['event_date'])
                groups=defaultdict(list)
                for r in block['lines']:
                    assert r[1]==j and r[0]==len(rows)+1
                    groups[r[2]].append(r);rows.append(r)
                for i,(dt,who,text,ref) in enumerate(format_doc(s,d,fmt),1):
                    if not text.strip():continue
                    items=groups.pop(i)
                    assert ''.join(x[8] for x in items)==text and all((x[4],x[5],x[7])==(dt,who,ref) for x in items)
                assert not groups;paths.append(filehash(path))
            n=version['n'];ref=dict(bank=bank,view=v,n=n,prefix=version['prefix'])
            db,m=connect(ref)
            try:
                assert m['source_files']==paths and m['rows']==len(rows)
                assert digest(rows)==m['table']==digest([tuple(x) for x in db.execute('select * from passage order by line')])
                assert db.execute('pragma quick_check').fetchone()[0]=='ok'
                assert db.execute('select count(*) from k').fetchone()[0]==len(rows)
                assert not db.execute('select 1 from k join passage p on k.rowid=p.line where k.body != p.body or k.who != p.who or k.dt!=p.dt or k.ref!=p.ref limit 1').fetchone()
                roots[bank+':'+str(v)]=filehash(linkpath(ref))
            finally:db.close()
            for q in version['queries']:
                r=expected.pop(s+'__'+q['id'])
                assert r==dict(suite=s,q=q,split='confirm',**ref)
                ts=q['meta'].get('query_timestamp')
                assert not ts or all(not d['event_date'] or d['event_date']<=ts for d in h['docs'][:n])
                if s=='replay':assert q['query'].startswith(q['retrieval']+'\n\n')
            stats['snapshots']+=1
        assert n==len(h['docs']);stats.update(banks=1,files=n,lines=len(rows),tokens=sum(r[9] for r in rows))
    assert not expected
    overlap={}
    for s in TOTAL:
        for part in ('dev','test'):
            a=s,'confirm';b=s,part
            dup=shared[a].keys()&shared[b].keys()
            x=dict(normalized_questions=len(questions[a]&questions[b]),users=len(owner[a]&owner[b]),
                   exact_histories=len(whole[a]&whole[b]),documents=len(dup),
                   histories_sharing_document=len({k for z in dup for k in shared[a][z]}))
            overlap[s+'/'+part]=x
            if s in CORE and part=='dev':assert not x['users'] and not x['normalized_questions']
            print(s,part,*x.values())
    result=dict(panel=p['id'],totals=stats,overlap=overlap,records=roots,index=digest(roots))
    save(CX/'index-audit.json',result);print(stamp(),stats)
if __name__=='__main__':inspect()
