"""Local, read-only cost comparison with the separately executed native Hindsight control."""
import argparse
import csv
from collections import Counter
from functools import cache
from statistics import fmean
from check_times import summarize
from fsdata import SRC,D,OUT,LOCK,read,save,cases,ident,filehash,digest,sha


def ledger(p):
    with p.open(newline='') as fp:
        return list(csv.DictReader(fp))


def usage(rows):
    seconds=[float(r['seconds']) for r in rows if r['seconds']]
    inputs=sum(int(r['input'] or 0) for r in rows)
    outputs=sum(int(r['output'] or 0) for r in rows)
    return dict(attempts=len(rows),missing=sum(not r['input'] for r in rows),
                failures=sum(r['status']!='ok' for r in rows),input=inputs,output=outputs,
                cached=sum(int(r['cached'] or 0) for r in rows),tokens=inputs+outputs,
                cumulative_seconds=round(sum(seconds),3))


@cache
def intake():
    area=D/'audit/native'
    http=read(area/'http.json')
    native=read(area/'native.json')
    assert http['ledger']==filehash(area/'http.csv')
    assert native['ledgers']['queries']==filehash(area/'queries.csv')
    assert native['manifest']==http['manifest']
    raw=ledger(area/'http.csv')
    assert len({r['attempt'] for r in raw})==len(raw)
    retain=[r for r in raw if r['suite']!='initialize']
    assert Counter(r['suite'] for r in retain if r['status']=='ok')==http['successful']
    queries={x['suite']+'__'+x['qid']:x for x in ledger(area/'queries.csv')}
    assert len(queries)==900
    sample=cases('all')
    for r in sample:
        v=queries[ident(r)]
        assert (v['bank'],v['prefix'],int(v['view']))==(r['bank'],r['prefix'],r['view'])
        assert float(v['elapsed'])>=0 and v['query_truncated'] in ('False','True')
    assert sum(not int(v['final']) for v in queries.values())==native['empty']
    assert {x['qid'] for x in queries.values() if x['query_truncated']=='True'}==set(native['truncated_queries'])
    stats=read(OUT/'index-audit.json')['totals']
    assert native['documents']==stats['files']
    perf=OUT/'index'/filehash(SRC/'library.py')[:12]/'perf-1798631442410589000.json'
    builds=read(perf)
    assert len(builds)==stats['banks'] and {b['bank'] for b in builds}=={r['bank'] for r in sample}
    for attr,alias in (('rows','lines'),('n','files'),('tokens','tokens'),('views','snapshots')):
        assert sum(x[attr] for x in builds)==stats[alias]
    suites={}
    for s in sorted(native['counts']):
        qs=[v for v in queries.values() if v['suite']==s]
        assert len(qs)==native['counts'][s]
        suites[s]=dict(n=len(qs),banks=len({x['bank'] for x in qs}),
                       empty=sum(not int(x['final']) for x in qs),
                       truncated=sum(x['query_truncated']=='True' for x in qs),
                       native_retain=usage([x for x in retain if x['suite']==s]),
                       recall_seconds=summarize([float(x['elapsed']) for x in qs]),
                       file_seconds=round(sum(b['secs'] for b in builds if b['suite']==s),3))
    totals=usage(raw)
    files=dict(**stats,cumulative_seconds=round(sum(z['secs'] for z in builds),3),model_calls=0)
    report=dict(queries=len(queries),file_index=files,by_suite=suites,native_with_init=totals,
                native_retain=usage(retain),native_init=usage([x for x in raw if x['suite']=='initialize']),
                recall_seconds=summarize([float(x['elapsed']) for x in queries.values()]),
                references=dict(files=filehash(perf),index=filehash(OUT/'index-audit.json'),
                                recall=native['ledgers']['queries'],http=http['ledger'],
                                native=filehash(area/'native.json')))
    return report,queries


def model_cost(base,stage,keys):
    billed=Counter()
    for key in keys:
        c=read(base/stage/'calls'/(key+'.json'))
        assert digest(c['spec'])==key and c['digest']==digest(c['attempts'])
        assert c['attempts'][-1]['status']=='ok'
        billed['calls']+=1
        for attempt in c['attempts']:
            billed['attempts']+=1
            billed['seconds']+=attempt['wall']
            billed['tokens']+=attempt.get('usage',{}).get('totalTokens',0)
            billed['missing']+=int(not attempt.get('usage'))
    return billed


@cache
def native():
    """Use native scores only once the other runner and our own frame replay have both sealed."""
    from mirror_native import rowmap,QA
    from reader import prompt
    report,index=intake()
    meta=read(D/'result/summary.json')
    checked=read(OUT/'peer/native.json')
    assert meta['ledger']==filehash(D/'result/ledger.csv') and meta['panel']==filehash(LOCK)
    for op in ('answers','scores'):
        assert filehash(QA/(op+'.json'))==meta[op]==checked['files'][op+'.json']
    answers=rowmap(QA/'answers.json')
    judgments=rowmap(QA/'scores.json')
    records={}
    template={}
    for r in cases('all'):
        k=ident(r);a=answers[k];s=judgments[k]
        ctx=read(QA/'contexts'/r['suite']/(a['id']+'.json'))['text']
        assert sha(ctx.encode())==a['context']==s['context']
        assert a['recall']==index[k]['recall_sha']
        # A synthetic token occupies the empty memory slot for a literal, byte-level check.
        msg,contract=prompt(r,ctx,'standard')
        normalized,contract2=prompt(r,'<EVIDENCE>','standard')
        assert contract==contract2
        assert normalized.count('<EVIDENCE>')==1 and normalized.replace('<EVIDENCE>',ctx)==msg
        template[k]=digest([normalized,contract])
        rc=model_cost(QA,'infer',a['keys'])
        jc=model_cost(QA,'judge',s['keys'])
        records[k]=dict(infer=rc,judge=jc,memory=a['memory'],recall=float(index[k]['elapsed']))
    for stage in ('infer','judge'):
        summed=sum((row[stage] for row in records.values()),Counter())
        c=meta['cost'][stage]
        assert summed['attempts']==c['calls'] and summed['tokens']==c['total']
    assert report['native_with_init']['tokens']==meta['cost']['retain']['total']
    return records,template


def same_prompt(split):
    records,native_templates=native()
    ids={ident(r) for r in cases(split)}
    parts=('dev','test') if split=='all' else (split,)
    refs={}
    for part in parts:
        file=OUT/'analysis'/f'template-{part}-OLite8-OF8-OFlex.json'
        if not file.exists():
            continue
        data=read(file)
        assert data['digest']==digest(data['rows']) and not data['diff']
        names={'OLite8','OF8','OFlex'}
        for k,tests in data['rows'].items():
            assert set(tests)==names and set(tests.values())=={native_templates[k]},k
        refs.update({k:native_templates[k] for k in data['rows']})
    assert refs.keys()<=ids and ids<=records.keys()
    selected=[records[k] for k in sorted(ids)]
    values={}
    for task in ('infer','judge'):
        cost=sum((v[task] for v in selected),Counter())
        values[task]=dict(calls=cost['calls'],tokens=cost['tokens'],attempts=cost['attempts'],
                          missing=cost['missing'],seconds=summarize([x[task]['seconds'] for x in selected]),
                          average_tokens=round(cost['tokens']/len(ids),3))
    return dict(n=len(ids),template_matches=len(refs),template_hash=digest(refs),**values,
                memory=round(fmean(x['memory'] for x in selected),3),
                recall=summarize([v['recall'] for v in selected]),
                with_judge_tokens=round(sum(v['tokens'] for v in values.values())/len(ids),3))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--matched',action='store_true')
    a=p.parse_args()
    pkg=intake()[0]
    save(OUT/'analysis'/'native-index-shared.json',pkg)
    print('File index',pkg['file_index'])
    print('Native retain',pkg['native_retain'])
    print('Native recall',pkg['recall_seconds'])
    if a.matched:
        for sp in ('dev','test','all'):
            h=same_prompt(sp)
            print(sp,h['template_matches'],h['n'],h['memory'],h['with_judge_tokens'])
            if h['n']==h['template_matches']:
                save(OUT/'analysis'/('native-same-prompt-'+sp+'.json'),h)
