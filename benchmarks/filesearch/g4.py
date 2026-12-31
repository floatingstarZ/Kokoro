"""Escalate to a search agent when an archive does not fit the primary evidence view."""
import re
import g2,wide
from general import profile,connect,table,CAP
from evidence import lookup,role_history,compact,bucket_order,Selection,mix,nt
from directio import checked
from fsdata import digest
from neighborhoods import expand,rank_days,preview,reopen
from taskio import user_task
from openfiles import contiguous
SOURCES=(*g2.SOURCES,'g2.py','wide.py','neighborhoods.py','citations.py')
MODES=('active','fixed')

# The thresholds use the same materialized token estimate as the packer.
def scope(m,rows,kind,q):
    owners=[z for z in rows.values() if z['role']=='user']
    owner_cost=sum(x['nt']+17 for x in owners)
    if kind in ('stream','named') and m['total']+12*len(rows)>CAP:return 'scattered'
    if kind=='conversation' and owner_cost>.65*CAP:return 'scattered'
    if kind=='conversation' and m['total']+12*len(rows)>CAP:return 'voice'
    if kind=='articles' and m['total']>CAP:return 'links'
    return 'direct'

def event_view(row,mode,live,db,m,rows,kind):
    q=row['q']['retrieval']
    tr=lookup(db,m,row,'fixed','general')
    if mode=='active':seq,dates=expand(row,db,rows,tr,live)
    else:seq,dates=rank_days(rows,tr['ranking'],tr['routes'],q)
    body,ids=preview(rows,seq,CAP)
    tr.update(format=kind,cap=CAP,ids=ids,selection_rank=seq,temporal=dates)
    if mode=='active':
        chosen,extra=reopen(row,db,rows,body,tr,live)
    else:
        visible=set(ids);chosen=[i for i in seq if i in visible][:14];extra=[]
    p=Selection(rows,CAP)
    p.take(chosen);p.take(contiguous(rows,chosen),.34)
    p.take(extra[:25],.46)
    p.take(p.neighbors(chosen,3,True),.65)
    p.take(p.neighbors(extra[:25],3,True),.83)
    if not chosen:
        p.take(seq[:34],.9);p.take(p.neighbors(seq[:34],2,True))
    else:
        p.take(seq[:12],.91)
    if not p.ids:p.take(ids)
    highlights=set(chosen)
    text,ids=p.render(highlights,bucket_order(rows))
    return text,ids,highlights,tr
def select_view(row,mode,live):
    db,m=connect(row)
    try:
        rows=table(db);kind=profile(m,rows);q=row['q']['retrieval']
        route=scope(m,rows,kind,q)
        if route in ('links','direct'):
            # Sparse linked documents can need a second entity lookup. Dense examples, logs and
            # full dialogues stay on the deterministic path.
            result=g2.select_view(row,mode,live) if route=='links' else wide.select_view(row,'fixed',live)
            result['trace']['policy']=route
            return result
        if route=='scattered':
            text,ids,hits,tr=event_view(row,mode,live,db,m,rows,kind)
        else:
            tr=lookup(db,m,row,'fixed','general')
            alert=re.search(r'\b(you|your|suggest\w*|explain\w*|advice|tips|recommend\w*|code|summary|summari[sz]\w*)\b',q,re.I)
            text,ids=role_history(rows,tr,34000,'hybrid' if alert else 'orders',q)
            hits=set(tr['ranking'][:16])
            tr.update(cap=CAP,format=kind)
        src,files=checked(row,m,rows,ids)
        assert ids and compact(src,ids,hits)==text and 0<nt(text)<=CAP
        tr.update(policy=route,file_reads=files,point_sha=digest(files),ids=ids)
        return dict(body=compact(src,ids,hits),trace=tr)
    finally:db.close()

CHOICE="""Choose the assistant's reply best supported by the user's specific history. Compare actual prior experiences and preferences, including mild reactions, the initial motive, any reversal, why it changed and the current view. Prefer a concrete, grounded connection over generic advice. The user's circumstances can support an analogy to a new topic. Reject invented family anecdotes, distorted details and replies that continue in the user's own voice. Return only the letter matching the full selected option."""
MULTI="""Answer from the most relevant dated source records for the specific incident, people and month requested. Check follow-up messages, reply chains and notes, separating similar events. When two details concern the same named person and directly fit a general question, cover both briefly, with causes and outcomes. Distinguish the report date from the actual event, and plans or reminders from completion. A request for a lesson or meeting is distinct from a repeat performance. Give the full name, precise date or requested result. If there are choices, return the best letter AND its text. Do not invent missing information."""
VOICE="""Check prior instructions and preferences first. Even a self-contained question may refer to earlier standing instructions. Follow each applicable rule about wording, format, units and the level of detail. For contradictions explicitly state both claims with their quantities, identify the inconsistency and ask which to rely on. Separate revisions from contradictions: when an event has actually been rescheduled or a quantity updated give the current value plus the earlier version and the reason. For a factual question lead with the best-supported answer. If an essential qualifier or event is absent, say specifically what is unknown rather than substituting a near miss. Distinguish what the user actually did from what an assistant recommended. Resolve relative dates against each report date. For intervals include both endpoints. For comparisons give dates before stating which came first. For a list, summary or timeline cover every distinct relevant point in chronological order, including initial goals, actions, milestones, examples, named methods and outcomes. Exclude unrelated tangents. For counts give the supported total and a short itemized breakdown. A later list of reminders or plans need not cancel activities previously mentioned in passing. Count separate occurrences but avoid recounting examples of the same event."""
def answer(row,info):
    msg,schema,contract=user_task(row,info['body'])
    if contract=='choice':extra=CHOICE
    elif info['trace']['policy']=='scattered':extra=MULTI
    elif info['trace']['policy']=='voice':extra=VOICE
    else:return g2.answer(row,info)
    return info,g2.INTRO+'\n'+msg+'\n\n'+extra,schema
def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
