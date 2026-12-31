"""Inputs available before asking any model. Does not depend on a corpus name, qid, date of the run, or answers."""
from collections import Counter
from math import log
import re
from retrieve import terms,connect,table
from general import profile
from bounded import WINDOW,initial

# Observable request properties. Dates alone need not require additional inference.
BROAD=re.compile(r'\b(how many|which .* first|compare|across|total|list|all|any|both|each|ever|every|order|throughout|timeline|summar\w+|what .* changes?|before|after|earliest|last|latest|most recent|between|since|why)\b',re.I)
TEMPORAL=re.compile(r'\b(?:\d{4}|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|date|weeks?|years?|months?|days?)\b',re.I)
ADVICE=re.compile(r'\b(?:help|advice|recommend\w*|sugges\w*|how (?:can|do|should|could) I|ideas?|tips)\b',re.I)

def describe(row,db,m,rows,kind):
    question=row['q']['retrieval']
    _,tr=initial(row,'fixed',False,db,m,rows,kind)
    seeds=tr.get('selection_rank',tr['ranking'])[:32]
    owner=sum(x['nt']+12 for x in rows.values() if x['role'] in ('system','user'))
    dates={x['dt'] for x in rows.values() if x['dt']}
    # Use full lexical matching on the leading original passages, avoiding a second learned ranker.
    query=set(terms(question,35))
    hits=[set(terms(rows[i]['body'],160))&query for i in seeds]
    counts=Counter(t for h in hits for t in h)
    den=max(1,len(query));n=max(1,len(seeds))
    fanout=len(set(rows[i]['f'] for i in seeds[:12]))
    return dict(shape=kind,records=len(rows),files=m['n'],dates=len(dates),archive=m['total'],
        owners=owner,words=len(query),first_size=tr['broad'],fits=tr['broad']<=WINDOW,
        interleaved=bool(tr['scoped']),fanout=fanout,hits=len(seeds),broad=bool(BROAD.search(question)),
        asks_date=bool(TEMPORAL.search(question)),advice=bool(ADVICE.search(question)),
        coverage=round(len(counts)/den,5),single=round(max(map(len,hits),default=0)/den,5),
        concentrate=round(max(counts.values(),default=0)/n,5),
        dispersed=round(len(set((rows[i]['f'],rows[i]['dt']) for i in seeds))/n,5))

def inspect(row):
    db,m=connect(row)
    try:
        rows=table(db)
        return describe(row,db,m,rows,profile(m,rows))
    finally:db.close()

def choices(v):
    """Small preregistered families for a development-only routing study."""
    large=not v['fits'] and v['shape'] not in ('examples','relations','dialogues','prose')
    searchable=large or v['interleaved'] or v['shape']=='articles'
    scattered=v['interleaved'] or v['shape']=='articles'
    missing=v['coverage']<.8 or v['single']<.45
    diffuse=v['fanout']>=5 and v['single']<.65
    return dict(
        spread=searchable and scattered,
        missing=searchable and missing,
        fanout=searchable and diffuse,
        bridge=searchable and (scattered or (v['broad'] and missing)),
        cross=searchable and (scattered or (v['broad'] and diffuse)),
        focused=searchable and (scattered and (missing or diffuse or v['broad'])),
        intent=searchable and (scattered or (v['advice'] and missing) or (v['asks_date'] and diffuse))
    )

if __name__=='__main__':
    from fsdata import cases,ident,OUT,save,digest,filehash,SRC
    records={};counts=Counter()
    for r in cases('dev'):
        z=inspect(r)
        records[ident(r)]=dict(features=z,actions=choices(z))
        counts.update(choices(z))
    save(OUT/'analysis'/'features-dev.json',dict(code=filehash(SRC/'cheap_signals.py'),rows=records,hash=digest(records)))
    print('dev',len(records),counts)
