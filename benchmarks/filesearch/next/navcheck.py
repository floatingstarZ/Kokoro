"""Independent validation of labels, packed addresses, token counts and source-completeness intervals."""
from collections import Counter,defaultdict
from contextlib import closing,nullcontext
from statistics import fmean
import sys

import numpy as np
from ledger2 import read,OUT,V,W,digest,filehash,ident,save
from library import nt
from protocol import rows_for,bindings
from retrieve import connect,table

ROOT = V/'proof/navigation'
SETS = ('long','locomo','life')


def targets(name):
    result = {}
    if name=='dev':
        first = read(OUT/'experiments/W2/dev/support.json')
        second = read(W/'life/dev.json')
        for a in (first,second):
            assert digest(a['rows'])==a['digest']
        for k,v in first['rows'].items():
            if v['kind']=='mapped':
                result[k] = sorted({i for turn in v['refs'] for i in turn})
        for k,v in second['rows'].items():
            if v['mapped']:
                result[k] = sorted({i for data in v['targets'].values() for turn in data['turns'] for i in turn})
    else:
        source = read(V/'proof/source-Y528.json')
        assert digest(source['rows'])==source['report']['digest']
        for k,v in source['rows'].items():
            if v['status']=='mapped':
                result[k] = sorted({i for ref in v['refs'] for turn in ref for i in turn})
    return result


def render(ids,docs):
    buffer = []
    last = None
    for key in ids:
        row = docs[key]
        title = ('S%05d '%row['f']+row['dt']).rstrip()
        if last!=title:
            buffer.append('['+title+']')
            last = title
        actor = {'user':'U','assistant':'A','document':''}.get(row['role'],row['who'])
        buffer.append('@%s %s | %s'%(key,actor,row['body'].strip()))
    return '\n'.join(buffer).strip()


def verify(name):
    directory = ROOT/name
    report = read(directory/'report.json')
    locked = read(ROOT/'weights.json')
    assert digest(locked)==report['lock']
    if name=='Y528':
        assert locked['at']<read(V/'studies/Y528/done.json')['at']
    full = targets(name)
    diagnosis = read(directory/'diagnosis.json')
    assert full==diagnosis['labels']
    selected = read(directory/'selections.json')
    assert digest(selected)==report['selection']
    assert set(full).isdisjoint(diagnosis['missing'])
    assert set(full)|set(diagnosis['missing'])==set(selected)
    scope = 'dev' if name=='dev' else 'y'
    all_rows = rows_for(scope)
    subjects = {ident(r):r for r in all_rows if r['suite'] in SETS}
    assert set(subjects)==set(selected)
    counts = defaultdict(lambda:defaultdict(lambda:defaultdict(Counter)))
    signatures = defaultdict(dict)
    rendered = 0
    with (bindings('y',all_rows) if name=='Y528' else nullcontext()):
        docs = {}
        for k in sorted(selected):
            r = subjects[k]
            if r['prefix'] not in docs:
                db,meta = connect(r)
                with closing(db):
                    docs[r['prefix']] = table(db)
            for a,actions in selected[k].items():
                expected = set(actions['ranking'])
                assert expected<=docs[r['prefix']].keys()
                assert len(expected)==len(actions['ranking'])
                for limit in report['results']:
                    obj = actions[limit]
                    ids = obj['lines']
                    text = render(ids,docs[r['prefix']])
                    assert digest(text)==obj['sha'] and nt(text)==obj['tokens']
                    assert len(ids)==len(set(ids)) and set(ids)<=expected
                    if limit=='first20':
                        assert set(ids)==set(actions['ranking'][:20])
                    else:
                        assert obj['tokens']<=int(limit)
                    rendered+=1
                    if k not in full:
                        continue
                    hit = set(ids).intersection(full[k])
                    value = int(len(hit)==len(full[k]))
                    counts[limit][a][r['suite']].update(n=1,complete=value,tokens=obj['tokens'],lines=len(ids),
                                                       any=int(bool(hit)))
                    signatures[limit,a][k]=value
    for cap,arms in counts.items():
        for a,t in arms.items():
            check = report['results'][cap][a]
            assert check['n']==len(full)
            assert abs(sum(v['tokens'] for v in t.values())/len(full)-check['mean_tokens'])<1e-7
            macro = fmean(v['complete']/v['n'] for v in t.values())
            assert abs(check['rate']-macro*100)<1e-7
            for s,v in t.items():
                assert all(c==check['details'][s][m] for m,c in v.items())
        for base,stats in report['results'][cap]['differences'].items():
            rng = np.random.default_rng(20261231)
            vectors = []
            wins = ties = losses = 0
            for s in SETS:
                groups = defaultdict(list)
                for k in sorted(full):
                    if subjects[k]['suite']==s:
                        delta = signatures[cap,'Context'][k]-signatures[cap,base][k]
                        groups[subjects[k]['bank']].append(delta)
                        wins+=int(delta>0)
                        losses+=int(delta<0)
                        ties+=int(delta==0)
                v = np.array([[sum(t),len(t)] for t in groups.values()])
                take = rng.integers(len(v),size=(10000,len(v)))
                result = v[take].sum(axis=1)
                vectors.append(result[:,0]/result[:,1])
            assert [wins,ties,losses]==[stats[x] for x in ('win','tie','loss')]
            expected = np.percentile(100*sum(vectors)/len(SETS),[2.5,97.5])
            np.testing.assert_allclose(expected,stats['interval'],atol=1e-8)
    check = dict(selections=rendered,labels=len(full),receipt=digest(report),supplied=digest(full))
    save(directory/'checked.json',check)
    print('independent source check',name,rendered,len(full),check['receipt'])


if __name__=='__main__':
    assert __debug__
    for name in (sys.argv[1:] or ['dev','Y528']):
        assert name in ('dev','Y528')
        verify(name)
