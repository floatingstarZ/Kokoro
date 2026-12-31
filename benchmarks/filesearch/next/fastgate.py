"""Equivalent compact switch. Read structural statistics only, before running the chosen search."""
import flex,flexfixed,g4
from retrieve import connect
MODES=('fixed','active')

def route_inputs(shape,roles,budget):
    # Per-role number of rows and sum of the original per-line token counts.
    n=sum(count for count,_ in roles.values())
    total=sum(nt for _,nt in roles.values())
    users,cost=roles.get('user',(0,0))
    if shape!='plain':kind=shape
    elif users and 'system' in roles:kind='profile'
    elif users:kind='stream' if n>2500 else 'conversation'
    elif 'speaker' in roles:kind='stream' if 'assistant' in roles else 'named'
    else:kind='prose'
    scoped=(kind in ('stream','named') and total+12*n>budget) or (kind=='conversation' and cost+17*users>.65*budget)
    return dict(interleaved=scoped,archive=total,records=n)

def inspect(row):
    db,m=connect(row)
    try:
        roles={k:(count,tokens) for k,count,tokens in db.execute('select role,count(*),sum(nt) from passage group by role')}
        values=route_inputs(m['shape'],roles,g4.CAP)
        assert (values['archive'],values['records'])==(m['total'],m['rows'])
        return values
    finally:db.close()

def prepare(row,mode,live):
    assert mode in MODES
    policy=flex if mode=='active' else flexfixed
    features=inspect(row)
    path=policy.choose(features)
    method,branch=policy.PATHS[path]
    info=method.select_view(row,branch,live)
    assert 'gate' not in info['trace']
    info['trace']['gate']=dict(path=path,features=features)
    return policy.answer(row,info)
