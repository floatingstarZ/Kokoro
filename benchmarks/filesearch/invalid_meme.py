"""Complete S4state's censored MEME dev row without imputing a model response or retrying."""
import functools,sys
from grade import keys_for,extension_jobs,batch,owner,ex,ms,summarize,outputs,read_answers
from fsdata import *
from engine import code
from fscall import make_spec,call,verify
import s4state,graphcost
def recover(live=False):
    f=outputs('S4state','dev');rows=cases('dev','meme');man=read(f/'manifest.json')
    assert code(s4state)==man['source'] and digest(rows)==man['rows']
    answers={};invalid=set()
    for r in rows:
        k=ident(r);p=f/'inference'/(k+'.json')
        info,text,schema=s4state.prepare(r,'active',False)
        ev=read(f/'evidence'/(k+'.json'));assert ev['body']==info['body'] and ev['trace']==info['trace']
        spec=make_spec('reader',text,schema,r,'answer');key=digest(spec);base=OUT/'rpc/reader'
        attempts=verify(base,key,spec)
        if attempts[-1]['status']=='ok':
            rec=read(p)
            assert rec['key']==key and rec['answer']==attempts[-1]['output']['answer'] and rec['context']==digest(ev)
        else:
            assert len(attempts)==2 and all(x['status']=='failed' and x['code']=='text' for x in attempts)
            for i in (1,2):
                raw=read(base/'raw'/key/str(i)/'response.json')
                assert json.loads(raw['params']['item']['text'])==dict(answer='')
            invalid.add(k)
            rec=dict(suite='meme',id=r['q']['id'],bank=r['bank'],view=r['view'],prefix=r['prefix'],context=digest(ev),
                     answer='',invalid=True,attempts=2,key=key,calls=ev['trace']['calls'],memory=ev['memory_tokens'],preview=ev['trace']['preview'])
            save(p,rec)
        answers[k]=rec
    assert len(invalid)==1
    envelope=dict(rows=answers,experiment=digest(man),digest=digest(answers))
    save(f/'answers.json',envelope)
    if not (f/'end.json').exists():save(f/'end.json',dict(at=stamp(),sha=digest(envelope)))
    assert read_answers(f)[0]==answers
    # Gold only enters here, after the complete answer ledger is sealed.
    keys=keys_for(rows);subset=[r for r in rows if ident(r) not in invalid]
    _,_,_,_,jobs=extension_jobs(subset,answers,keys)
    def judge(r):
        k=ident(r);qid=r['q']['id'];g=keys[k]
        rec=dict(calls={},out={},answer=answers[k]['key'])
        if qid in jobs:
            schema=ex.schema(results=dict(type='array',items=ex.schema(value=ex.TEXT,present=ex.BOOL)),reason=ex.TEXT) if g['task']=='Agg' else ex.schema(correct=ex.BOOL,reason=ex.TEXT)
            key,z,_=call('judge',jobs[qid]['input'],schema,r,'judgment',live,functools.partial(ex.validate,g,'judgment'))
            rec.update(calls=dict(judgment=key),out=dict(judgment=z))
        save(f/'judgments'/(k+'.json'),rec)
        return rec
    judged=batch('judge-invalid-S4state',rows,judge)
    passed={}
    for k,g in keys.items():
        if k in invalid:passed[k]=False
        elif g['task']=='ER':passed[k]=ms.exact(next(iter(g['entity_values'].values())),answers[k]['answer'])
        else:passed[k]=ms.decision(g,judged[k]['out']['judgment'])
    ledger={}
    for r in rows:
        k=ident(r);g=keys[k];score=None
        if g['phase']=='after':
            assert bool(g['before_id'])==(g['task'] in ms.GATED)
            score=passed[k] and (g['before_id'] is None or passed['meme__'+g['before_id']])
        ledger[k]=dict(suite='meme',id=r['q']['id'],bank=r['bank'],view=r['view'],split='dev',score=score,reader=answers[k]['key'],
            judge=judged[k]['calls'],phase=g['phase'],task=g['task'],invalid=k in invalid)
    report=summarize(ledger)
    save(f/'scores.json',dict(digest=digest(ledger),answers=digest(answers),rows=ledger,report=report,invalid=sorted(invalid),rule='both blank, score=0 before applying gates'))
    print('coverage',len(rows)-len(invalid),len(rows),'invalid',invalid,report,graphcost.extract(f))
if __name__=='__main__':
    with owner():recover('--run' in sys.argv)
