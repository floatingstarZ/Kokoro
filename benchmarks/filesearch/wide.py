"""Factorial control. Keep the full initial preview, no learned OPEN or selection."""
from general import profile,first_pass,connect,table,nt,CAP
from general import answer as answer
from fsdata import digest
from directio import checked
from evidence import compact
from openfiles import number_facts
from general import SOURCES as BASE
SOURCES=(*BASE,'general.py','directio.py')
MODES=('fixed','active')
def select_view(row,mode,live):
    db,m=connect(row)
    try:
        rows=table(db);kind=profile(m,rows)
        dense=kind in ('stream','articles','prose','dialogues','examples','relations')
        text,tr=first_pass(row,mode if dense else 'fixed',live,db,m,rows,kind)
        ids=tr['ids']
        if not ids:
            from evidence import Selection
            p=Selection(rows,CAP);p.take(rows);text,ids=p.render(set())
            tr['ids']=ids
        # Verify the actual raw-file address map in addition to checking the side index.
        src,receipt=checked(row,m,rows,ids)
        assert src.keys()==set(ids) and 0<nt(text)<=CAP
        tr.update(file_reads=receipt,point_sha=digest(receipt),explicit_planner=bool(dense and mode=='active'))
        return dict(body=text,trace=tr)
    finally:db.close()
def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
