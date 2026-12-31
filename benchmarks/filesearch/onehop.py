"""At most one search action. Read a short seed view and enrich lexical recall only on scattered archives."""
import re,math
from collections import Counter
from bounded import (WINDOW,profile,connect,table,lookup,rank_days,expand,preview,
                     initial,seeds,format_view,checked,digest,nt,compact,mix)
from evidence import search,terms,Selection
from fsdata import sha
import bounded,matched,g2,g4
from matched import answer

SOURCES=(*matched.SOURCES,'matched.py')
MODES=('active','fixed')

def phrase_routes(q,rows,seed):
    # Use literal words in the request. Add rare combinations, exact names and a
    # pseudo-relevance-feedback route with terms recurring across top passages.
    source=terms(q,38)
    if not source:return []
    unique=set(source);freq=Counter()
    seen=[]
    for i in seed:
        tokens=set(terms(rows[i]['body'],120));seen.append(tokens);freq.update(tokens)
    rare=sorted(source,key=lambda t:(freq[t],-len(t),source.index(t)))
    salient=[w for w in rare if len(w)>=3 and not w.isnumeric()]
    names=[w for w in re.findall(r"\b[A-Z][a-z]{2,}\b",q) if w.lower() in unique]
    fragments=[v for v in re.findall(r"[“\"]([^”\"]{3,70})[”\"]",q)]
    background=[w for w,n in sorted(freq.items(),key=lambda p:(-p[1],p[0]))
                if 2<=n<max(4,len(seen)*.5) and len(w)>4 and w not in unique and w.isalpha()]
    phrases=[]
    def add(xs):
        x=' '.join(dict.fromkeys(xs)).strip()
        if x and x not in phrases:phrases.append(x)
    add(names[:4]);add(salient[:3])
    for phrase in fragments[:1]:add([phrase])
    add(source[::2][:6]);add(source[1::2][:6])
    if salient and background:add([salient[0]]+background[:3])
    if len(salient)>=2:add([salient[1]])
    return phrases[:6]

def lexical(row,db,rows,tr):
    q=row['q']['retrieval']
    seq,trace=rank_days(rows,tr['ranking'],tr['routes'],q)
    p=Selection(rows,2850);p.take(seq)
    before,seed=p.render(set())
    phrases=phrase_routes(q,rows,seed)
    more,routes=search(db,q,'both',phrases,limit=235)
    tr['ranking']=mix(tr['ranking'],more)
    tr['routes']+=routes
    tr['lexical']=dict(queries=phrases,initial_sha=sha(before.encode()),initial_tokens=nt(before),seed=trace)
    return rank_days(rows,tr['ranking'],tr['routes'],q)

def select_view(row,mode,live):
    db,m=connect(row)
    try:
        rows=table(db);kind=profile(m,rows)
        policy=g4.scope(m,rows,kind,row['q']['retrieval'])
        if policy!='scattered':return bounded.select_view(row,'fixed',False)
        if mode=='active':
            body,tr=initial(row,'active',live,db,m,rows,kind)
            assert len(tr['calls'])==1
        else:
            tr=lookup(db,m,row,'fixed','general')
            seq,dates=lexical(row,db,rows,tr)
            body,ids=preview(rows,seq,g4.CAP)
            tr.update(ids=ids,selection_rank=seq,temporal=dates,cap=WINDOW,format=kind,scoped=True,broad=nt(body))
        anchors,extra,rank=seeds(row,'fixed',False,db,rows,body,tr)
        text,ids,stars=format_view(rows,anchors,extra,rank,tr)
        src,files=checked(row,m,rows,ids)
        assert compact(src,ids,stars)==text and 0<nt(text)<=WINDOW
        first=bounded.select_view(row,'fixed',False)
        tr.update(ids=ids,point_sha=digest(files),file_reads=files,anchors=sorted(stars),
                  fixed_rule=bool(g2.CHANGE.search(first['body'])),address_action=False)
        return dict(body=compact(src,ids,stars),trace=tr)
    finally:db.close()

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
