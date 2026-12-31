"""One immutable lookup per question, two Reader views. No live execution in this experiment."""
from contextlib import closing

import catalogue as old
from day_reuse import compute, merge, clone
from evidence import compact, mix
from ledger2 import digest,sha
from library import nt
from retrieve import connect,table


def _pack(rows,query,kind,features,calendar,dates,tr,seed,periods,active):
    if features['dispersed'] or features['requires_reply']:
        order=mix(seed[:150],old.rerank.rank(query,rows,seed,192))
    else:
        order=seed
    text,ids,stars,proof,cap=old.choose(rows,query,features,seed,order,dates)
    assert len(ids)==len(set(ids)) and 0<nt(text)<=cap and len(tr['calls'])==int(active)
    tr.update(cap=cap,format=kind,ids=ids,stars=sorted(stars),proof=proof,calendar=calendar,
              features=features,periods=periods,first_rank=seed,selected_rank=order,action=active)
    return dict(body=text,trace=tr)


def _verify(source,metadata,records,packets,reader):
    union=sorted({i for p in packets for i in p['trace']['ids']})
    raw,all_hashes=reader(source,metadata,records,union)
    assert set(raw)==set(union)
    for packet in packets:
        trace=packet['trace']
        ids=trace['ids']
        assert compact(raw,ids,set(trace['stars']))==packet['body']
        files=sorted({raw[i]['f'] for i in ids})
        proof={f'S{i:05d}.json':all_hashes[f'S{i:05d}.json'] for i in files}
        trace.update(file_reads=proof,point_sha=digest(proof))


def _requests(row,first,final):
    _,msg,schema=old.g2.answer(row,first)
    assert msg.count(first['body'])==1
    signature=sha(msg.replace(first['body'],'<evidence>').encode())
    first['trace']['prompt_sha']=signature
    final['trace']['prompt_sha']=signature
    return (first,msg,schema),(final,msg.replace(first['body'],final['body']),schema)


def windows(row):
    """Rebuild Index and Ask on the same authorized, fixed prefix. A missing RPC raises immediately."""
    db,metadata=connect(row)
    with closing(db):
        records=table(db)
        kind=old.profile(metadata,records)
        if metadata['shape']!='plain' or kind=='prose':
            common=old.wide2.select_view(row,'fixed',False)
            return _requests(row,common,common)
        query=row['q']['retrieval']
        tr=old.lookup(db,metadata,row,'fixed','general')
        features=old.signals(query,records,metadata,tr['ranking'])
        dates,calendar=old.expand_dates(query,records,row['q']['meta'].get('query_timestamp'))
        if features['dispersed']:
            stats=compute(records,query)
            seed,periods=merge(stats,tr['ranking'],tr['routes'])
        else:
            seed,periods=tr['ranking'],{}
        args=(records,query,kind,features,calendar,dates)
        fixed=_pack(*args,tr,seed,periods,False)
        packets=[fixed]
        if features['dispersed']:
            # expand appends to calls and routes. Isolate those lists before either mutation.
            action={k:tr[k] for k in ('preview','first','follow','ranking')}
            action.update(calls=[],routes=list(tr['routes']))
            def combine(book,ranking,routes,q):
                assert book is records and q==query
                if ranking is tr['ranking'] and len(routes)==len(tr['routes']):
                    return seed,periods
                return merge(stats,ranking,routes)
            expand=clone(old.expand,rank_days=combine)
            more,days=expand(row,db,records,action,False)
            packets.append(_pack(*args,action,more,days,True))
        _verify(row,metadata,records,packets,old.checked)
        return _requests(row,packets[0],packets[-1])
