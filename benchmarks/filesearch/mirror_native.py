"""Read-only check of the other independently executed Hindsight run. No inference or requests."""
import logging,math
from fsdata import *
from grade import keys_for,core_job,mab_jobs,ms,ex,summarize
from reader import prompt
from compare import sealed,ledger
from audit_eval import check_mab
from fscall import PROFILE,m
import mini700_io
from statistics import fmean
from library import nt
QA=D/'qa'
def rowmap(file):
    vals=sealed(file);out={v['suite']+'__'+v['id']:v for v in vals}
    assert len(vals)==len(out)==900
    return out
def validate_response(row,stage,key,role,text,schema,bill):
    model=m.READER if stage=='infer' else m.JUDGE
    q=row['q']
    spec=dict(model=model,schema=schema,input=sha(text.encode()),profile=PROFILE,cli=m.a.m.CLI,
              amb=m.a.upstream.SHA,effort='high',stage=stage,suite=row['suite'],qid=q['id'],part=role,prefix=row['prefix'])
    assert digest(spec)==key,(stage,role,key)
    rec=read(QA/stage/'calls'/(key+'.json'))
    assert rec['spec']==spec and digest(rec['attempts'])==rec['digest']
    calls=rec['attempts'];assert 1<=len(calls)<=2
    for i,z in enumerate(calls,1):
        mini700_io.verify_frames(QA/stage/'raw'/key/str(i),z,spec)
        bill.update(attempts=1,wall=z['wall'])
    z=calls[-1];assert z['status']=='ok'
    assert z['meta']['ephemeral'] and z['meta']['isolated'] and z['meta']['effort']==spec['effort'] and z['meta']['model']==model
    assert not any(z['meta'][k] for k in ['memory','skills','mcp'])
    bill.update(calls=1);bill.update(z['usage'])
    return z['output']
def inspect():
    logging.getLogger('memory_bench.dataset.beam').setLevel(logging.WARNING)
    assert any((OUT/'locks').glob('*.time.json'))
    cases0=cases('all');inp={ident(r):r for r in cases0}
    ans=rowmap(QA/'answers.json');votes=rowmap(QA/'scores.json')
    assert inp.keys()==ans.keys()==votes.keys()
    for stage,log in [('infer','answers'),('judge','scores')]:
        meta=read(QA/stage/'manifest.json')
        assert meta['panel']==filehash(LOCK) and read(QA/(log+'.json'))['manifest']==digest(meta)
        assert digest(meta)==read(QA/stage/'start.json')['manifest']
        if stage=='judge':assert meta['source']==read(QA/'answers.json')['digest']
    gold=keys_for(cases0);counters=defaultdict(Counter)
    result={};mab={}
    for k,r in inp.items():
        a=ans[k];s=r['suite'];qid=r['q']['id'];v=votes[k]
        assert a['prefix']==r['prefix']==v['prefix'] and a['bank']==r['bank']==v['bank'] and a['view']==v['view']==r['view']
        assert not a.get('invalid') and not v.get('invalid')
        archived=read(QA/'contexts'/s/(qid+'.json'));body=archived['text']
        src=D/'banks'/r['bank']/('view-%03d'%r['view'])/'recall'/(qid+'.json')
        assert filehash(src)==archived['recall']==a['recall'] and read(src)['request']['query']==r['q']['retrieval']
        assert sha(body.encode())==a['context']==v['context'] and a['memory']==archived['tokens']
        assert a['keys']==[v['reader']]
        msg,schema=prompt(r,body,'standard')
        actual=validate_response(r,'infer',a['keys'][0],'answer',msg,schema,counters['infer'])
        reply=actual['choice'].strip().strip('(). ').lower() if s=='replay' else actual['answer']
        assert reply==a['answer']
        if s=='meme':r['q']['native']=body
        counters['memory'].update(total=nt(body),reported=a['memory'],empty=int(not body))
    blind={r['q']['id']:r['q'] for r in cases0 if r['suite']=='meme'}
    mr=ms.reader_requests(blind,{q:x['native'] for q,x in blind.items()})
    mk={q:gold['meme__'+q] for q in blind}
    ma={q:dict(answer=ans['meme__'+q]['answer'],request_sha256=mr[q]['request_sha256']) for q in blind}
    tasks=ms.judge_requests(blind,mk,mr,ma);judges={}
    for k,r in inp.items():
        a=ans[k];s=r['suite'];qid=r['q']['id'];v=votes[k];g=gold[k];answer=a['answer']
        if s in CORE:
            jobs=core_job(r,answer,g) if a['memory'] else []
        elif s=='mab':jobs=mab_jobs(g,answer)
        elif qid in tasks:
            shape=ex.schema(results=dict(type='array',items=ex.schema(value=ex.TEXT,present=ex.BOOL)),reason=ex.TEXT) if g['task']=='Agg' else ex.schema(correct=ex.BOOL,reason=ex.TEXT)
            jobs=[('judgment',tasks[qid]['input'],shape)]
        else:jobs=[]
        assert [j[0] for j in jobs]==v['roles']
        out={role:validate_response(r,'judge',key,role,text,schema,counters['judge']) for key,(role,text,schema) in zip(v['keys'],jobs,strict=True)}
        if s in CORE:
            if not a['memory']:score=0
            elif s=='replay':score=int(answer==g['answers'][-1].lower().strip('(). '))
            elif s=='beam':score=fmean(u['score'] for u in out.values())
            else:score=out['0']['correct']
            assert math.isclose(v['score'],score,abs_tol=1e-10)
        elif s=='mab':
            mab[k]=dict(source=g['source'],replies=out,score=v['score'],gold=g['gold'],answer=answer,points=len(g.get('keypoints',[])))
        elif out:
            judges[qid]=dict(output=out['judgment'],request_sha256=tasks[qid]['request_sha256'])
        result[k]=dict(query=r['q']['id'],reader=a['keys'][0],judges=v['keys'],rank=a['recall'],score=v['score'])
    mrpt=ms.score(blind,mk,mr,ma,judges)
    for q in mk:assert votes['meme__'+q]['score']==mrpt['rows'].get(q,{}).get('correct')
    brpt=check_mab(mab)
    official=summarize(ledger('native','all'))
    assert math.isclose(brpt['macro'],official['scores']['mab'],abs_tol=1e-10)
    receipt=dict(n=len(result),conditions=dict(reader=m.READER,judge=m.JUDGE,profile=PROFILE,amb=m.a.upstream.SHA),
        report=official,calls=counters,lookup=digest(result),files={name:filehash(QA/name) for name in ['answers.json','scores.json']})
    save(OUT/'peer'/'native.json',receipt)
    print('paired native verified',digest(receipt),official['scores'],counters)
if __name__=='__main__':inspect()
