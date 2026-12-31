"""Post-hoc diagnostic proposed by the failure reviewer. Keep the original rule family fixed."""
from retrieve import connect,table
from general import profile
from bounded import initial
def signature(row):
    db,m=connect(row)
    try:
        rows=table(db)
        kind=profile(m,rows)
        _,tr=initial(row,'fixed',False,db,m,rows,kind)
        roles=tuple(rows[i]['role'] for i in tr['ranking'][:3])
        return roles
    finally:db.close()
def trigger(features,roles):
    if features['shape'] not in ('conversation','profile') or features['interleaved'] or features['fits']:return False
    return roles==('assistant',)*3

if __name__=='__main__':
    from pick import book
    from fsdata import *
    features=book();data={}
    for r in cases('dev'):
        k=ident(r);s=signature(r)
        data[k]=dict(top=s,activate=trigger(features[k],s))
    out=OUT/'analysis'/'roles-dev.json'
    save(out,dict(rows=data,digest=digest(data),code=filehash(SRC/'role_signal.py')))
    print('role signal',sum(d['activate'] for d in data.values()))
