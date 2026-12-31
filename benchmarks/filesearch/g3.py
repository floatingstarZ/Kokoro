"""Test explicit evidence citations and preservation of qualifiers across archive structures."""
import g2
from g2 import answer,profile,first_pass,connect,table,CAP,nt,Selection,KEEP,CHANGE,LIST,bucket_order
from evidence import mix,compact
from openfiles import contiguous
from directio import checked
from fsdata import digest
from citations import extract,make_header
SOURCES=(*g2.SOURCES,'g2.py','citations.py')
MODES=('active','fixed')
def select_view(row,mode,live):
    if mode=='fixed':return g2.select_view(row,mode,live)
    db,m=connect(row)
    try:
        rows=table(db);kind=profile(m,rows);q=row['q']['retrieval']
        if kind not in ('profile','stream','conversation','named'):
            return g2.select_view(row,mode,live)
        broad,tr=first_pass(row,'active' if kind=='stream' else 'fixed',live,db,m,rows,kind)
        old=tr['ids'];rank=tr['ranking']
        chosen,more,verified=extract(row,broad,tr,db,rows,live)
        # Check selected addresses before retrieving any neighboring passages.
        p=Selection(rows,CAP-4150);p.take(chosen);p.take(contiguous(rows,chosen),.46)
        p.take(more[:22],.55)
        p.take(p.neighbors(chosen,2,kind!='stream'),.64)
        if kind=='stream':
            p.take(mix(tr['selection_rank'][:58],rank[:48]),.8)
            p.take(p.neighbors(chosen+more[:8],5),.88)
            p.take(p.neighbors(rank[:18],2))
        elif kind=='profile':
            p.take(i for i in rank[:60] if rows[i]['role'] in ('system','user'))
            if not chosen:p.take(old)
        elif kind=='named':
            p.take(old)
        else:
            p.take(i for i in rows if rows[i]['role']=='user' and (KEEP.search(rows[i]['body']) or CHANGE.search(rows[i]['body'])))
            p.take(i for i in rank[:38] if rows[i]['role']=='user')
            if LIST.search(q) or len(chosen)<2:
                p.take(i for i in rows if rows[i]['role']=='user')
        if not p.ids:p.take(rank)
        if not p.ids:p.take(old)
        picked=set(chosen);body,ids=p.render(picked,bucket_order(rows))
        src,receipt=checked(row,m,rows,ids)
        assert compact(src,ids,picked)==body
        header=make_header(src,verified,ids)
        text=(header+'\n\n' if header else '')+compact(src,ids,picked)
        tr.update(ids=ids,register_sha=digest(header),register_tokens=nt(header),file_reads=receipt,
                  point_sha=digest(receipt),explicit_planner=bool(kind=='stream'))
        assert ids and 0<nt(text)<=CAP
        return dict(body=text,trace=tr)
    finally:db.close()
def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
