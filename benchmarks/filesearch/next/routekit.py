"""Deployment surface. Only the query, current file table and observed lexical rank enter routing."""
import re
from collections import Counter
from retrieve import connect,table,terms,search
from general import profile
from catalogue import signals
from neighborhoods import intervals
import wide2,g2,onehop,bounded,matched,catalogue
from fsdata import digest
ACTIONS=dict(W2=(wide2,'fixed'),GF2=(g2,'fixed'),Q8=(onehop,'active'),F8=(bounded,'fixed'),
             Index=(catalogue,'program'),Ask=(catalogue,'seek'),Gate=(catalogue,'adapt'),AM8=(matched,'active'))
TESTS=('fits','pressure','dispersed','weak','broad','reply','date','diffuse','scarce','dense')
def observe(q,rows,m,rank):
    feats=signals(q,rows,m,rank)
    keywords=set(terms(q,42));top=rank[:18]
    matched=Counter(t for i in top for t in set(terms(rows[i]['body'],140)) & keywords)
    date=bool(intervals(q) or re.search(r'\b(?:ago|yesterday|tomorrow|today|days?|weeks?|months?|years?|when|before|after|latest|first|last|since)\b',q,re.I))
    # All numeric cutoffs correspond to file capacity or the observed density of actual matches.
    bits=dict(fits=m['total']+26*len(rows)<=47000,pressure=feats['projection']>12288,
              dispersed=feats['dispersed'],weak=feats['weak'],broad=feats['broad'],
              reply=feats['requires_reply'],date=date,diffuse=feats['fanout']>=5,
              scarce=2*len(matched)<len(keywords) or (bool(matched) and min(matched.values())<2),
              dense=sum(x['nt'] for x in rows.values())>=100*len(rows))
    assert tuple(bits)==TESTS and all(type(x)==bool for x in bits.values())
    return bits
def measure(r):
    q=r['q']['retrieval'];db,m=connect(r)
    try:
        rows=table(db)
        rank,_=search(db,q,'both',[])
        return observe(q,rows,m,rank)
    finally:db.close()
def evaluate(bits,conditions):
    return all((not bits[t[1:]]) if t.startswith('!') else bits[t] for t in conditions)
def decide(bits,program):
    assert sorted(bits)==sorted(TESTS)
    # Most recently accepted change overrides earlier decisions.
    for cond,route in reversed(program):
        if evaluate(bits,cond):return route
    return 'W2'
def apply(row,program,live):
    bits=measure(row);route=decide(bits,program)
    method,mode=ACTIONS[route]
    info,msg,schema=method.prepare(row,mode,live)
    info['trace']['routing']=dict(features=bits,action=route,rules=digest(program))
    return info,msg,schema
