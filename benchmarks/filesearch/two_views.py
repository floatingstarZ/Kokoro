"""Use selected witnesses plus the broader history to retain corrections and missing exceptions."""
import re,datetime
from evidence import compact,bucket_order,table,connect,nt,Selection
from reader import prompt as render
from s2 import COMMON,GUIDANCE
import s3
SOURCES=(*s3.SOURCES,'s3.py')
MODES=('active',)
TAIL={
'long':"""Resolve the exact person, date, state and all relevant instances. Give specific identifying details and descriptions, including what distinguishes an unnamed item even if no proper name was given. Use the natural referent of a qualifying phrase in the user's words. Give the best-supported value with any uncertainty, unless an essential condition is contradicted or no answer is supported. A user may mention an additional weekday, activity or possession in another session. Count all and only qualifying items, show the total and a short breakdown, distinguish totals and additions, and include dates on any time calculation.""",
'locomo':"""Address the intended specific encounter even when a question uses a mistaken speaker name: identify who actually participated, answer what happened in that interaction, and mention whose detail it was. Resolve dates using each utterance's date, including the earliest dated milestone and month and year if asked about a start. Do not mix the same injury or topic across people. Include repeats only if separately reported, distinguishing background information from actual incidents.""",
'replay':"""Select an assistant reply to this user. First remove any continuation that is written as the user's own story or attributes personal experiences to the assistant. Check each remaining candidate against particular likes, dislikes, actions and their causes, with close attention to negations and the order of changes. Prefer the one anchored to a real, specific past story over merely reasonable advice. When options differ only in preference evolution, compare every clause to user statements including initial and intermediate attitudes. Output just the matching letter.""",
'beam':"""Consider all relevant evidence, especially clauses inside ordinary task requests. If there is an apparent contradiction, report both statements explicitly with numbers, say there is a contradiction and ask for clarification. When asked about an event's agenda, feelings, motives, people or topics outside the transcript, do not infer it just from the conversation itself. If genuinely missing, use the required insufficient-information reply.
For a sequence, organize by dated conversation. Identify the primary coherent unit concerned with these concepts; include the complete local order within it, not just broad headings. Use a numbered item for every distinct key issue discussed, with topic names, specific formulas/methods, subgoals, accomplishments and quantities. Avoid including topics unrelated to that sequence. For a count distinguish original substantive goals or concrete changes from the many follow-up attempts, examples and repetitions. Group by the user's major distinct requests within the question's scope. State one defensible total and list those units. For an update report both the old and most recent applicable state; for a time interval give both endpoints and elapsed time. For a summary cover each distinct stage with detail. Follow prior applicable instructions and preferences when solving a fresh task."""
}
def date_notes(rows,ids):
    notes=[]
    for i in ids:
        r=rows[i]
        try:d=datetime.date.fromisoformat(r['dt'])
        except ValueError:continue
        for m in re.finditer(r'\b(yesterday|tomorrow|(?:\d{1,3}|a|one|two|three|four|five|six|seven|eight|nine|ten) (?:days?|weeks?) ago)\b',r['body'].lower()):
            phrase=m[1]
            if phrase in ('yesterday','tomorrow'):delta=1 if phrase=='yesterday' else -1
            else:
                a=phrase.split()[0]
                n=1 if a=='a' else int(a) if a.isdigit() else 'zero one two three four five six seven eight nine ten'.split().index(a)
                delta=n*(7 if 'week' in phrase else 1)
            notes.append(f'@{i} {phrase}: {d-datetime.timedelta(days=delta)}')
    return '\n'.join(notes[:36])
def prepare(row,mode,live):
    s=row['suite'];assert s in TAIL
    info,_,_=s3.prepare(row,mode,live)
    tr=info['trace'];op=tr['open'];anchors=op['selected']
    db,m=connect(row)
    try:
        rows=table(db)
        cap=dict(long=32200,locomo=51000,beam=33400,replay=20100)[s]
        f=Selection(rows,cap)
        f.take(anchors);f.take(op['ranking'][:6])
        f.take(i for i in op['preview_ids'] if rows[i]['role']!='assistant')
        f.take(tr['ids']);f.take(op['preview_ids'])
        body,ids=f.render(set(anchors),bucket_order(rows))
        tr.update(ids=ids,view_cap=cap)
        if s in ('long','locomo'):
            delta=date_notes(rows,anchors)
            if delta:body+='\n\nCalendar arithmetic relative to the cited line, if applicable:\n'+delta
        msg,schema=render(row,body,'standard')
        notes='The archive is shown in chronological order. Marked * lines are recommended reading, not guaranteed answers. Look for additional facts and exceptions beyond them. '
        query=COMMON+GUIDANCE[s]+'\n'+notes+'\n\n'+msg+'\n\n'+TAIL[s]
        return dict(body=body,trace=tr),query,schema
    finally:db.close()
