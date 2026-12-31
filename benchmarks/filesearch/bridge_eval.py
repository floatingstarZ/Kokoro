"""B1. Inference and assessment run as separate offline commands."""
from __future__ import annotations

from collections import Counter
import argparse
import json
import math
import platform
import re
import sqlite3
import sys
import time
from statistics import mean

import numpy as np
import tiktoken

from bridge_search import ARMS, Book, COUNT, LIMIT
from fsdata import W, B, SRC, filehash, digest, save, read, stamp

HOME = W/'bridge'
LABEL = B/'expansion/mab/audit/official-fact-audit.jsonl'
PANEL = 'a2d4e8e7368fe6b26413c8fc6fa90895defd90c475451c2563948e4add527741'
AUDIT = 'b0c1d10167fa8ff4ec7ff80e3b15edbd99e1a5664fb233342abfe3fa6de46a5d'
LOCK = HOME/'freeze.json'
SEED = 519607
FILES = ('bridge-panel', 'bridge_panel.py', 'bridge_search.py', 'bridge_eval.py', 'test_bridge.py',
         'BRIDGE.md', 'run', 'fsdata.py', '../hs900_common.py')
TARGET = HOME/'blind'


def guard(event, args):
    if event.startswith('socket.'):
        raise RuntimeError('B1 offline only')
    if event == 'open' and 'official-fact-audit' in str(args[0]):
        raise RuntimeError('label access during retrieval')


def programs():
    return {n: filehash(SRC/n) for n in FILES}


def platform_id():
    return dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                numpy=np.__version__, tiktoken=tiktoken.__version__)


def records(split):
    manifest = read(HOME/'panel.json')
    details = manifest['details']
    data = read(HOME/(split+'.json'))
    assert PANEL == digest(details) == manifest['digest']
    assert details['code'] == filehash(SRC/'bridge_panel.py')
    assert details['plan'] == filehash(SRC/'BRIDGE.md')
    assert data['digest'] == digest(data['rows']) == details['parts'][split]
    assert len(data['rows']) == {'dev':24, 'check':64}[split]
    return data['rows']


def freeze(dest):
    if LOCK.exists() or TARGET.exists():
        raise RuntimeError('lock / blind result already exists')
    tag = read(dest/'inference.json')
    result = read(dest/'assessment.json')
    assert result['inference'] == filehash(dest/'inference.json') and tag['part']=='dev'
    assert tag['programs']==programs() and result['programs']==programs()
    for name, sha in programs().items():
        p = HOME/'frozen'/name.replace('../', 'parent-')
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes((SRC/name).read_bytes())
        assert filehash(p)==sha
    d = dict(at=stamp(), panel=PANEL, source=filehash(HOME/'panel.json'),
             programs=programs(), dev=dest.name, dev_report=filehash(dest/'assessment.json'),
             platform=platform_id(), primary='mh bridge minus rare; +3 / sh >= -1 / mh >= lexical', audit=AUDIT)
    save(LOCK, dict(d, lock=digest(d)))
    print(d['at'], 'B1 frozen', digest(d))


def check_lock():
    d=read(LOCK)
    lock=d.pop('lock')
    assert lock==digest(d) and d['programs']==programs() and d['panel']==PANEL
    assert d['source']==filehash(HOME/'panel.json') and d['platform']==platform_id()
    assert d['dev_report']==filehash(HOME/d['dev']/'assessment.json')
    for name, sha in d['programs'].items():
        assert filehash(HOME/'frozen'/name.replace('../', 'parent-'))==sha
    return lock


def acquire(part, dest, replay=False):
    sys.addaudithook(guard)
    if (dest/'inference.json').exists() and not replay:
        raise RuntimeError('already exists, use replay')
    lock = check_lock() if part=='check' else None
    if part=='dev' and LOCK.exists() and not replay:
        raise RuntimeError('development closed')
    rows = records(part)
    tiktoken.get_encoding('cl100k_base')
    all_results = {}
    durations, build = {}, {}
    start = stamp()
    for doc in sorted(set(x['document'] for x in rows.values())):
        a = read(HOME/'files'/(doc+'.json'))
        assert doc==digest(a['body'])==a['hash']
        t = time.perf_counter_ns()
        book = Book(a['body'])
        build[doc] = time.perf_counter_ns()-t
        try:
            for j, (rid, row) in enumerate(sorted(rows.items())):
                if row['document'] != doc:
                    continue
                question = row['text']
                res, elapsed = {}, {}
                for k in range(len(ARMS)):
                    arm = ARMS[(j+k) % len(ARMS)]
                    t = time.perf_counter_ns()
                    res[arm] = book.search(question, arm)
                    elapsed[arm] = time.perf_counter_ns()-t
                    assert res[arm]['searches']<=3 and res[arm]['tokens']<=LIMIT
                    assert len(res[arm]['output'])<=COUNT
                durations[rid] = elapsed
                all_results[rid] = dict(question=question, doc=doc, arms=res)
        finally:
            book.close()
    body = dict(programs=programs(), part=part, platform=platform_id(), panel=PANEL, lock=lock,
                rows=all_results, hash=digest(all_results))
    if replay:
        stored=read(dest/'inference.json')
        for k, v in body.items():
            assert stored[k]==v, k
        print('Reproduced queries, ranks, sources, passages and counts',part,body['hash'])
    else:
        save(dest/'inference.json', dict(body, start=start, stop=stamp(), build_ns=build, elapsed_ns=durations))
        print(part, 'sealed before label access', len(all_results), body['hash'], filehash(dest/'inference.json'))


def compare(q, arm, ref):
    scores = np.asarray([int(x['choices'][arm]['complete'])-int(x['choices'][ref]['complete']) for x in q])
    wins, losses = int(sum(scores>0)), int(sum(scores<0))
    n = len(scores)
    # Resample pairs of questions conditional on this one archive.
    dist = np.random.default_rng(SEED).choice(scores,(20000,n)).mean(axis=1)
    return dict(arm=arm, base=ref, n=n, net=wins-losses, won=wins, lost=losses, tied=n-wins-losses,
                change=(wins-losses)/n, interval=np.quantile(dist,[.025,.975]).tolist())


def p95(xs):
    return sorted(xs)[math.ceil(.95*len(xs))-1]


def assess(part, dest):
    rows=records(part)
    path=dest/'inference.json'
    raw=read(path)
    frozen=check_lock() if part=='check' else None
    assert raw['panel']==PANEL and raw['programs']==programs() and raw['lock']==frozen
    assert raw['hash']==digest(raw['rows']) and set(raw['rows'])==set(rows) and raw['part']==part
    assert filehash(LABEL)==AUDIT
    keys={x['official'] for x in rows.values()}
    labels={x['qa_pair_id']:x for line in LABEL.read_text().splitlines()
            if (x:=json.loads(line))['qa_pair_id'] in keys}
    assert len(keys)==len(labels)==len(rows)
    questions={}
    for rid, x in rows.items():
        pred=raw['rows'][rid]
        assert (pred['doc'],pred['question'])==(x['document'],x['text'])
        tag=labels[x['official']]
        support=tag['fact_ids']
        complete=bool(support) and tag['status']!='missing_edge' and tag['missing_edge'] is None
        choices={}
        for arm in ARMS:
            r=pred['arms'][arm]
            hits=[i for i in support if i in r['output']]
            choices[arm]=dict(complete=complete and hits==support, hits=hits,
                              output=len(r['output']), tokens=r['tokens'], queries=r['searches'],
                              ms=raw['elapsed_ns'][rid][arm]/1e6)
        questions[rid]=dict(source=x['source'], official=x['official'], hops=x['hops'], chain=support,
                            status=tag['status'], complete_path=complete, choices=choices)
    by={}
    for typ in ('mh','sh','all'):
        q=[v for v in questions.values() if typ=='all' or v['hops']==typ]
        stats={}
        for arm in ARMS:
            c=[v['choices'][arm] for v in q]
            stats[arm]=dict(covered=sum(v['complete'] for v in c),
                            matched=sum(v['choices'][arm]['complete'] for v in q if v['status']=='match'),
                            p95_ms=p95([v['ms'] for v in c]),
                            **{'mean_'+k:mean(v[k] for v in c) for k in ('tokens','queries','output','ms')})
        by[typ]=dict(n=len(q), labels=Counter(v['status'] for v in q), arms=stats,
                     pairs={r:compare(q,'bridge',r) for r in ARMS[:-1]})
    passed=(by['mh']['pairs']['rare']['net']>=3 and by['sh']['pairs']['rare']['net']>=-1
            and by['mh']['pairs']['lexical']['net']>=0)
    out=dict(by=by, part=part, questions=questions, inference=filehash(path), audit=AUDIT, programs=programs(),
             lock=frozen, passed=passed if part=='check' else None)
    save(dest/'assessment.json',out)
    print('record',filehash(dest/'assessment.json'),'threshold',out['passed'])
    for k, v in by.items():
        print(k, v['n'],dict(v['labels']),{a:z['covered'] for a,z in v['arms'].items()}, v['pairs']['rare'])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['infer','freeze','score','replay'])
    parser.add_argument('part',choices=['dev','check'])
    parser.add_argument('--tag',default='d1')
    a=parser.parse_args()
    if not re.fullmatch(r'd[1-9][0-9]?',a.tag):
        parser.error('dev tag like d1')
    if a.part=='check' and a.tag!='d1':
        parser.error('check has one fixed output')
    dest=HOME/a.tag if a.part=='dev' else TARGET
    if a.action=='freeze':
        if a.part!='dev':
            parser.error('only dev may be frozen')
        freeze(dest)
    elif a.action=='score':
        assess(a.part,dest)
    else:
        acquire(a.part,dest,a.action=='replay')


if __name__=='__main__':
    main()
