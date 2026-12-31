"""A query-only, name-blind decision space. No predictions, rewards or corpus indicators."""
from collections import Counter
from math import log
from retrieve import connect,table,terms
from directio import checked

def summarize(q,passages):
    target=set(terms(q,38))
    hits={i:set(terms(r['body'],240))&target for i,r in passages.items()}
    counts=Counter(t for h in hits.values() for t in h)
    n=len(passages)
    weights={k:1+log((1+n)/(1+counts[k])) for k in target}
    def mass(words):return sum(weights[w] for w in sorted(words))
    total=max(mass(target),1.0)
    score=[(mass(h),i) for i,h in hits.items() if h]
    peak=max((v for v,_ in score),default=0.0)
    summed=sum(z for z,_ in score)
    aggregate=Counter()
    for value,i in score:aggregate[passages[i]['f']]+=value
    high=[i for z,i in score if z>=.8*peak]
    return dict(cover=mass(counts)/total,peak=peak/total,
                concentration=max(aggregate.values(),default=0)/max(1.,summed),
                co=max((len(h) for h in hits.values()),default=0),repeat=len(high),
                sectors=len({passages[i]['f'] for i in high}))
def observe(row,ids):
    db,m=connect(row)
    try:
        rows=table(db)
        actual,_=checked(row,m,rows,ids)
        assert set(actual)==set(ids)
        return summarize(row['q']['retrieval'],{i:actual[i] for i in ids})
    finally:db.close()
def choices():
    for action in ('F8','Index'):
        for ratio in (.35,.55,.75):
            for freq in (1,2):
                for cutoff in (.2,.4,.6):
                    for spread in (2,4):
                        yield (action,ratio,freq,cutoff,spread)
def choose(bits,rule):
    if not rule:return 'W2'
    fast,ratio,freq,cutoff,spread=rule
    if bits['co']>=2 and bits['repeat']>=freq and bits['peak']>=ratio and bits['concentration']>=.25:
        return fast
    if bits['cover']>0 and bits['peak']<cutoff and bits['sectors']>=spread:return 'Ask'
    return 'W2'
