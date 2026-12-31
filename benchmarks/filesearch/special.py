"""Suite-specific composite chosen on the 189 development samples. No score access."""
import s2,s3,s7
from evidence import connect
from longread import route
SOURCES=tuple(sorted(set((*s7.SOURCES,'s7.py'))))
MODES=('active',)

def component(row):
    if row['suite'] in ('long','locomo'):
        return s2
    if row['suite']=='mab':
        db,meta=connect(row)
        try:
            if route(meta,row['q']['retrieval'])=='ties':
                return s7
        finally:db.close()
    return s3

def prepare(row,mode,live):
    return component(row).prepare(row,mode,live)
