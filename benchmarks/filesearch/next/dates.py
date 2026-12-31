"""Event-date access paths for time-stamped files. No facts are promoted or overwritten."""
from __future__ import annotations
from datetime import date,timedelta
from functools import lru_cache
from collections import defaultdict
import re
from citations import date_info
from neighborhoods import intervals
from retrieve import terms
DAY=re.compile(r'\b(?:the day (?:before yesterday|after tomorrow)|yesterday|today|tomorrow|last night|tonight|(?:[1-9][0-9]?|one|two|three|four|five|six|seven|a) (?:days?|weeks?) ago)\b',re.I)
OFFSETS={'the day before yesterday':-2,'the day after tomorrow':2,'yesterday':-1,'last night':-1,'today':0,'tonight':0,'tomorrow':1}
WORDS={'a':1,**{w:i+1 for i,w in enumerate('one two three four five six seven'.split())}}
SIGNAL=re.compile(r'\b(?:may|might|would|will|should|if|plan\w*|hop\w*|propos\w*|cancel\w*|wish\w*|not|never)\b',re.I)
@lru_cache(maxsize=16384)
def day(s):
    if not s:return None
    if re.fullmatch(r'\d{4}-\d\d-\d\d',s):
        try:return date.fromisoformat(s)
        except ValueError:return None
    return date_info(s)
def mention(text,base):
    if not base:return
    for m in DAY.finditer(text):
        tag=m[0].lower()
        if tag in OFFSETS:n=OFFSETS[tag]
        else:
            k,unit,_=tag.split()
            n=-(int(k) if k.isdigit() else WORDS[k])*(7 if unit.startswith('week') else 1)
        try:yield base+timedelta(days=n),tag
        except OverflowError:continue
def expand_dates(query,rows,now=None,limit=42):
    """Return addresses, not assertions. Planned/denied statements remain marked candidates."""
    wants={(y,m,d) for y,m,d in intervals(query) if d and 1<=m<=12 and 1<=d<=31}
    if now:
        for val,_ in mention(query,day(str(now)[:10])):
            wants.add((val.year,val.month,val.day))
    if not wants:return [],[]
    focus=set(terms(query,45));items=[]
    def wanted(v):
        return v is not None and ((v.year,v.month,v.day) in wants or (None,v.month,v.day) in wants)
    for i,r in rows.items():
        dt=day(r['dt'])
        if not dt:continue
        text=r['body']
        # The document date belongs only to this record. Relative terms never bind to the request date.
        hits=[(v,tag) for v,tag in mention(text,dt) if wanted(v)]
        same=wanted(dt)
        if not hits and not same:continue
        hit=hits[0] if hits else (dt,'file date')
        who=r['who'] or ''
        overlap=len(focus.intersection(terms(text,180)))
        score=4*int(bool(hits))+3*int(bool(who and re.search(r'(?<!\w)'+re.escape(who)+r'(?!\w)',query,re.I)))+min(4,overlap)
        item=dict(line=i,base=dt.isoformat(),date=hit[0].isoformat(),phrase=hit[1],hedge=bool(SIGNAL.search(text)))
        items.append((-score,i,item))
    picked=sorted(items)[:limit]
    return [i for _,i,z in picked],[z for _,i,z in picked]
