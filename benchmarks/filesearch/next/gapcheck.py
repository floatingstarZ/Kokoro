"""What share of errors missing annotated sources would be noticed by a lexical uncertainty filter?"""
from collections import Counter,defaultdict
from navcheck import targets
from ledger2 import V,entry,read,digest,save
from defer_rule import uncertainty
import sys


def check(name):
    assert name in ('Days189','Y528')
    labels = targets('dev' if name=='Days189' else name)
    all_groups = {}
    details = {}
    for a in ('W2','Index','Ask'):
        group = entry(name,a)
        summary = defaultdict(Counter)
        for k,target in labels.items():
            case = group['answers'][k]
            ctx = read(group['folder']/'evidence'/(k+'.json'))
            assert case['context']==digest(ctx)
            score = group['rows'][k]['score']
            assert score in (0,1)
            absent = int(not set(target)<=set(ctx['trace']['ids']))
            decline = int(bool(uncertainty(case['answer'])))
            x = dict(asked=decline,missing=absent,wrong=int(not score))
            details.setdefault(k,{})[a]=x
            for code in ('all',case['suite']):
                c = summary[code]
                c.update(n=1,trigger=decline,missing=absent,wrong=int(not score),
                    trigger_right=int(decline and score),missing_wrong=int(absent and not score),
                    trigger_wrong=int(decline and not score),both_wrong=int(absent and decline and not score))
        all_groups[a]=summary
    receipt = dict(groups=all_groups,check=digest(details),examined=len(labels))
    save(V/'proof/deferral'/(name+'-overlap.json'),dict(summary=receipt,rows=details))
    print(name,'W2 gap',dict(all_groups['W2']['all']))


if __name__=='__main__':
    for name in sys.argv[1:]:
        check(name)
