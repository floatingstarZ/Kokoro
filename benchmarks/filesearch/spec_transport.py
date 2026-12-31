"""Frozen Spec test only. Seven exact failed inference keys, never sent again. No invented reader data."""
from collections import Counter
from statistics import fmean
from functools import partial
import engine, grade
from fscall import verify
from fsdata import OUT,CORE,read,save,digest,ident,filehash,stamp
from spec_checkpoint import ROOT,FOLDER,replay_missing
from paused import judge_parts
from incident_score import failures as judge_failures,matched

CHECKPOINT='5a78d64b473b6a084b7b9b2d678ed331c0eb1ec1d8017af86a8ae854ed2db589'
SUPPLEMENT=OUT/'proof/transport-v2.json'
EXEC=engine.execute


def unavailable():
    snap=read(ROOT/'checkpoint.json')
    assert digest(snap)==CHECKPOINT
    failed={uid:v for uid,v in snap['pending'].items() if v['attempts']==2}
    assert len(failed)==7
    for uid,v in failed.items():
        key=v['key'];base=OUT/'rpc'/v['stage']
        rec=read(ROOT/'calls'/(key+'.json'))
        assert rec==read(base/'calls'/(key+'.json')) and rec['spec']['benchmark']+'__'+rec['spec']['id']==uid
        attempts=verify(base,key,rec['spec'])
        assert len(attempts)==2 and all(x['status']=='failed' and x['code']=='workspace routing discovery failed'
             and 'usage' not in x and 'output' not in x and set(x['frames'])=={'failure','request'} for x in attempts)
    return failed


def missing_record(row,v):
    assert v['attempts']==2
    ev=replay_missing(row,v)
    if ev is None:
        assert v['stage']=='search' and v['search'][-1]==v['key']
        ev=dict(body='',memory_tokens=0,prefix=row['prefix'],
                trace=dict(calls=v['search'],ids=[],unavailable=v['key'],preview=0))
        reader=None
    else:
        assert v['stage']=='reader' and v['search']==ev['trace']['calls']
        reader=v['key']
    a=dict(suite=row['suite'],id=row['q']['id'],bank=row['bank'],view=row['view'],prefix=row['prefix'],
           context=digest(ev),answer=None,key=reader,calls=v['search'],memory=ev['memory_tokens'],
           preview=ev['trace']['preview'],invalid=True,failed_inference=v['key'],failed_stage=v['stage'])
    return ev,a


def execute(row,folder,method,mode,live,*,terminal):
    assert folder==FOLDER and method.__name__=='special' and mode=='active'
    uid=ident(row)
    if uid not in terminal:
        return EXEC(row,folder,method,mode,live)
    ev,rec=missing_record(row,terminal[uid])
    save(folder/'evidence'/(uid+'.json'),ev)
    save(folder/'inference'/(uid+'.json'),rec)
    return rec


def meme_report(all_keys,extensions,judgments,absent):
    """Keep valid judgments on the other side of a damaged MEME pair. Score complete pairs upstream."""
    ms=grade.ms
    blind,gold,readers,answers,requests=extensions
    assert set(all_keys)-set(gold)<=absent and set(gold)<=set(all_keys)
    assert absent<=set(all_keys)
    replies={k:dict(output=judgments['meme__'+k]['out']['judgment'],request_sha256=v['request_sha256'])
             for k,v in requests.items() if k not in absent}
    damaged={}
    skip=set(absent)
    for k,ref in all_keys.items():
        if ref['phase']!='after':continue
        pre=ref['before_id']
        if pre is not None:
            assert ref['task'] in ms.GATED and all_keys[pre]['phase']=='before'
            assert all(ref[t]==all_keys[pre][t] for t in ('task','episode','hop'))
            assert list(ref['entity_values'])==list(all_keys[pre]['entity_values'])
        if k in absent or pre in absent:
            damaged[k]=pre
            skip.add(k)
            if pre:skip.add(pre)
    def keep(obj):
        return {k:v for k,v in obj.items() if k not in skip}
    ans=ms.score(*(keep(obj) for obj in (blind,gold,readers,answers,replies)))
    def passed(k):
        if k is None or k in absent:return None
        if gold[k]['task']=='ER':
            return ms.exact(next(iter(gold[k]['entity_values'].values())),answers[k]['answer'])
        return ms.decision(gold[k],ms.response(replies[k],requests[k],'output'))
    for k,pre in damaged.items():
        t=all_keys[k]['task']
        ans['rows'][k]=dict(task=t,before_id=pre,before_pass=passed(pre),after_pass=passed(k),
               pass_type='technical_failure',invalid=True,correct=False)
        ans['tasks'][t]['n']+=1
        if pre:ans['gates'][t]['technical_failure']+=1
    assert set(ans['rows'])=={k for k,v in all_keys.items() if v['phase']=='after'}
    return ans


def score(folder,live,lanes):
    assert folder==FOLDER
    sealed,manifest=grade.read_answers(folder)
    trial=manifest['trial']
    rows=grade.cases('test',trial['only'])
    assert digest(rows)==manifest['rows'] and sealed.keys()=={ident(r) for r in rows}
    terminal=unavailable()
    assert {k:v['failed_inference'] for k,v in sealed.items() if v.get('invalid')}=={k:v['key'] for k,v in terminal.items()}
    # Labels are opened only below this point, after every inference or its failure is sealed.
    golds=grade.keys_for(rows)
    extensions=grade.extension_jobs([r for r in rows if ident(r) not in terminal],sealed,golds)
    requests=extensions[-1]
    known=judge_failures()
    def one(r):
        uid=ident(r)
        a=sealed[uid];g=golds[uid]
        item=dict(calls={},out={},answer=a['key'])
        if uid in terminal:
            assert a['answer'] is None and a['failed_inference']==terminal[uid]['key']
            item['unanswered']=terminal[uid]['key']
        else:
            jobs=judge_parts(r,a['answer'],g,requests)
            failed=matched(r,jobs,known)
            if failed:item['failed']=failed
            for part,txt,schema in jobs:
                if part in failed:
                    item['calls'][part]=failed[part]
                    continue
                check=partial(grade.ex.validate,g,part) if r['suite'] not in CORE else None
                key,reply,_=grade.call('judge',txt,schema,r,part,live,check)
                assert key not in known
                item['calls'][part]=key
                item['out'][part]=reply
        save(folder/'judgments'/(uid+'.json'),item)
        return item
    finished=grade.batch('judge-'+trial['name'],rows,one,lanes)
    lost={k:j['failed'] for k,j in finished.items() if 'failed' in j}
    save(folder/'spec-transport.json',dict(checkpoint=CHECKPOINT,code=filehash(SUPPLEMENT),
        answers=digest(sealed),unanswered=terminal,missing_judgments=lost))
    meme_rows={r['q']['id']:golds[ident(r)] for r in rows if r['suite']=='meme'}
    missing={k.split('__',1)[1] for k in set(lost)|set(terminal) if k.startswith('meme__')}
    meme=meme_report(meme_rows,extensions,finished,missing)
    save(folder/'meme.json',meme)
    assert not any(k.startswith('mab__') for k in set(lost)|set(terminal))
    mab=grade.score_mab(rows,sealed,golds,finished)
    save(folder/'mab.json',mab)
    ledger={}
    for r in rows:
        k=ident(r);g=golds[k];s=r['suite'];qid=r['q']['id'];a=sealed[k];out=finished[k]['out'];more={}
        if s=='meme':
            z=meme['rows'].get(qid,{})
            v=z.get('correct')
            more.update(phase=g['phase'],task=g['task'])
            if z.get('invalid') and k not in lost and k not in terminal:
                assert 'meme__'+z['before_id'] in terminal
                more['missing_gate']=z['before_id']
        elif k in terminal or k in lost:
            assert s in CORE
            v=0
        elif s=='mab':
            v=mab['items'][qid]['value'];assert v is not None
            more.update(source=g['source'])
        elif s=='replay':
            v=grade.m._score_mcq(a['answer'],g['answers'])[0]
            letters=[x.lower().strip('(). ') for x in g['answers'] if len(x.strip('(). '))==1]
            assert len(letters)==1;more['literal']=int(letters[0]==a['answer'])
        elif s=='beam':v=fmean(x['score'] for x in out.values())
        else:v=out['0']['correct']
        if k in terminal:
            assert not out and not finished[k]['calls']
            more.update(invalid=True,failed_inference=terminal[k]['key'],failed_stage=terminal[k]['stage'])
        elif k in lost:
            more.update(invalid=True,failed_judge=lost[k])
        elif s in CORE and not a['memory']:
            more['without_empty_penalty']=v
            v=0
        if more.get('invalid'):assert v==0 or (v is None and more['phase']=='before')
        assert v is None or 0<=v<=1
        ledger[k]=dict(suite=s,id=qid,bank=r['bank'],view=r['view'],split='test',score=v,reader=a['key'],
                       judge=finished[k]['calls'],**more)
    report=grade.summarize(ledger)
    save(folder/'scores.json',dict(digest=digest(ledger),answers=digest(sealed),rows=ledger,report=report))
    print(stamp(),report,flush=True)
    return report


def stages(folder,strict=False):
    assert strict and folder==FOLDER
    answers=grade.read_answers(folder)[0]
    ledger=read(folder/'scores.json')
    assert digest(answers)==ledger['answers'] and digest(ledger['rows'])==ledger['digest']
    rows=ledger['rows']
    missing=read(folder/'spec-transport.json')
    assert missing['unanswered']==unavailable()
    exhausted=missing['missing_judgments']
    allowed=judge_failures()
    records={}
    for k,a in answers.items():
        evidence=read(folder/'evidence'/(k+'.json'))
        assert digest(evidence)==a['context'] and read(folder/'inference'/(k+'.json'))==a
        assert evidence['prefix']==a['prefix'] and evidence['memory_tokens']==a['memory']
        rec=dict(prefix=a['prefix'],suite=a['suite'],id=a['id'],bank=a['bank'],memory=a['memory'],
                 preview=a['preview'],n=len(evidence['trace']['ids']))
        for stage,keys in [('search',a['calls']),('reader',[a['key']] if a['key'] else []),('judge',rows[k]['judge'].values())]:
            acc=Counter()
            for key in keys:
                root=OUT/'rpc'/stage
                spec=read(root/'calls'/(key+'.json'))['spec']
                attempts=verify(root,key,spec)
                assert (spec['stage'],spec['benchmark'],spec['id'],spec['prefix'])==(stage,a['suite'],a['id'],a['prefix'])
                if attempts[-1]['status']!='ok':
                    if stage=='judge':
                        assert key in allowed and key in exhausted[k].values()
                    else:
                        assert key==missing['unanswered'][k]['key']==a['failed_inference']
                acc.update(calls=1,attempts=len(attempts),failures=sum(x['status']!='ok' for x in attempts),
                           wall=sum(x['wall'] for x in attempts))
                for x in attempts:
                    if x['status']=='ok':
                        u=x['usage']
                        assert u['inputTokens']+u['outputTokens']==u['totalTokens']
                        acc.update(u)
            rec[stage]=acc
        records[k]=rec
    return records
