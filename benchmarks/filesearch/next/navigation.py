"""Evaluate a learned file navigator without reading any model responses or scores."""
from collections import Counter,defaultdict
from contextlib import closing,nullcontext
from pathlib import Path
from statistics import fmean
import sys

from differences import delta_stats
from evidence import Selection,compact,bucket_order
from ledger2 import V,SRC,CORE,digest,save,read,filehash,ident,stamp
from library import nt
from navfit import fit
from navrank import FEATURES,WIDTH,ranked,features
from protocol import rows_for,bindings
from retrieve import connect,search,table

N = Path(__file__).parent.resolve()
ROOT = V/'proof/navigation'
SERIES = ('long','locomo','life')
METHODS = ('BM25','Adjacent','Links',*WIDTH)
CAPS = ('first20','2048','4096','8192')


def code():
    files = ['NAVIGATION.md','navigation.py','test_navigation.py','navrank.py','navfit.py','SUPPORT.md',
             'source2.py','rerank.py','eventdates.py','differences.py','../life_evidence.py','../support.py',
             '../retrieve.py','../evidence.py','../library.py']
    return {p:filehash(N/p) for p in files}


def training_only():
    assert not (V/'studies/Y528/done.json').exists()
    assert not (V/'proof/source-Y528.json').exists()


def partition(items):
    a = set()
    for s in SERIES:
        groups = sorted({r['bank'] for r in items if r['suite']==s},key=lambda x:digest(['v2/fold',x]))
        a.update(groups[::2])
    return {ident(r):('A' if r['bank'] in a else 'B') for r in items}


def signatures(rows):
    return digest({k:[r['f'],r['t'],r['p'],r['dt'],r['role'],r['who'],r['ref'],r['nt'],r['body']]
                   for k,r in rows.items()})


def candidates(items):
    pools, books, receipts = {},{},{}
    for row in items:
        key = ident(row)
        db,meta = connect(row)
        with closing(db):
            query = row['q']['retrieval']
            lex,_ = search(db,query,'both',[],limit=240)
            if row['prefix'] not in books:
                books[row['prefix']] = (meta['db'],table(db))
            source,lines = books[row['prefix']]
            assert source==meta['db']
            pool = features(query,lines,lex)
            assert set(pool.vectors)<=set(lines)
            assert all(set(x)==set(pool.vectors) and len(x)==len(pool.vectors) for x in pool.orders.values())
            pools[key] = pool
            receipts[key] = dict(db=meta['db'],query=digest(query),candidates=len(pool.vectors),
                                 inputs=digest([pool.orders,pool.vectors]))
    return pools,books,receipts


def truth(items,books):
    from source2 import targets,material
    resolvers = {}
    full,missing = {},{}
    for r in items:
        if r['prefix'] not in resolvers:
            docs,resolver = material(r)
            assert signatures(docs)==signatures(books[r['prefix']][1])
            resolvers[r['prefix']] = resolver
        groups,gaps = targets(r,resolvers[r['prefix']])
        k = ident(r)
        if gaps or not groups:
            missing[k] = 'unresolved' if gaps else 'unannotated'
            continue
        full[k] = {i for group in groups for turn in group for i in turn}
        assert full[k] and full[k]<=set(books[r['prefix']][1])
    return full,missing


def learn(pools,labels):
    record = {}
    for name in WIDTH:
        w,keys = fit(labels,pools,name)
        record[name] = dict(coefficients=w,n=len(keys),subjects=digest(keys))
    return record


def propose(items,books,pools,weights):
    rows = {}
    for r in items:
        k = ident(r)
        doc = books[r['prefix']][1]
        pool = pools[k]
        order = bucket_order(doc)
        variants = {**pool.orders,**{method:ranked(pool,b['coefficients']) for method,b in weights[k].items()}}
        rows[k] = {}
        for a,ranking in variants.items():
            logs = rows[k][a] = {}
            logs['ranking'] = ranking
            for cap in CAPS:
                if cap=='first20':
                    ids = sorted(ranking[:20],key=order)
                    text = compact(doc,ids,set())
                else:
                    box = Selection(doc,int(cap))
                    box.take(ranking)
                    text,ids = box.render(set(),order)
                    assert nt(text)<=int(cap)
                assert set(ids)<=set(pool.vectors)
                logs[cap] = dict(lines=ids,sha=digest(text),tokens=nt(text))
    return rows


def coverage(items,proposals,labels,missing):
    stats,examples,exclusion = {},{},{}
    for s in SERIES:
        selected = {ident(r):r for r in items if r['suite']==s}
        exclusion[s] = Counter(missing[k] for k in selected if k in missing)
    for cap in CAPS:
        current = stats[cap] = {}
        staged = {a:{} for a in METHODS}
        for a in METHODS:
            sums = {s:Counter() for s in SERIES}
            for r in items:
                k = ident(r)
                if k not in labels:
                    continue
                label = labels[k]
                suite = r['suite']
                req = proposals[k][a][cap]
                seen = set(req['lines'])
                hit = len(seen&label)
                success = hit==len(label)
                sums[suite].update(n=1,complete=int(success),any=int(hit>0),tokens=req['tokens'],
                                   lines=len(seen),fraction=hit/len(label))
                staged[a][k] = dict(suite=suite,bank=r['bank'],id=k,score=int(success))
            each = {s:dict(v) for s,v in sums.items()}
            count = sum(v['n'] for v in sums.values())
            current[a] = dict(n=count,details=each,rate=fmean(100*v['complete']/v['n'] for v in sums.values()),
                mean_tokens=sum(v['tokens'] for v in sums.values())/count,
                mean_lines=sum(v['lines'] for v in sums.values())/count)
        pairs = []
        for other in ('Links','Single','BM25'):
            # Identical cluster statistic over these three common-label suites.
            from types import FunctionType
            compare = FunctionType(delta_stats.__code__,{**delta_stats.__globals__,'CORE':SERIES},
                                   delta_stats.__name__,delta_stats.__defaults__)
            a = staged['Context']
            b = staged[other]
            effect = compare(a,b,'core')
            assert abs(effect['pp']-(current['Context']['rate']-current[other]['rate']))<1e-8
            pairs.append((other,effect))
        current['differences'] = dict(pairs)
        if cap=='4096':
            for k,z in staged['Context'].items():
                delta = z['score']-staged['Links'][k]['score']
                if delta:
                    examples[k] = delta
    return dict(results=stats,omitted=exclusion,cases=examples)


def run(panel):
    assert panel in ('dev','Y528')
    lockpath = ROOT/'weights.json'
    if panel=='dev':
        if not lockpath.exists():
            training_only()
        all_rows = rows_for('dev')
        scope = nullcontext()
    else:
        frozen = read(lockpath)
        assert frozen['code']==code() and frozen['features']==list(FEATURES)
        closed = read(V/'studies/Y528/done.json')
        assert frozen['at']<=closed['at']
        all_rows = rows_for('y')
        scope = bindings('y',all_rows)
    items = [r for r in all_rows if r['suite'] in SERIES]
    assert len(items)==(88 if panel=='dev' else 240)
    directory = ROOT/panel
    with scope:
        pools,books,receipts = candidates(items)
        save(directory/'inputs.json',receipts)
        if panel=='dev':
            labels,missing = truth(items,books)
            groups = partition(items)
            fits = {group:learn(pools,{k:v for k,v in labels.items() if groups[k]!=group}) for group in ('A','B')}
            bykey = {k:fits[groups[k]] for k in groups}
            weights = learn(pools,labels)
            locked = dict(code=code(),features=list(FEATURES),weights=weights,inputs=digest(receipts),
                          blank=missing,folds=fits,protocol='A held out uses B and vice versa')
            if not lockpath.exists():
                training_only()
                save(lockpath,{**locked,'at':stamp()})
            assert locked=={k:v for k,v in read(lockpath).items() if k!='at'}
        else:
            assert not pools.keys() & read(ROOT/'dev/inputs.json').keys()
            bykey = {k:frozen['weights'] for k in pools}
        proposed = propose(items,books,pools,bykey)
        save(directory/'selections.json',proposed)
        if panel!='dev':
            labels,missing = truth(items,books)
        assert len(labels)+len(missing)==len(items)
        scores = coverage(items,proposed,labels,missing)
        contrasts = scores.pop('cases')
        save(directory/'diagnosis.json',dict(labels={k:sorted(v) for k,v in labels.items()},missing=missing,
             diffs=contrasts))
        record = dict(lock=digest(read(lockpath)),selection=digest(proposed),inputs=digest(receipts),
                      audit=filehash(directory/'diagnosis.json'),**scores)
        save(directory/'report.json',record)
        print(panel,len(labels),'mapped of',len(items),'weight hash',record['lock'])
        for cap,rec in scores['results'].items():
            d = rec['differences']['Links']
            print(cap,[round(rec[a]['rate'],2) for a in METHODS],round(d['pp'],2),
                  [round(x,2) for x in d['interval']],d['win'],d['loss'])


if __name__=='__main__':
    assert __debug__
    run(sys.argv[1])
