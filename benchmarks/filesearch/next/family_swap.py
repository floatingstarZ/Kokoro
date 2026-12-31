"""Post hoc family of ten label-swap diagnostics; no new outcomes or method selection."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from math import lcm

from ledger2 import V, CORE, entry, digest, read, save

METHODS = ('Ask','Index','Flex','FlexF','W2')


def score(x):
    q = Fraction(x).limit_denominator(10000)
    assert abs(float(q)-x)<1e-12 and 0<=q<=1
    return q


def tail(values):
    nonzero = [Fraction(x) for x in values if x]
    scale = lcm(*(x.denominator for x in nonzero))
    weights = [int(x*scale) for x in nonzero]
    observed = abs(sum(weights))
    counts = {0:1}
    for w in weights:
        current = defaultdict(int)
        for s,count in counts.items():
            current[s-w] += count
            current[s+w] += count
        counts = current
    assert len(nonzero)==len(weights)
    assert sum(counts.values())==2**len(weights)
    assert all(counts[x]==counts[-x] for x in counts)
    numer = sum(count for val,count in counts.items() if abs(val)>=observed)
    return Fraction(numer,2**len(weights))


def adjust(p):
    out = {}
    max_so_far = Fraction(0)
    for rank,(key,v) in enumerate(sorted(p.items(),key=lambda pair:pair[1])):
        assert 0<=v<=1
        max_so_far = max(max_so_far,min(Fraction(1),(len(p)-rank)*v))
        out[key] = max_so_far
    return out


def switch(active, fixed):
    assert set(active)==set(fixed)
    buckets = defaultdict(list)
    for k,t in active.items():
        if t['suite'] not in CORE:
            continue
        other = fixed[k]
        assert t['suite']==other['suite']
        buckets[t['suite']].append(score(t['score'])-score(other['score']))
    parts = {}
    for s,values in buckets.items():
        def pct(x):
            return float(100*sum(x)/len(values))
        parts[s] = dict(n=len(values),wins=sum(t>0 for t in values),losses=sum(t<0 for t in values),
                        upside=pct([max(t,0) for t in values]),downside=pct([min(t,0) for t in values]))
    return dict(by=parts,**{k:sum(d[k] for d in parts.values())/len(parts) for k in ('upside','downside')})


def analyze():
    ref = read(V/'proof/rollup/Y528.json')
    assert set(METHODS)==set(ref['methods'])
    assert ref['source']==digest(read(V/'studies/Y528/done.json'))
    data = {m:entry('Y528',m)['rows'] for m in METHODS}
    results,ps = {},{}
    for a,b in combinations(METHODS,2):
        hist = defaultdict(Fraction)
        sizes = Counter()
        key = a+'-'+b
        for k,row in data[a].items():
            s = row['suite']
            if s not in CORE:
                continue
            x = data[b][k]
            assert (s,row['bank'],row['id'])==(x['suite'],x['bank'],x['id'])
            sizes[s] += 1
            hist[s,row['bank']] += score(row['score'])-score(x['score'])
        assert sizes=={s:80 for s in CORE}
        pp = float(sum(hist.values())/4)
        without = float(sum(v for (s,_),v in hist.items() if s!='replay')*Fraction(5,16))
        assert abs(pp-(ref['methods'][a]['scores']['core']-ref['methods'][b]['scores']['core']))<1e-9
        if key in ref['effects']:
            assert abs(ref['effects'][key]['core']['leave_suite']['replay']-without)<1e-9
        p = ps[key] = tail(hist.values())
        results[key] = dict(pp=pp,exclude_persona=without,n=len(hist),
                            positive=sum(v>0 for v in hist.values()),negative=sum(v<0 for v in hist.values()),
                            zero=sum(v==0 for v in hist.values()),tail=float(p),fraction=str(p))
    for key,q in adjust(ps).items():
        results[key]['holm'] = float(q)
        print(key,'pp %+.3f no Persona %+.3f' % (results[key]['pp'],results[key]['exclude_persona']),
              'tail %.4f Holm %.4f' % (ps[key],q))
    assert len(results)==10
    bounds = {}
    for a,b in [('Ask','Index'),('Flex','FlexF'),('W2','Index')]:
        margin = switch(data[a],data[b])
        assert set(margin['by'])==set(CORE)
        assert abs(margin['upside']+margin['downside']-
                   (ref['methods'][a]['scores']['core']-ref['methods'][b]['scores']['core']))<1e-8
        print('fixed-answer selection bound',a,b,margin['upside'],margin['downside'])
        bounds[a+'-'+b] = margin
    save(V/'proof/rollup/sensitivity.json',dict(source=ref['source'],pairs=results))
    save(V/'proof/rollup/selection-bounds.json',dict(source=ref['source'],bounds=bounds))


if __name__=='__main__':
    assert __debug__
    analyze()
