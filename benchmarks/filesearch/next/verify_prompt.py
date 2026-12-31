"""Validate per-item attribution controls from the actual sealed request frames."""
from ledger2 import *
from pathlib import Path
def control(study,left,right,view=False):
    a=entry(study,left);b=entry(study,right)
    out=Counter()
    for k,ans in a['answers'].items():
        alt=b['answers'][k]
        x,y=[read(x['folder']/'evidence'/(k+'.json')) for x in (a,b)]
        assert ans['context']==digest(x) and alt['context']==digest(y)
        if view:assert x==y
        else:assert x['trace']['prompt_sha']==y['trace']['prompt_sha']
        out['pairs']+=1
        out['identical_text']+=int(x['body']==y['body'])
        out['identical_answer']+=int(ans['answer']==alt['answer'])
        out['same_request']+=int(ans['key']==alt['key'])
        out['same_lines']+=int(set(x['trace']['ids'])==set(y['trace']['ids']))
        if ans['key']==alt['key']:assert ans['answer']==alt['answer']
    return dict(out)
if __name__=='__main__':
    for s,a,b,v in (('Read189','Read','W2',True),('Links45','Links','Local',False),('Days45','Ask','Index',False),('Days189','Ask','Index',False),('Days189','Gate','Index',False)):
        if (V/'studies'/s/'done.json').exists():print(s,a,b,control(s,a,b,v))
