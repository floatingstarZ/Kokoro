"""Read a long conversation as reports, instructions and requests for help, without label fields."""
import re
COUNT=re.compile(r'\b(how many|number of|total number|count)\b',re.I)
WHEN=re.compile(r'\b(when|before|after|between|earlier|dates?|since|hours?|days?|weeks?|months?|years?)\b',re.I)
ORDER=re.compile(r'\b(order|sequence|steps|throughout|chronolog\w*|stages|walk me through)\b',re.I)
RECAP=re.compile(r'\b(summary|recap|summari[zs]\w*|progress\w*|overview|developed|evolved)\b',re.I)
RECALL=re.compile(r'\b(have I|did I|my|I was|had I|was I|I had|I felt|I made|I did|how I|I used)\b',re.I)
FORM=re.compile(r'\b(what|how|can|suggest|recommend|please|could|would|which)\b',re.I)
HISTORY="""Find the part of the files that actually supports this request. The prior user may have left standing instructions at an unrelated moment about exactly how later answers should be given; comply with every relevant one. Apply even subtle preferences in style, presentation, priorities, level of detail and choice of solution. Conversely a user asking for an explanation did not necessarily accomplish, experience or feel the thing discussed. Treat plans, hypotheticals and worked examples accordingly. If two reports really conflict, state the actual conflict with both detailed claims (include amounts, parties, dates and conditions) and explicitly ask which is accurate. For an intentional revision give the old and new facts, the change, its reason and its status now."""
MEMORY="""Separate what a speaker DID, what they REQUESTED, and what the other person SUGGESTED. Do not treat an inference about a person's circumstances or emotions as a reported fact. Distinguish details of the actual event from what the chat itself covered. If the requested property is missing, start by directly saying there is no evidence for that information and identify the precise gap. Do not replace it with the closest related detail. When evidence exists give the exact specific answer."""
TOTAL="""Count the unit named in the question, not lines containing a keyword. Count affirmative reports or confirmations satisfying all conditions including any cutoff. A denial or a later retrospective statement is not another earlier mention. Group subproblems by underlying calculation, major function or distinct concern as appropriate. Exclude explanatory examples and details of implementation inside a feature. State the resulting total with its unit and one brief entry per qualifying item, making any grouping clear."""
DATE="""Give precise dates of both endpoints of comparisons and the elapsed interval. A report date may be different from the event reported. Resolve relative times against each speaker's date and use any concrete duration specified by the speaker. Do not infer an unsupported event date or elapsed time solely because two events were reported on the same day."""
SEQUENCE="""Give a numbered chronological sequence of the user's concrete requests, not a taxonomy. Visit each relevant phase of the history in order. Identify the specific initiating question or action, key details and the solution or progress, including exact technical names. Include latter steps separately when the user returns to the issue. Preserve within-session ordering even among very similar concepts. Include the full central sequence, not every remote reference to the broad subject. Do not regroup by category after sorting."""
SUMMARY="""Cover every major topic and each phase, not just the first and last. State aims, obstacles, techniques, concrete examples, names or collaborators, feedback, actual changes, measurable progress, decisions and outcomes where supported. Treat earlier proposals and subsequent implementations distinctly."""
ADVICE="""For a direct request deliver usable guidance in the requested style and explicitly adapt it to the user's expressed preferences and constraints. For a question about an earlier recommendation recover the key steps, technical details, conditions and purpose of the original solution."""
def policy(question):
    items=[HISTORY]
    if RECALL.search(question):items.append(MEMORY)
    if COUNT.search(question):items.append(TOTAL)
    if WHEN.search(question):items.append(DATE)
    if ORDER.search(question):items.append(SEQUENCE)
    if RECAP.search(question):items.append(SUMMARY)
    if len(items)==1 and FORM.search(question):items.append(ADVICE)
    return '\n'.join(items)
