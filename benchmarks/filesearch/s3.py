"""Development arm: let the agent request an explicit set of addresses to reopen."""
import re
from s2 import view,prepare as base,GUIDANCE,COMMON
from openfiles import *
from reader import prompt as render
SOURCES=('evidence.py','s2.py','openfiles.py')
MODES=('active',)
FIND={
'long':"""Open original user reports, even passing references and incidental activities, and actual assistant replies if asked. Include all items that could count, all updates or dated comparisons and any mismatch of identity. If there is a near miss, open it too.""",
'locomo':"""Find all relevant episodes and conversation dates including the earliest indication of an event, precise timestamps and any recurring events. Track which speaker and whose photo or experience. If the question mentions a particular person on a call, seek what was discussed with THAT person in particular.""",
'replay':"""A personalized assistant will respond to the current user. Open a diverse record of the user's related preferences, facts, hobbies, emotional reactions, changed tastes and failed attempts, including indirectly relevant experiences in other contexts. Check stated dislikes and original plus updated stances.""",
'beam':"""Search for continuing requests or rules, even in otherwise unrelated user messages. Yes/no questions may involve overtly contradictory claims; explicitly find counterexamples, including never, always and changes. Distinguish a specific incident from generic discussion about it. When asked for a list, summary or order, identify the coherent sequence of relevant historical user mentions at the level of subtopics. Focus on the most directly topical session(s), not every tangential question. For counts include distinct qualifying attempts or events, not broad background discussion.""",
'life':"""Open concrete dated evidence across records (calls, messages, transactions, diary, appointments). Include nearby events, especially later follow-up and actions, and seek missing names or events in alternative wording. Prefer direct media from the indicated month over speculation.""",
'meme':"""Find ALL explicit first-person values, conditions, changes to parent concepts (including indirect changes), and deletions applying to the current field. Look separately for (i) original value, (ii) dependence on an upstream variable, (iii) IF replacement promise, (iv) a later trigger for the premise. A conditional replacement need not be repeated. For a literal/word-for-word request explicitly open the original unabridged quote. For a set include ALL semantically adjacent attributes.""",
'mab':"""For multi-hop questions open exact named entities, questions of identity, named documents and evidence on all bridges. Include a specific page title for disambiguation. If an entity is only mentioned, seek its entry by name."""
}
NOTES={
'long':"""Give the best-supported answer directly, clearly distinguishing a plausible qualification from a missing essential premise. For counting activities, include related regular activities mentioned as asides, reporting an inclusive total with an explicit breakdown if a category boundary is ambiguous. For earlier/later questions state both dates before the conclusion. For quantities tied to a unique item, use the relevant number, with any caveat after it. If an essential condition in the question is unsupported, explicitly identify it.""",
'locomo':"""For a reported starting date, cite the earliest dated milestone as well as any later duration claim and distinguish them if they disagree. Give month and year. Include each separate event even if the event type repeats. If an image, person or interest is mentioned, answer about that exact interaction and parties.""",
'replay':"""Pick the assistant response most specifically grounded in the user's past. Exclude continuations in which the speaker describes their own life and family rather than addressing this user. Prefer specific prior experiences and explicit preferences (including mildly disliked settings, past changes, the reasons, and relevant details) over generic advice. Check the selected option and its letter correspond exactly.""",
'beam':"""Pay attention to personal clauses and constraints in the files. If the user asks 'have I ever' or 'did I', explicitly contrast inconsistent user claims, cite the quantities and ask the user which to rely on. Do not substitute the agenda of a conversation if there is no evidence for the agenda of a separate event. If asked to order concepts, enumerate each subtopic in order of mention in the relevant sessions, include named methods, specific examples and milestones, and focus on the directly relevant sequence rather than a long catalog of tangents. When counting major topics group synonyms and separate direct attempts from requests merely discussing them. Give a number and label each group clearly.""",
'life':"""Double-check the specified event, source and person. Give the actual outcome as well as every requested follow-up. Avoid mixing similar events in different months. For multiple choice supply the best letter and exact text.""",
'meme':"""Apply an IF replacement when its condition was later met, even indirectly. Check for that replacement before declaring uncertainty. For removal or invalidation do not print obsolete information. A request to recite something verbatim should use the corresponding original quoted text exactly unless it was revoked. For broad lists cover every relevant category.""",
'mab':"""Use the full, exact entity name with disambiguating region if supplied, preferably as given in the supporting article heading. The most recent serial number wins separately for each relation even if it contradicts world knowledge. An @address is NOT a serial number."""
}
LENS={'long':'dialog','locomo':'people','replay':'preferences','beam':'orders','life':'date','meme':'memos','mab':'article'}
BUDGET=dict(long=15400,locomo=15500,replay=12400,beam=19500,life=22900,meme=10000,mab=21500)
def prepare(row,mode,live):
    s=row['suite'];q=row['q']['retrieval']
    db,m=connect(row)
    try:
        if s=='mab' and m['shape'] not in ('relations','articles'):
            return base(row,mode,live)
        info=view(row,mode,live);tr=info['trace'];rows=table(db)
        cap=BUDGET[s];tr['open_cap']=cap
        if m['shape']=='relations':
            body,ids=number_facts(rows,tr,q)
        else:
            anchor,extra=focus(row,info['body'],tr,db,rows,live,FIND[s])
            body,ids=window(rows,anchor,tr['ranking'],extra,cap,LENS[s])
        assert all(i in rows for i in ids) and ids and nt(body)<=cap
        tr['ids']=ids
        active=tr.get('open',{}).get('action',{}).get('operation','read')
        style=COMMON+GUIDANCE[s]
        op=('Scope suggested by the file search: '+active+'. The actual quotations take precedence over this suggestion.\n')
        raw,schema=render(row,body,'standard')
        query=style+'\n'+op+'\n'+raw+'\n\n'+NOTES[s]
        return dict(body=body,trace=tr),query,schema
    finally:db.close()
