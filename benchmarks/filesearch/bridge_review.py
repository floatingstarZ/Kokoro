"""Independent B1 recount. Read the original archive, search outputs and the authors' audit.
No import of either the retrieval or the scoring program."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import ceil, comb
from pathlib import Path
from statistics import mean

import tiktoken

ROOT=Path(__file__).resolve().parents[2]
HOME=ROOT/'.kokoro/shared/workspace/memory-research/fs900/bridge'
LABEL=ROOT/'.kokoro/benchmarks/expansion/mab/audit/official-fact-audit.jsonl'
LOCK='f5be61f217c210569cd983df04725cda82dfcb1221457f256753378c0c249b28'
SCORE='86e429d58d45fd33d8de5dc702660b7ac80b39f89c33188ef6a525b0a556e46e'
ARMS=('lexical','latest','rare','bridge')


def checksum(p):
    return sha256(p.read_bytes()).hexdigest()


def stable(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def compute():
    frozen=read(HOME/'freeze.json')
    assert frozen.pop('lock')==LOCK==stable(frozen)
    assert checksum(LABEL)==frozen['audit']
    for name, expected in frozen['programs'].items():
        assert checksum(HOME/'frozen'/name.replace('../','parent-'))==expected
    panel=read(HOME/'panel.json')
    assert panel['digest']==stable(panel['details'])==frozen['panel']
    dev, test=[read(HOME/(part+'.json'))['rows'] for part in ('dev','check')]
    assert dict(dev=stable(dev),check=stable(test))==panel['details']['parts']
    assert len({x['text'].strip().casefold() for x in [*dev.values(),*test.values()]})==88
    assert len({x['document'] for x in test.values()})==1
    doc=next(iter(test.values()))['document']
    corpus=read(HOME/'files'/(doc+'.json'))['body']
    assert stable(corpus)==doc
    lines=corpus.splitlines()[1:]
    assert len(lines)==18332
    labels={a['qa_pair_id']:a for a in map(json.loads,LABEL.read_text().splitlines())}
    enc=tiktoken.get_encoding('cl100k_base')
    inference=HOME/'blind/inference.json'
    result=HOME/'blind/assessment.json'
    assert checksum(result)==SCORE
    raw, rep=read(inference), read(result)
    assert raw['hash']==stable(raw['rows'])
    assert raw['lock']==rep['lock']==LOCK and checksum(inference)==rep['inference']
    assert raw['programs']==rep['programs']==frozen['programs']
    assert frozen['at']<=raw['start']<=raw['stop']
    assert raw['rows'].keys()==test.keys()==rep['questions'].keys()
    report={}
    for group in ('mh','sh','all'):
        ids=[i for i, q in test.items() if group=='all' or q['hops']==group]
        assert len(ids)==(64 if group=='all' else 32)
        scores=defaultdict(dict)
        budget=defaultdict(list)
        failures=Counter()
        label_status=Counter()
        length=defaultdict(Counter)
        for i in ids:
            d=test[i]
            got=raw['rows'][i]
            gold=labels[d['official']]
            chain=gold['fact_ids']
            status=gold['status']
            assert chain and status in {'match','different','missing_edge'}
            assert (gold['missing_edge'] is None)==(status!='missing_edge')
            assert got['question']==d['text'] and got['doc']==doc
            assert rep['questions'][i]['status']==status
            label_status[status]+=1
            for arm in ARMS:
                z=got['arms'][arm]
                selected=z['output']
                assert len(selected)==len(set(selected))<=12
                text='\n'.join(lines[j] for j in selected)
                assert z['text']==text and len(enc.encode_ordinary(text))==z['tokens']<=512
                assert len(z['trace'])==z['searches']<= (3 if arm in ('rare','bridge') else 1)
                assert all(len(t['hits'])<=64 for t in z['trace'])
                budget[arm].append((len(selected),z['tokens'],z['searches'],raw['elapsed_ns'][i][arm]/1e6))
                success=status!='missing_edge' and set(chain).issubset(selected)
                assert success==rep['questions'][i]['choices'][arm]['complete']
                scores[arm][i]=success
                if status=='match':
                    length[str(len(chain))][arm]+=int(success)
                    if arm=='bridge':
                        length[str(len(chain))]['n']+=1
                if arm=='bridge' and not success:
                    if status!='match':
                        failures[status]+=1
                    else:
                        missing=next(n for n in chain if n not in selected)
                        if any(missing in g for g in z['groups']):
                            key='not_packed'
                        elif any(any(n==missing for n,score in t['hits']) for t in z['trace']):
                            key='rewritten'
                        else:
                            key='absent_from_candidates'
                        failures[key]+=1
        arms={}
        summary=rep['by'][group]
        assert label_status==summary['labels']
        for arm in ARMS:
            n=sum(scores[arm].values())
            matched=sum(v for i,v in scores[arm].items() if labels[test[i]['official']]['status']=='match')
            vals=budget[arm]
            b=dict(mean_output=mean(t[0] for t in vals),mean_tokens=mean(t[1] for t in vals),
                   mean_queries=mean(t[2] for t in vals),mean_ms=mean(t[3] for t in vals),
                   p95_ms=sorted(t[3] for t in vals)[ceil(.95*len(vals))-1])
            arms[arm]=dict(b,covered=n,matched=matched)
            assert arms[arm]==summary['arms'][arm]
        w=sum(scores['bridge'][i] and not scores['rare'][i] for i in ids)
        l=sum(scores['rare'][i] and not scores['bridge'][i] for i in ids)
        hits=w+l
        p=min(1, 2*sum(comb(hits,j) for j in range(min(w,l)+1))/2**hits)
        c=summary['pairs']['rare']
        assert (w,l,w-l,len(ids)-w-l)==(c['won'],c['lost'],c['net'],c['tied'])
        assert sum(failures.values())==len(ids)-arms['bridge']['covered']
        report[group]=dict(n=len(ids),labels=label_status,arms=arms,lengths=length,misses=failures,
                           paired=c,exact_pair_p=p)
    return dict(outcomes=report,lock=LOCK,score=SCORE,inference=checksum(inference),audit=frozen['audit'],
                build_ms=raw['build_ns'][doc]/1e6,review=checksum(Path(__file__)),
                codes=[test[i]['official'] for i in test if i.startswith(('468250','5e7003'))])


def check():
    rec=compute()
    target=HOME/'recount.json'
    if not target.exists():
        with target.open('x') as f:
            json.dump(rec,f,sort_keys=True,indent=2)
    assert read(target)==rec
    m=rec['outcomes']['mh']
    print('B1 recount',checksum(target),m['misses'],m['lengths'],m['exact_pair_p'])
    return rec


if __name__=='__main__':
    check()
