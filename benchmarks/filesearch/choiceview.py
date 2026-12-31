"""Response-only option layout experiment; no calls in this module are search decisions."""
import re
import s3
SOURCES=(*s3.SOURCES,'s3.py')
MODES=('active',)
GUIDE="""Select one plausible reply from the assistant to this user. Use each complete candidate independently. Compare the distinguishing claims against the actual timeline of the user's statements. For changes check the INITIAL motive or attitude, intermediate setbacks, current status and exact causes individually. Do not let a shared opening sentence hide a false detail later in the reply. For creative suggestions and transfer to new domains, prefer a concrete connection to the user's prior experience even if the topic is different. Distinguish an assistant addressing this user from a continuation told as a first-person autobiography. Never invent the assistant's own family or personal past. Check the chosen letter corresponds to the intended full response. Return just that letter in choice."""
def layout(query):
    marks=list(re.finditer(r'(?:^|\s)\(([abcd])\)\s',query))
    if ''.join(m[1] for m in marks)!='abcd':return query
    sections=[query[:marks[0].start()].strip()]
    for i,m in enumerate(marks):
        text=query[m.end():marks[i+1].start() if i+1<len(marks) else len(query)].strip()
        sections.append('Candidate ('+m[1]+')\n'+text)
    return '\n\n'.join(sections)
def prepare(row,mode,live):
    assert row['suite']=='replay'
    info,prompt,schema=s3.prepare(row,mode,live)
    q=row['q']['query']
    assert 'choice' in schema['properties'] and prompt.count(q)==1
    return info,prompt.replace(q,layout(q)).removesuffix(s3.NOTES['replay'])+GUIDE,schema
