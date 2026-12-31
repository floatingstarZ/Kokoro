"""Universal episode closure and explicit reading checks for timeline, quantity and polarity."""
import re
import flex,episode
from gate_sources import MODES
SOURCES=(*flex.SOURCES,'flex.py','episode.py')

ORDER=re.compile(r'\b(order(?:ed|ing)?|sequence|chronolog\w*|summar\w*|overview|recap|evolv\w*|developed|over time|progress(?:ion|ed)?)\b',re.I)
COUNT=re.compile(r'\b(how (?:many|often|long)|total|frequency|difference|earlier|later|between|since|times did|number of)\b',re.I)
FACT=re.compile(r'\b(have i|did i|ever|previously|structure of|agenda|prior to|planned|arranged|had i|practice[ds]?|tried|involv\w*)\b',re.I)
RULE=re.compile(r'\b(how (?:can|do|would|should) (?:i|we)|what should|what is the best|show me|recommend\w*|advise|suggest\w*|find the)\b',re.I)
OPTIONS="""Choose the reply an attentive assistant would make. Check each concrete claim in each option against the user's earlier and later words. Check who experienced it, the activity, tone, cause and any real change of mind. Distinguish a specific verified detail from a plausible memory transferred to the wrong situation. A reply may use a prior preference in a new situation, but it must make sense as the assistant speaking to this user. Favor the best grounded, actionable reply that responds naturally to this message. Verify letter-to-option mapping and return only that letter."""
ORDER_TEXT="""Reconstruct the thread by the user's turns in source order. Start at the earliest relevant request. For a sequence mention each distinct new step, subtopic, method, question or milestone at its first appearance. Include specific concepts, names and applications. Merge revisits only when they add no new point. Keep unrelated threads out. For a summary cover concrete changes, starting point, intermediate work and current outcome. Follow the requested list or prose format exactly."""
COUNT_TEXT="""Use the counting unit actually requested. For mentions count separate mentions, for events merge retellings, and for different concepts distinguish substantive topics from numerical examples. Give a total with a compact breakdown that supports it. Count qualifying minor remarks too. For intervals identify both events, their actual dates and the elapsed time, not simply the distance between two reports. An accepted appointment and a possible reschedule can coexist. Give the definite date first, and clarify a proposed alternative if the evidence is ambiguous."""
FACT_TEXT="""Check early and later user statements together. If any claim directly conflicts with another, state both claims with their details, identify the contradiction explicitly, and ask the user which is accurate. A stated correction supersedes the earlier value. Separate a request for help, a self-report, an intention and completed work. A discussion alone cannot establish the agenda, venue, attendees or outcome of an outside event. Say exactly what cannot be inferred when needed."""
RULE_TEXT="""Check older user requests for a standing instruction about how to handle this kind of question. Apply it in full, even to a self-contained question. Connect recommendations to the user's stated circumstances. Do not present a past assistant suggestion as something the user actually did."""

def guidance(question):
    return [text for match,text in ((ORDER,ORDER_TEXT),(COUNT,COUNT_TEXT),(FACT,FACT_TEXT),(RULE,RULE_TEXT))
            if match.search(question)]

def select_view(row,mode,live):
    ctx=flex.select_view(row,mode,live)
    if ctx['trace']['gate']['path']=='Q8':
        return episode.extend(row,ctx)
    return ctx

def answer(row,info):
    info,text,schema=flex.answer(row,info)
    tr=info['trace']
    if 'choice' in schema['properties']:
        text+='\n'+OPTIONS
    elif tr['gate']['path']=='W2' and tr['format']=='conversation':
        for hint in guidance(row['q']['retrieval']):
            text+='\n'+hint
    return info,text,schema

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
