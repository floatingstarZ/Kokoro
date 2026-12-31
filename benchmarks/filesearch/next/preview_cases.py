"""Private post-close case finder. Only opens checked data. No policy imports or updates."""
from ledger2 import V,digest,read,entry,ident
from reserve import load
import sys


def candidates():
    loaded = read(V/'studies/Y528/done.json')
    assert set(loaded['receipts'])==set(read(V/'proof/independent/Y528/checked.json'))
    trace = read(V/'proof/source-Y528.json')
    assert digest(trace['rows'])==trace['report']['digest']
    subjects = {ident(r):r for r in load('y')['items']}
    return trace['rows'],subjects


def table():
    metrics,subjects = candidates()
    for a,b in [('Ask','Index'),('Flex','FlexF'),('Ask','W2')]:
        for effect in (1,-1):
            changed = {}
            for k,d in sorted(metrics.items()):
                if d['status']!='mapped':
                    continue
                x,y = d['by'][a],d['by'][b]
                if x['score']-y['score']!=effect:
                    continue
                key = str(int(y['all']))+str(int(x['all']))
                changed.setdefault(key,[]).append(k)
            for action,ids in changed.items():
                print(a,b,effect,action,len(ids),*[k[:30] for k in ids[:4]])


def inspect(k):
    labels,rows = candidates()
    detail = labels.get(k,{})
    refs = sorted({i for v in detail.get('refs',[]) for t in v for i in t})
    print(k,'address',refs,'question',rows[k]['q']['retrieval'][:210])
    for a in ('W2','Index','Ask','FlexF','Flex'):
        arm = entry('Y528',a)
        q = arm['answers'][k]
        data = read(arm['folder']/'evidence'/(k+'.json'))
        print(a,q['memory'],arm['rows'][k]['score'],len(q['calls']),str(set(refs)&set(data['trace']['ids']))[:50],
              ' '.join(q['answer'].split())[:198])


if __name__=='__main__':
    if len(sys.argv)==1:
        table()
    for key in sys.argv[1:]:
        inspect(key)
