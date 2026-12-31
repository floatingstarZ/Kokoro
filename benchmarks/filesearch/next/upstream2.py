"""Read pinned public records locally only after all held-out inferences and scores have closed."""
from ledger2 import *
from reserve import load
from codex_amb import blob,SHA
def upstream():
    dest=V/'studies/Y528'
    receipt=read(dest/'done.json')
    lock=read(dest/'lock.json')
    rows=load('y')['items']
    assert receipt['lock']==digest(lock)==read(V/'proof/y-once.json')['digest']
    assert lock['inputs']['items']==digest(rows) and len(rows)==528
    assert set(receipt['receipts'])==set(lock['arms'])
    for a in lock['arms']:entry('Y528',a)
    ledger={}; summary={}
    specfile=HERE/'mini700.lock.json'
    for s,z in read(specfile)['panels'].items():
        spec=z['refs'][2]
        pub,ref=blob(spec['path'])
        assert spec==ref and not pub['oracle']
        assert pub['answer_llm']=='gemini:gemini-3.1-pro-preview' and pub['judge_llm']=='gemini:gemini-2.5-flash-lite'
        pool={x['query_id']:x for x in pub['results']}
        assert len(pool)==pub['total_queries']==len(pub['results'])
        def score(x):
            raw=x['score'] if s=='beam' else x['correct']
            assert 0<=raw<=1
            return float(raw)
        chosen=[r for r in rows if r['suite']==s]
        assert len(chosen)==80
        for r in chosen:
            k=ident(r)
            src=pool[r['q']['id']]
            assert k not in ledger and src['query']==r['q']['query']
            ledger[k]=dict(suite=s,score=score(src),id=r['q']['id'],bank=r['bank'])
        summary[s]=dict(n=len(chosen),N=len(pool),full=fmean(map(score,pool.values())),
                        matched=fmean(ledger[ident(r)]['score'] for r in chosen),
                        model=pub['answer_llm'],judge=pub['judge_llm'],mode=pub['mode'],ref=ref)
        del src,pool,pub
    assert set(summary)==set(CORE) and len(ledger)==400
    assert sum(s['N'] for s in summary.values())==5032
    result=dict(lock=digest(receipt),ref=SHA,source=filehash(specfile),summary=summary,rows=ledger,digest=digest(ledger),
                means={k:fmean(v[k] for v in summary.values()) for k in ('full','matched')})
    save(V/'proof/upstream.json',result)
    print('AMB',SHA,digest(result))
    for k in ['full','matched']:print(k,*[round(100*summary[s][k],3) for s in CORE],round(result['means'][k]*100,3))
    return result
if __name__=='__main__':upstream()
