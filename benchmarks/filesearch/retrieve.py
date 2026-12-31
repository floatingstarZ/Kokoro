"""Scoped lexical search and interval reads backed only by the as-of file prefix."""
import math, re, sys, time, sqlite3
from collections import defaultdict
from library import TOK, nt, area, linkpath
from fsdata import *
STOP=set("a an am are at be been but by can could did do does for from had has have how i if in into is it its me my of on or our should that the their them there these they this to was we were what when where which who why will with would you your and as about these should s t ll m d re ve some any also like used need just really wanted tell recommended give mentioned information tell answer question now based".split())
def terms(q,cap=28):
    raw=list(dict.fromkeys(x.lower() for x in re.findall(r"[^\W_]+",q)))
    return ([x for x in raw if x not in STOP] or raw)[:cap]
def split_queries(q):
    return [t.strip() for t in q.split('|') if t.strip() not in ('-','')][:8]
def connect(row):
    meta=read(linkpath(row))
    assert (row['n'],row['prefix'])==(meta['n'],meta['prefix'])
    p=linkpath(row).with_suffix('.sqlite')
    assert filehash(p)==meta['db']
    db=sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)
    db.row_factory=sqlite3.Row
    return db,meta
def search(db,query,scope,extra,limit=160):
    # Fuse a raw-question channel, several independently ranked keyword sets and a scoped channel.
    score=defaultdict(float);route=[]
    for i,term in enumerate([query,*extra]):
        address=re.fullmatch(r'@(\d+)',term)
        if address:
            line=int(address[1])
            if db.execute('select 1 from passage where line=?',(line,)).fetchone():
                score[line]+=4;route.append([term,'read',[line]])
            continue
        words=terms(term)
        if not words:continue
        clause=' OR '.join('"'+x+'"' for x in words)
        for filter_by in (['both',scope] if scope in ('user','assistant') else ['both']):
            sql='select k.rowid,bm25(k,1.0,0.05,0.35,0.12) score from k '
            if filter_by!='both': sql+='join passage p on k.rowid=p.line '
            sql+='where k match ?'
            arg=[clause]
            if filter_by!='both':
                sql+=' and p.role=?';arg.append(filter_by)
            rows=list(db.execute(sql+' order by score,k.rowid limit ?',arg+[limit]))
            route.append([term,filter_by,[r[0] for r in rows]])
            if not rows:continue
            weight=1.2 if i==0 else 1.0
            peak=min(rows[0][1],-1e-9)
            for j,r in enumerate(rows):
                score[r[0]]+=weight*(0.65/(1+j/8)+0.35*r[1]/peak)/(1+j/45)
    return sorted(score,key=lambda i:(-score[i],i)),route
def render(r):
    ref=r['ref']
    rid='@'+str(r['line'])
    tag=f"{rid} {r['dt']} {r['who']}"+(' '+ref if ref else '')
    return tag.rstrip()+' | '+r['body'].strip()
def table(db):
    return {r['line']:r for r in db.execute('select * from passage order by line')}
def head(db,ids,cap=3700):
    lines=[];used=0
    for i in ids[:48]:
        r=db.execute('select * from passage where line=?',(i,)).fetchone()
        line=render(r)
        if used+nt(line)>cap:break
        used+=nt(line)+1;lines.append(line)
    return '\n'.join(lines)
def pack(db,meta,ranking,query,mode,scope,s,style='specific',revision=1,budget=None):
    rows=table(db); n=len(rows)
    # Interleave exact hits, neighbors, authored turns and a systematic sample in a capped buffer.
    focus=set(ranking[:12]); picked=set(); cost=0
    if mode=='skip':return '',[],0
    if budget is None:
        if style=='specific':
            budget={'long':29500,'locomo':43500,'replay':40960,'beam':43500,'life':30000,'meme':44500,'mab':41000}[s]
        else:budget=40000
    if meta['shape']=='examples':budget=min(budget,14500)
    if meta['shape']=='relations':budget=min(budget,16000)
    def take(pool,bound):
        nonlocal cost
        for key in pool:
            if cost>bound-25:return
            if key in picked or key not in rows:continue
            r=rows[key]
            sz=nt(render(r))+10
            if cost+sz<=bound:
                cost+=sz;picked.add(key)
    def near(pool,width,strict=True):
        for i in pool:
            for off in range(1,width+1):
                for j in (i+off,i-off):
                    if j in rows and (not strict or rows[i]['f']==rows[j]['f']):yield j
    broad=mode in ('timeline','browse')
    if sum(v['nt']+26 for v in rows.values())<=budget:
        take(rows,budget)
    else:
        take(ranking[:35],budget*.27)
        if meta['shape']=='examples':
            take(ranking,budget)
        else:
            take(near(ranking[:18],2,False),budget*.42)
        if scope!='assistant' and not meta['shape']=='examples':
            users=[i for i,r in rows.items() if r['role'] in ('user','system') and r['nt']<420]
            take(sorted(users,key=lambda i:(rows[i]['nt']>=180, i)),budget*(.76 if broad else .67))
        if mode=='browse' or (broad and meta['shape']=='plain' and n>1700):
            stride=max(1,n//130)
            take(range(1,n+1,stride),budget*.85)
            take(range(n,0,-1),budget*.9)
        take(ranking[:130],budget*.9)
        take(near(ranking[:45],4,False),budget)
        take(ranking,budget)
        if mode=='browse':
            take(range(n,0,-1),budget)
    ids=sorted(picked,key=lambda i:(rows[i]['dt'],i) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',rows[i]['dt']) else ('',i))
    # Date order for civil dates, archive order for named-month or undated records.
    def present():
        lines=[];prev=None
        for i in ids:
            r=rows[i]
            if r['f']!=prev:
                prev=r['f']; lines.append(f"\n[file S{prev:05d}]")
            lines.append(('* ' if i in focus else '')+render(r))
        return '\n'.join(lines).strip()
    result=present()
    while nt(result)>budget and ids:
        ids.pop();result=present()
    return result,ids,nt(result)
