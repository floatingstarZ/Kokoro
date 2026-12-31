"""One file policy, three final window seeds, same answer cap (8,192 cl100k tokens).
In the rank arm the model can still search, but its OPEN addresses do not enter the packer.
"""
import g2,g4,reading,openfiles
from general import profile,connect,table,first_pass,nt
from evidence import lookup,Selection
from evidence import compact,mix,bucket_order
from neighborhoods import expand,rank_days,preview,reopen
from taskio import user_task
from directio import checked
from fsdata import digest
SOURCES=(*g4.SOURCES,'g4.py','reading.py')
MODES=('active','rank','fixed')
WINDOW=8192
PLAIN=('prose','relations','examples','dialogues')

def initial(row,mode,live,db,m,rows,k):
    q=row['q']['retrieval']
    scoped=g4.scope(m,rows,k,q)=='scattered'
    if scoped:
        tr=lookup(db,m,row,'fixed','general')
        if mode!='fixed':seq,dates=expand(row,db,rows,tr,live)
        else:seq,dates=rank_days(rows,tr['ranking'],tr['routes'],q)
        text,ids=preview(rows,seq,g4.CAP)
        tr.update(ids=ids,selection_rank=seq,temporal=dates)
    else:
        op='active' if k=='articles' and mode!='fixed' else 'fixed'
        text,tr=first_pass(row,op,live,db,m,rows,k)
        if not tr['ids']:
            p=Selection(rows,g4.CAP);p.take(rows)
            text,tr['ids']=p.render(set(),bucket_order(rows))
    tr.update(cap=WINDOW,format=k,scoped=scoped,broad=nt(text))
    return text,tr

def seeds(row,mode,live,db,rows,body,tr):
    k=tr['format'];scoped=tr['scoped']
    if mode!='fixed' and k not in PLAIN and tr['broad']>WINDOW:
        if scoped:chosen,extra=reopen(row,db,rows,body,tr,live)
        else:chosen,extra=openfiles.focus(row,body,tr,db,rows,live,g2.SEEK)
    else:chosen=[];extra=[]
    # Both arms keep the same supplemental queries and ranks, even with no valid OPEN.
    pool=tr.get('selection_rank',tr['ranking'])
    allowed=set(tr['ids'])
    rank=mix(pool,extra)
    pick=[i for i in rank if i in allowed][:14]
    if not pick:pick=tr['ids'][:14]
    return (chosen if mode=='active' and chosen else pick),extra,rank

def fill(rows,text,ids,stars,candidates):
    # Use exact token count for the last few whole passages. Adjacent turns often
    # share a header, which makes the fast first pass intentionally conservative.
    used=set(ids);n=nt(text);order=bucket_order(rows)
    remaining=[i for i in dict.fromkeys(candidates) if i not in used]
    while n < WINDOW-24 and remaining:
        group=[];estimated=0
        for i in remaining:
            if rows[i]['nt']+7+estimated<=WINDOW-n:
                group.append(i);estimated+=rows[i]['nt']+13
            if estimated+25>WINDOW-n:break
        if not group:break
        # Keep entire records. An overflowing record is never silently truncated.
        while group:
            proposal=sorted(used.union(group),key=order)
            candidate=compact(rows,proposal,stars)
            count=nt(candidate)
            if count<=WINDOW:
                text,ids,n=candidate,proposal,count
                used.update(group)
                break
            group.pop()
        if not group:break
        remaining=[i for i in remaining if i not in used]
    return text,ids,stars

def format_view(rows,anchors,extra,rank,tr):
    ids=tr['ids'];k=tr['format']
    # Extended source passages are not cut mid-sentence or padded to an exact token count.
    p=Selection(rows,WINDOW)
    if tr['broad']<=WINDOW:
        focus=set(tr['ranking'][:15])
        text=compact(rows,ids,focus)
        if nt(text)<=WINDOW:return text,ids,focus
    if k in PLAIN:
        # For a book maintain the beginning, end and interleaved coverage, with keyword matches too.
        if k=='prose':
            p.take(ids[:4]+ids[-4:],.27);p.take(rank,.45)
            n=max(2,(WINDOW-p.cost)//max(30,sum(rows[i]['nt'] for i in ids)//max(1,len(ids))))
            p.take(ids[::max(1,len(ids)//n)])
        else:p.take(rank)
        p.take(ids)
    else:
        p.take(anchors,.55)
        p.take(openfiles.contiguous(rows,anchors),.62)
        if tr['scoped'] or k=='articles':
            p.take(extra,.68);p.take(p.neighbors(anchors,3,k!='articles'),.8)
            p.take(p.neighbors(extra[:22],2,True),.9)
        elif k=='named':
            p.take(p.neighbors(anchors,2,True),.8);p.take(extra,.9)
        else:
            authors=[i for i,z in rows.items() if z['role'] in ('system','user')]
            rules=[i for i in authors if g2.CHANGE.search(rows[i]['body']) or g2.KEEP.search(rows[i]['body'])]
            p.take(rules,.72)
            p.take(extra,.79)
            p.take((i for i in rank if rows[i]['role'] in ('user','system')),.89)
            p.take(p.neighbors(anchors,1,True),.94)
        p.take(rank,.96)
        if not tr['scoped'] and k in ('conversation','profile'):p.take(authors)
        p.take(p.neighbors(anchors+extra[:12],7,True))
        p.take(rank);p.take(ids)
    if not p.ids:p.take(rows)
    text,ids=p.render(set(anchors),bucket_order(rows))
    return fill(rows,text,ids,set(anchors),[*rank,*tr['ids']])

def select_view(row,mode,live):
    db,m=connect(row)
    try:
        rows=table(db);k=profile(m,rows)
        body,tr=initial(row,mode,live,db,m,rows,k)
        anchors,extra,rank=seeds(row,mode,live,db,rows,body,tr)
        text,ids,stars=format_view(rows,anchors,extra,rank,tr)
        src,files=checked(row,m,rows,ids)
        assert ids and compact(src,ids,stars)==text and 0<nt(text)<=WINDOW
        tr.update(ids=ids,point_sha=digest(files),file_reads=files,anchors=sorted(stars),
                  address_action=(mode=='active' and bool(tr.get('open',{}).get('selected'))))
        return dict(body=compact(src,ids,stars),trace=tr)
    finally:db.close()

GENERAL="""Answer with all relevant names, amounts, dates and units. Check every incidental mention, all corrections and new developments. Resolve the speaker, exact person and event before combining sources. Use captions, later follow-ups and the result of each action if present. Chronological questions require working backwards from each report's own date. For an earlier/later comparison give both dates and then compare them. Give a concise complete breakdown for a list or count, including separate occurrences on different dates. For a hypothetical give your best supported conclusion and its basis. For advice apply this user's particular constraints. For choices in free text give the letter and exact option. Do not mention the search."""
def answer(row,info):
    body=info['body'];q=row['q']['retrieval'];tr=info['trace']
    msg,schema,contract=user_task(row,body)
    if contract=='numeric':return info,g2.INTRO+'\n'+msg,schema
    hints=[]
    if contract=='choice':hints.append(g4.CHOICE)
    elif tr['format'] in PLAIN or tr['format']=='articles':hints.append(g2.STORE)
    else:
        hints.append(GENERAL)
        if tr['scoped']:hints.append(g4.MULTI)
        elif tr['format']=='conversation':hints.append(reading.policy(q))
        if g2.CHANGE.search(body):hints.append(g2.CONDITION)
    return info,g2.INTRO+'\n'+msg+'\n\n'+'\n'.join(hints),schema

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
