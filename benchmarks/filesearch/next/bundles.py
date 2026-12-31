"""Compose a chronological file view from point reads, optional entity joins and one adaptive search."""
import re
from collections import Counter,defaultdict
from fsdata import digest,sha
from evidence import lookup,Selection,compact,bucket_order,nt,mix,terms
from directio import checked
from general import connect,table,profile
from neighborhoods import rank_days,expand
from openfiles import contiguous
import rerank,wide2,g2
MODES=('local','links','active')
CAP=12288
PRIOR=re.compile(r'\b(?:you (?:previously |earlier |last |first )?(?:recommend|tell|advis|suggest|explain|help|provide|say|said|write|mention)|your (?:recommend|suggest|advice|answer|plan|approach|response|list)|did you|you gave|we (?:settled|discussed|decided))',re.I)
OBLIGATION=re.compile(r'\b(?:from now on|instead of|never|every time|each time|whenever|please (?:always|make sure|use|include)|make sure to|remember (?:this|that|to)|always (?:use|say|add|include|give)|I prefer|only (?:use|respond)|no longer|actually|correction|updated|revised|switch|changed?|forget|cancel|corresponding|depends? on)\b',re.I)
def schedule(rows,order,initial,query,cap):
    # This function knows only the one visible prefix. A row's file and turn numbers are local addresses.
    owners=[k for k,r in rows.items() if r['role'] in ('user','system')]
    own=set(owners)
    ask_reply=bool(PRIOR.search(query));order=list(dict.fromkeys(order))
    if not order:order=list(rows)[:40]
    heads=order[:16];p=Selection(rows,cap)
    stars=set(heads)
    def near(ids,steps=1):
        return list(p.neighbors(ids,steps,True))
    special=[i for i in owners if rows[i]['role']=='system' or OBLIGATION.search(rows[i]['body'])]
    owner_weight=sum(rows[i]['nt']+15 for i in owners)
    traces=[]
    def add(tag,seq,fraction=1):
        before=p.ids.copy();p.take(seq,fraction)
        traces.append([tag,sorted(p.ids-before)])
    if own:
        # When feasible, keep personal statements together even when they use completely different words.
        if not ask_reply and owner_weight<=cap*.94:
            add('author-timeline',owners)
            if owner_weight>cap*.66:
                add('context',order[:12])
        else:
            add('rules',special,.18)
            focus=[i for i in order if i in own or ask_reply]
            add('direct',focus[:14],.36)
            add('complete-turn',contiguous(rows,focus[:10]),.46)
            add('local-pair',[i for i in near(heads) if i in own or ask_reply],.58)
            add('other-reports',[i for i in order if i in own],.78)
            # Diversify over ordered file contents, then fill with unread author lines.
            groups=defaultdict(list)
            for i in owners:groups[rows[i]['f']].append(i)
            spread=mix(*groups.values()) if groups else []
            add('reports',spread,.93 if not ask_reply else .82)
            add('reply',order[:24]);add('author-tail',owners)
    else:
        add('anchors',order[:32],.30)
        add('adjacent',near(order[:20]),.51)
        add('other-candidates',mix(order[:108],initial[:42]),.72)
        add('wider-context',near(order[:54],2),.90)
        add('ranked',order);add('nearby',near(order[:80],5))
    if not p.ids:add('fallback',initial or list(rows))
    body,ids=p.render(stars,bucket_order(rows))
    return body,ids,stars,dict(passes=traces,author_tokens=owner_weight,prior_reply=ask_reply)
def view(row,mode,live,cap=CAP):
    db,m=connect(row)
    try:
        rows=table(db);kind=profile(m,rows);q=row['q']['retrieval']
        if m['shape']!='plain' or kind=='prose':
            return wide2.select_view(row,'fixed',False)
        tr=lookup(db,m,row,'fixed','general')
        original=tr['ranking']
        authors=[i for i,r in rows.items() if r['role'] in ('user','system')]
        scattered=not authors and m['total']>47000
        if scattered and mode=='active':
            initial,dates=expand(row,db,rows,tr,live)
        elif scattered:
            initial,dates=rank_days(rows,original,tr['routes'],q)
        else:initial,dates=original,{}
        order=rerank.rank(q,rows,initial,192) if mode!='local' else initial[:192]
        if tr['calls']:
            # A lexical reranker must not erase the new vocabulary found by the model.
            order=mix(order,initial[:80])
        text,ids,stars,detail=schedule(rows,order,initial,q,cap)
        visible,proof=checked(row,m,rows,ids)
        assert compact(visible,ids,stars)==text and 0<nt(text)<=cap
        tr.update(format=kind,cap=cap,ids=ids,initial=initial,ordered=order,stars=sorted(stars),scattered=scattered,
                  dates=dates,detail=detail,file_reads=proof,point_sha=digest(proof))
        return dict(body=text,trace=tr)
    finally:db.close()
def w2_prompt(row,info,base):
    # Use exactly W2's precommitted instruction selection. Compare by removing only the archive.
    baseline,msg,schema=g2.answer(row,base)
    before=baseline['body'];assert msg.count(before)==1
    info['trace']['prompt_sha']=sha(msg.replace(before,'<evidence>').encode())
    return info,msg.replace(before,info['body']),schema
def prepare(row,mode,live):
    return w2_prompt(row,view(row,mode,live),wide2.select_view(row,'fixed',False))
