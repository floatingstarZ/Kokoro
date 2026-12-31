"""Balanced offline replay and break-even accounting including the index construction cost."""
from collections import defaultdict
from contextlib import nullcontext
from math import ceil
from statistics import fmean
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from pathlib import Path
import sys

import day_reuse
from ledger2 import V, OUT, read, digest, ident, entry, save, filehash, stamp
from latency import validate,metrics
import postings
from protocol import control,bindings,rows_for

SEED='q8/literal/20261231'
N=Path(__file__).resolve().parent


def design():
    files = ['POSTINGS.md','postings.py','test_postings.py','post_eval.py','day_reuse.py','latency.py']
    code = {k:filehash(N/k) for k in files}
    path = V/'proof/postings-lock.json'
    if not path.exists():
        assert not (V/'proof/postings-dev.json').exists()
        assert not (V/'studies/Y528/done.json').exists()
        save(path,dict(at=stamp(),seed=SEED,code=code))
    ref = read(path)
    assert ref['code']==code and ref['seed']==SEED
    return digest(ref)


def summarize(rows,builds=None):
    a = [fmean(z['baseline']) for z in rows]
    b = [fmean(z['postings']) for z in rows]
    waves = [fmean(v['baseline'][i]-v['postings'][i] for v in rows) for i in [0,1]]
    gain = fmean(a)-fmean(b)
    result = dict(n=len(rows),reference=metrics(a),indexed=metrics(b),saving_ms=gain,
                  saving_fraction=gain/fmean(a),rounds_ms=waves,replicated=min(waves)>0,
                  faster=sum(y<x for x,y in zip(a,b)))
    if builds:
        n = len(builds)
        setup = sum(b['ms'] for b in builds)
        result.update(views=n,build_ms=setup,storage_bytes=sum(b['bytes'] for b in builds),
                      net_ms=gain*len(a)-setup,break_even_per_view=ceil(setup/n/gain) if gain>0 else None)
    return result


def benchmark(panel):
    plan = design()
    if panel=='dev':
        folder = OUT/'experiments/Flex/dev'
        answers = read(folder/'answers.json')
        refs = answers['rows']
        assert digest(refs)==answers['digest']
        material = rows_for('dev')
        context = nullcontext()
    else:
        assert panel=='Y528'
        previous = read(V/'proof/postings-dev.json')
        assert previous['plan']==plan
        item = entry(panel,'Flex')
        folder, refs = item['folder'],item['answers']
        material = rows_for('y')
        context = bindings('y',material)
    assert set(refs)=={ident(r) for r in material}
    rows = [r for r in material if refs[ident(r)]['calls']]
    def vid(r):
        return digest([r['bank'],r['view'],r['prefix']])
    views = {vid(r):r for r in rows}
    rank = sorted(rows,key=lambda r:digest([SEED,ident(r)]))
    build = {}
    timings = {}
    proofs = {}
    started = stamp()
    with control('postings',False), context, TemporaryDirectory(dir=V) as temp:
        indices = {}
        for key,row in sorted(views.items()):
            t0 = perf_counter_ns()
            obj = postings.build(Path(temp),row)
            elapsed = (perf_counter_ns()-t0)/1e6
            indices[key] = obj
            build[key] = dict(ms=elapsed,bytes=obj.size,unique=obj.count,postings=obj.entries,
                              sha=obj.sha,source=digest(obj.source))
        for row in rank:
            k = ident(row)
            m = indices[vid(row)]
            saved = read(folder/'evidence'/(k+'.json'))
            events = []
            def check(result,fresh):
                events.append((digest(result),fresh,result[1]['eligible']))
            test = postings.prepare(m,check)(row,'active',False)
            proof = validate(row,test,refs[k],saved,True)
            assert [z[1] for z in events]==[True,False,False] and events[0][0]==events[2][0]
            proofs[k] = dict(verified=proof,merges=events)
            timings[k] = dict(view=vid(row),kind='bounded' if events[0][-1] else 'full',baseline=[],postings=[])
        print(stamp(),panel,'ok',len(views),'indices',3*len(rows),'rank checks',flush=True)
        for wave in range(2):
            for i,row in enumerate(rank):
                k = ident(row)
                actions = [('baseline',day_reuse.candidate()),('postings',postings.prepare(indices[vid(row)]))]
                if (i+wave)%2:
                    actions.reverse()
                for label,fn in actions:
                    t0 = perf_counter_ns()
                    got = fn(row,'active',False)
                    elapsed = (perf_counter_ns()-t0)/1e6
                    timings[k][label].append(elapsed)
                    saved = read(folder/'evidence'/(k+'.json'))
                    assert validate(row,got,refs[k],saved,True)==proofs[k]['verified']
            print(stamp(),panel,'order',wave+1,'complete',flush=True)
    assert not Path(temp).exists()
    summary = {'all':summarize(list(timings.values()),list(build.values()))}
    per_view = {key:summarize([x for x in timings.values() if x['view']==key],[b]) for key,b in build.items()}
    for kind in ('bounded','full'):
        subset = [x for x in timings.values() if x['kind']==kind]
        if subset:
            summary[kind] = summarize(subset)
    signature = digest([plan,proofs,{k:[v['source'],v['unique'],v['postings']] for k,v in build.items()}])
    path = V/'proof'/('postings-'+panel+'.json')
    if path.exists():
        assert read(path)['signature']==signature
    else:
        save(path,dict(started=started,ended=stamp(),plan=plan,signature=signature,summary=summary,
                       views=per_view,builds=build,timings=timings,proofs=proofs))
    print('archived',panel,read(path)['summary']['all'])


if __name__=='__main__':
    assert __debug__
    if sys.argv[1]=='freeze':
        print(design())
    else:
        benchmark(sys.argv[1])
