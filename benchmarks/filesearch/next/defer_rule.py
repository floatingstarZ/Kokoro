"""Fixed uncertainty signal. One argument, the public answer text only."""
import re

CUES = (
    r"\b(?:not |isn't |wasn't |aren't |weren't )?(?:enough|sufficient) (?:information|evidence|context|detail|data|records?)\b",
    r"\b(?:unable to|cannot|can't|couldn't|could not) (?:find|see|tell|say|recall|confirm|identify|determine|verify|establish|answer|infer|locate|give|calculate|pinpoint|be determined)\b",
    r"\b(?:i|we) (?:don't|do not|didn't|did not) (?:see|know|have|remember|find|recall)\b",
    r"\b(?:insufficient|missing|unknown|unclear|unspecified|unavailable|unanswerable|undetermined)\b",
    r"\b(?:there (?:is|was|were|are) |i found |have )?no (?:clear |direct |specific |explicit |reliable |exact )?(?:mention|record|information|evidence|indication|details?|way to|context|date|support|data)\b",
    r"\b(?:not|isn't|wasn't|never|aren't|weren't) (?:explicitly |directly |clearly )?(?:given|provided|mentioned|specified|stated|shown|included|recorded|documented|available|in the archive|in the history|in the provided)\b",
    r"\b(?:doesn't|don't|does not|do not|did not|didn't) (?:explicitly |directly |clearly )?(?:mention|list|specify|say|show|contain|give|include|state|provide|record|indicate)\b",
)
RULES = tuple(re.compile(x) for x in CUES)


def uncertainty(answer):
    if not isinstance(answer,str):
        raise TypeError('requires an answer string')
    text = ' '.join(answer.lower().replace('’',"'").split())
    return [i for i,p in enumerate(RULES) if p.search(text)
            and (i!=0 or re.search(r"\b(?:not|isn't|wasn't|aren't|weren't|don't have|do not have) (?:enough|sufficient)",text))]
