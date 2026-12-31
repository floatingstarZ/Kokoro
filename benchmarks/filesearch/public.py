"""Reference rows for the same question IDs. The upstream Reader, retrieval and grader differ."""
from fsdata import *
from codex_amb import blob,SHA
from statistics import fmean
from collections import Counter
from confirm_panel import confirm
from compare import summarize
def public(split):
    items=confirm()['items'] if split=='confirm' else cases(split)
    if split!='dev':assert any((OUT/'locks').glob('*.time.json')), 'freeze both designs first'
    ledger={};summary={}
    for s,z in read(HERE/'mini700.lock.json')['panels'].items():
        spec=z['refs'][2];pub,ref=blob(spec['path'])
        assert spec==ref and not pub['oracle'] and pub['answer_llm']=='gemini:gemini-3.1-pro-preview'
        assert pub['judge_llm']=='gemini:gemini-2.5-flash-lite'
        rows={x['query_id']:x for x in pub['results']};assert len(rows)==pub['total_queries']
        def value(x):
            v=x['score'] if s=='beam' else x['correct']
            assert 0<=v<=1
            return float(v)
        ids=[r for r in items if r['suite']==s]
        for r in ids:
            k=ident(r);qid=r['q']['id'];rec=rows[qid]
            assert r['q']['query']==rec['query']
            ledger[k]=dict(id=qid,suite=s,score=value(rec),bank=r['bank'],split=r['split'])
        summary[s]=dict(model=pub['answer_llm'],judge=pub['judge_llm'],mode=pub['mode'],ref=ref,n=len(ids),
                        full=None if split=='dev' else fmean(value(x) for x in rows.values()),N=len(rows),revision=SHA)
    result=dict(summary=summary,report=summarize(ledger),rows=ledger,digest=digest(ledger))
    save(OUT/'public'/(split+'.json'),result)
    return result
if __name__=='__main__':
    for s in sys.argv[1:]:
        x=public(s);print(s,x['report']['scores'],{k:z['full'] for k,z in x['summary'].items()})
