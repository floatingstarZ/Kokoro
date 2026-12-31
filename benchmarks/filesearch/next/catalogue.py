"""Question-directed views. Load cited dates, preserve the author's statements, allow one extra lookup."""
import re
from collections import Counter
from fsdata import digest,sha
from evidence import Selection,bucket_order,lookup,mix,terms,compact,nt
from general import connect,table,profile
from directio import checked
from openfiles import contiguous
from neighborhoods import expand,rank_days
from dates import expand_dates
import bundles,rerank,wide2,g2,brief
MODES=('program','seek','adapt','read','combine','query')
ASK=re.compile(r'\b(?:you (?:had |once |previously |initially |first |also |last )?(?:creat|show|generat|help|compos|list|mention|design|explain|write|wrote|sa(?:y|id)|recommend|suggest|give|gave|draft|teach|provid|share|advis|help)|last (?:response|advice|answer)|previous (?:message|conversation|suggestion|answer)|your (?:answer|response|idea|suggestion|example|plan|advice|guidance)|did you|we (?:discussed|decided)|earlier (?:suggestion|answer))',re.I)
COMPLETE=re.compile(r'\b(?:all|order|throughout|each|both|summa\w*|ever|entire|every|list|count|how many|total|compare|earliest|between)\b',re.I)
def signals(query,rows,meta,initial):
    own=[i for i,r in rows.items() if r['role'] in ('user','system')]
    author=sum(rows[i]['nt']+14 for i in own)
    request=bool(ASK.search(query))
    titles=initial[:14];potential=set(terms(query,40))
    coverage=[set(terms(rows[i]['body'],160))&potential for i in titles]
    words=max(1,len(potential));ratio=max(map(len,coverage),default=0)/words
    fanout=len({rows[i]['f'] for i in titles})
    ambiguous=bool(COMPLETE.search(query))
    visible=meta['total']+14*len(rows)
    # Cost of a broad reading over distinct records after dropping unasked assistant exposition.
    projection=author if own and not request else visible
    dispersed=projection>2*bundles.CAP and (fanout>=4 or len(rows)>1500)
    return dict(visible=visible,owner=author,requires_reply=request,broad=ambiguous,fanout=fanout,
                concentration=round(ratio,5),projection=projection,dispersed=dispersed,
                weak=ratio<.60 or (ambiguous and fanout>=5))
def choose(rows,q,features,seed,ordered,dates):
    # Whole turns precede isolated lines when looking up a previous answer. Keep date hits and both speakers.
    prior=features['requires_reply'];orig=features['owner'];large=features['dispersed']
    cap=16384 if prior or features['broad'] else 12288
    if large:cap=12288
    p=Selection(rows,cap)
    steps=[]
    def take(tag,ids,stop=1.0):
        before=p.ids.copy();p.take(ids,stop)
        if before!=p.ids:steps.append([tag,sorted(p.ids-before)])
    def pairs(ids,n):return list(p.neighbors(ids,n,True))
    def role(ids):return [i for i in ids if rows[i]['role'] in ('user','system')]
    hits=ordered[:20];star=set(hits[:14])|set(dates[:7])
    take('date',dates[:18],.16)
    if dates:take('date-pair',pairs(dates[:10],1),.23)
    if prior and orig:
        strong=[i for i in ordered if rows[i]['role']=='assistant'][:12]
        take('positive',strong,.34)
        take('turn',contiguous(rows,strong[:8]),.66)
        take('speaker',role(pairs(strong,2)),.75)
        take('more',mix(ordered,seed))
        take('adjacent',pairs(hits,2))
    elif large:
        take('anchor',hits,.22)
        take('original',mix(seed[:35],ordered[:48]),.47)
        take('threads',pairs(ordered[:24],1),.63)
        take('backup',mix(ordered[24:125],seed[25:140]),.88)
        take('response',pairs(ordered[:40],3))
        take('others',mix(ordered,seed))
    elif orig:
        authors=role(rows)
        # Protect distributed first-person evidence and applicable instructions.
        if orig<=cap*.96:take('owner',authors)
        else:
            take('direct',role(ordered)[:38],.33)
            take('rules',[i for i in authors if rows[i]['role']=='system' or bundles.OBLIGATION.search(rows[i]['body'])],.47)
            take('close',role(pairs(hits,2)),.59)
            take('related',role(mix(ordered,seed)),.79)
            take('unread',authors)
        if orig<cap*.55 and features['broad']:
            take('reply-neighborhood',pairs(hits,1),.66)
    else:
        take('direct',ordered[:45],.33)
        take('close',pairs(hits,2),.58)
        take('others',mix(ordered[:130],seed[:90]),.75)
        take('follow-up',pairs(ordered[:50],4))
        take('context',ordered);take('all',rows)
    if not p.ids:take('fallback',rows)
    text,ids=p.render(star,bucket_order(rows))
    return text,ids,star,steps,cap
def view(row,mode,live):
    db,m=connect(row)
    try:
        rows=table(db);q=row['q']['retrieval'];kind=profile(m,rows)
        if m['shape']!='plain' or kind=='prose':return wide2.select_view(row,'fixed',False)
        tr=lookup(db,m,row,'fixed','general')
        features=signals(q,rows,m,tr['ranking'])
        dates,calendar=expand_dates(q,rows,row['q']['meta'].get('query_timestamp'))
        active=mode in ('seek','adapt','combine','query') and features['dispersed'] and (mode in ('seek','query') or features['weak'])
        if active:seed,periods=expand(row,db,rows,tr,live)
        elif features['dispersed']:seed,periods=rank_days(rows,tr['ranking'],tr['routes'],q)
        else:seed,periods=tr['ranking'],{}
        # Avoid replacing the initial rank on complete personal histories.
        if features['dispersed'] or features['requires_reply']:
            linked=rerank.rank(q,rows,seed,192)
            order=mix(seed[:150],linked)
        else:order=seed
        text,ids,stars,steps,cap=choose(rows,q,features,seed,order,dates)
        src,proof=checked(row,m,rows,ids)
        assert compact(src,ids,stars)==text and 0<nt(text)<=cap and len(tr['calls'])==int(active)
        tr.update(cap=cap,format=kind,ids=ids,stars=sorted(stars),proof=steps,calendar=calendar,features=features,periods=periods,
                  first_rank=seed,selected_rank=order,action=active,file_reads=proof,point_sha=digest(proof))
        return dict(body=text,trace=tr)
    finally:db.close()
def prepare(row,mode,live):
    info=view(row,mode,live)
    # Stable Reader wording even if a newly found quote contains a conditional trigger.
    fixed=view(row,'program',False) if info['trace'].get('action') else info
    reader=brief.render if mode in ('read','combine','query') else g2.answer
    _,msg,schema=reader(row,fixed)
    assert msg.count(fixed['body'])==1
    info['trace']['prompt_sha']=sha(msg.replace(fixed['body'],'<evidence>').encode())
    return info,msg.replace(fixed['body'],info['body']),schema
