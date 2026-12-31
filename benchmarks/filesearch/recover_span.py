"""Reopen neighborhoods of legal hits if a batch of typed addresses wholly fails validation."""
import g2
from evidence import connect,table,Selection,bucket_order,compact
from directio import checked
from fsdata import digest
SOURCES=(*g2.SOURCES,'g2.py')
MODES=('active',)

def recover(row,info,live):
    tr=info['trace'];op=tr.get('open')
    if not op or op['selected'] or not op['rejected'] or not op['ranking']:return info
    db,m=connect(row)
    try:
        rows=table(db);before=tr['ids']
        p=Selection(rows,g2.CAP);p.take(before)
        # Never treat rejected numbers as trusted handles. Only actual search results qualify.
        legal=[i for i in op['ranking'] if i in p.ids]
        p.take(p.neighbors(legal,3,True))
        _,ids=p.render(set(before),bucket_order(rows))
        if not set(before)<=set(ids):return info
        src,files=checked(row,m,rows,ids)
        tr.update(ids=ids,point_sha=digest(files),file_reads=files,
                  recovered=dict(seeds=legal,added=sorted(set(ids)-set(before)),before=before))
        return dict(body=compact(src,ids,set()),trace=tr)
    finally:db.close()
def select_view(row,mode,live):return recover(row,g2.select_view(row,mode,live),live)
def answer(row,info):return g2.answer(row,info)
def prepare(row,mode,live):return answer(row,select_view(row,mode,live))
