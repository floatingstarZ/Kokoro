"""Separate event and report dates. Respect distinct statements and speakers before repeating a quote."""
from datetime import date,timedelta
from calendar import monthrange
from collections import Counter
import re
from dates import mention,day,SIGNAL
from neighborhoods import MONTHS
from retrieve import terms
MONTH=r'(?:'+'|'.join(sorted(MONTHS,key=len,reverse=True))+')'
YEAR=r'(?:1[89]|20|21)\d\d'
ISO=re.compile(r'(?<![\w.-])('+YEAR+r')([/-])(\d\d?)\2(\d\d?)(?!\w|[-/]\d)')
MDY=re.compile(r'\b('+MONTH+r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+('+YEAR+r')\b)?',re.I)
DMY=re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+('+MONTH+r')\.?\b(?:,?\s+('+YEAR+r')\b)?',re.I)
CHINESE=re.compile(r'(?<!\d)('+YEAR+r')年(\d\d?)月(\d\d?)[日号]')
CH_SHIFT={'昨天':-1,'前天':-2,'今天':0,'明天':1,'后天':2,'昨晚':-1,'今晚':0}
LAST=re.compile(r'\blast day of ('+MONTH+r')\s+('+YEAR+r')\b',re.I)
LEAP=re.compile(r'\bleap day(?: in| of)? ('+YEAR+r')\b',re.I)
def explicit(text,short=False):
    for m in ISO.finditer(text):yield int(m[1]),int(m[3]),int(m[4]),m[0]
    for m in CHINESE.finditer(text):yield int(m[1]),int(m[2]),int(m[3]),m[0]
    for rx,j,k in ((MDY,1,2),(DMY,2,1)):
        for m in rx.finditer(text):
            if m[3] or short:
                yield int(m[3]) if m[3] else None,MONTHS[m[j].lower()],int(m[k]),m[0]
    for m in LAST.finditer(text):
        a,b=int(m[2]),MONTHS[m[1].lower()]
        yield a,b,monthrange(a,b)[1],m[0]
    for m in LEAP.finditer(text):yield int(m[1]),2,29,m[0]
def references(text,base,short=False):
    for y,m,d,token in explicit(text,short):
        try:date(y or 2000,m,d)
        except ValueError:continue
        yield (y,m,d),token
    if base:
        for v,t in mention(text,base):yield (v.year,v.month,v.day),t
        for t,n in CH_SHIFT.items():
            if t in text:
                try:v=base+timedelta(days=n)
                except OverflowError:continue
                yield (v.year,v.month,v.day),t
def expand_dates(query,rows,now=None,limit=42):
    if limit<=0:return [],[]
    requested={v for v,_ in references(query,day(str(now)[:10].replace('/','-')) if now else None,True)}
    if not requested:return [],[]
    def wanted(v):return v in requested or (None,*v[1:]) in requested
    query_terms=set(terms(query,45));items=[];who_cache={}
    for i,r in rows.items():
        dt=day(r['dt']);text=r['body']
        hit=next(((v,t) for v,t in references(text,dt) if wanted(v)),None)
        same=dt is not None and wanted((dt.year,dt.month,dt.day))
        if not (hit or same):continue
        v,t=hit if hit else ((dt.year,dt.month,dt.day),'file date')
        who=(r['who'] or '').casefold()
        if who not in who_cache:
            who_cache[who]=bool(who and re.search(r'(?<!\w)'+re.escape(who)+r'(?!\w)',query,re.I))
        overlap=len(query_terms.intersection(terms(text,180)))
        score=2*int(bool(hit))+5*int(who_cache[who])+min(5,overlap)
        record=dict(line=i,base=dt.isoformat() if dt else None,date=date(*v).isoformat(),phrase=t,hedge=bool(SIGNAL.search(text)))
        items.append((-score,i,record,who,(r['dt'],who,' '.join(text.casefold().split()))))
    # Do not erase repetition. Only defer identical statements to the end of the candidate list.
    repeats=Counter();sources=Counter();queue=[]
    for score,i,record,who,key in sorted(items):
        source=(record['base'],who);queue.append((repeats[key],score+min(sources[source],4),i,record))
        repeats[key]+=1;sources[source]+=1
    chosen=sorted(queue)[:limit]
    return [entry[2] for entry in chosen],[entry[3] for entry in chosen]
