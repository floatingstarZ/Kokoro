"""Supplement the frozen ledger only where two real judge attempts have both failed. See INCIDENT.md."""
from collections import Counter
from pathlib import Path
from statistics import fmean
import functools
import grade
import cost
from fsdata import OUT, CORE, filehash, read, digest, save, ident, stamp
from fscall import verify, make_spec, call
from paused import judge_parts


ORIGINAL_SCORE=grade.score
ORIGINAL_STAGES=cost.stages
CHECKPOINT=OUT/'proof/pause-afd7a64f6e493320'
RECEIPT='afd7a64f6e493320f5b66e1fab10a5c50e7eacf4d0b1dc915fbe5aaf2d2f7717'
SUPPLEMENT=OUT/'proof/technical-v1.json'


def failures():
    interruption=read(CHECKPOINT/'checkpoint.json')
    assert digest(interruption)==RECEIPT
    failed={k:v for k,v in interruption['pending'].items() if v['status']=='exhausted'}
    assert {z['uid'] for z in failed.values()}=={'beam__13_multi_session_reasoning_1','meme__3c7f7a1352c041ecd3fbf4de'}
    for key,info in failed.items():
        archive=read(CHECKPOINT/'calls'/(key+'.json'))
        data=verify(OUT/'rpc/judge',key,archive['spec'])
        assert data==archive['attempts']==info['attempts'] and len(data)==2
        assert all(t['status']=='failed' and t['code']=='workspace routing discovery failed' and
                   set(t['frames'])=={'failure','request'} and not t.get('usage') for t in data)
    return failed


def matched(row,jobs,allowed):
    keys={}
    for role,prompt,schema in jobs:
        code=digest(make_spec('judge',prompt,schema,row,role))
        if code in allowed:
            assert (ident(row),role)==(allowed[code]['uid'],allowed[code]['part'])
            keys[role]=code
    return keys


def extension_mem(sealed,results,blind,gold,readers,answers,requests,affected):
    ms=grade.ms
    skipped={k.partition('__')[2] for k in affected if k.startswith('meme__')}
    assert len(skipped)<=1
    excluded=set(skipped)
    for q in skipped:
        assert gold[q]['task']=='Abs' and gold[q]['phase']=='after'
        excluded.add(gold[q]['before_id'])
    def keep(items):
        return {k:v for k,v in items.items() if k not in excluded}
    def decision(k):
        return dict(output=results['meme__'+k]['out']['judgment'],request_sha256=requests[k]['request_sha256'])
    # The unchanged scorer receives every complete pair. Do not synthesize a judge response.
    report=ms.score(keep(blind),keep(gold),keep(readers),keep(answers),{k:decision(k) for k in keep(requests)})
    for k in skipped:
        ref=gold[k]
        pre=ref['before_id']
        assert pre in gold and gold[pre]['phase']=='before'
        assert all(ref[x]==gold[pre][x] for x in ('episode','task','hop'))
        assert list(ref['entity_values'])==list(gold[pre]['entity_values'])
        prior=ms.decision(gold[pre],ms.response(decision(pre),requests[pre],'output'))
        assert not results['meme__'+k]['out']
        report['rows'][k]=dict(task='Abs',before_id=pre,before_pass=prior,after_pass=None,
                               pass_type='technical_failure',correct=False,invalid=True)
        report['tasks']['Abs']['n']+=1
        report['gates']['Abs']['technical_failure']+=1
    assert set(report['rows'])=={k for k,v in gold.items() if v['phase']=='after'}
    return report


def score(folder,live,lanes):
    assert folder.name=='test'
    sealed,manifest=grade.read_answers(folder)
    trial=manifest['trial']
    rows=grade.cases('test',trial['only'])
    assert digest(rows)==manifest['rows'] and sealed.keys()=={ident(r) for r in rows}
    golds=grade.keys_for(rows)
    extensions=grade.extension_jobs(rows,sealed,golds)
    requests=extensions[-1]
    allowed=failures()
    probed={v['uid'] for v in allowed.values()}
    affected={}
    for r in rows:
        k=ident(r)
        if k not in probed:
            continue
        subset=matched(r,judge_parts(r,sealed[k]['answer'],golds[k],requests),allowed)
        if subset:
            affected[k]=subset
    if not affected:
        assert not (folder/'technical.json').exists()
        return ORIGINAL_SCORE(folder,live,lanes)
    proof=dict(checkpoint=RECEIPT,code=filehash(SUPPLEMENT),exhausted=affected,answers=digest(sealed))
    save(folder/'technical.json',proof)
    print(stamp(),'Applying declared technical zeros',sorted(affected),flush=True)
    def one(r):
        k=ident(r)
        g=golds[k]
        jobs=judge_parts(r,sealed[k]['answer'],g,requests)
        failed=matched(r,jobs,allowed)
        assert failed==affected.get(k,{})
        calls={}
        out={}
        for part,text,schema in jobs:
            if part in failed:
                calls[part]=failed[part]
                continue
            check=functools.partial(grade.ex.validate,g,part) if r['suite'] not in CORE else None
            code,reply,_=call('judge',text,schema,r,part,live,check)
            assert code not in allowed
            calls[part]=code
            out[part]=reply
        item=dict(calls=calls,out=out,answer=sealed[k]['key'])
        if failed:
            item['failed']=failed
        save(folder/'judgments'/(k+'.json'),item)
        return item
    results=grade.batch('judge-'+trial['name'],rows,one,lanes)
    meme=extension_mem(sealed,results,*extensions,affected)
    save(folder/'meme.json',meme)
    mab=grade.score_mab(rows,sealed,golds,results)
    save(folder/'mab.json',mab)
    values={}
    for r in rows:
        k=ident(r);s=r['suite'];qid=r['q']['id'];a=sealed[k];g=golds[k];j=results[k];out=j['out']
        info={}
        if s=='meme':
            value=meme['rows'].get(qid,{}).get('correct')
            info.update(phase=g['phase'],task=g['task'])
        elif s=='mab':
            value=mab['items'][qid]['value']
            assert value is not None
            info['source']=g['source']
        elif s=='replay':
            value=grade.m._score_mcq(a['answer'],g['answers'])[0]
            letters=[x.lower().strip('(). ') for x in g['answers'] if len(x.strip('(). '))==1]
            assert len(letters)==1
            info['literal']=int(letters[0]==a['answer'])
        elif s=='beam':
            value=0 if k in affected else fmean(x['score'] for x in out.values())
        else:
            value=out['0']['correct']
        if s in CORE and not a['memory']:
            info['without_empty_penalty']=value
            value=0
        if k in affected:
            assert s in ('beam','meme') and value==0 and not (out.keys()&affected[k].keys())
            info.update(invalid=True,failed_judge=affected[k])
        assert value is None or 0<=value<=1
        values[k]=dict(suite=s,id=qid,bank=r['bank'],view=r['view'],split='test',score=value,reader=a['key'],
                       judge=j['calls'],**info)
    report=grade.summarize(values)
    save(folder/'scores.json',dict(digest=digest(values),answers=digest(sealed),rows=values,report=report))
    print(stamp(),report,flush=True)
    return report


def stages(folder,strict=False):
    if not (folder/'technical.json').exists():
        return ORIGINAL_STAGES(folder,strict)
    assert strict and folder.name=='test'
    answers=grade.read_answers(folder)[0]
    ledger=read(folder/'scores.json')
    assert digest(answers)==ledger['answers'] and digest(ledger['rows'])==ledger['digest']
    rows=ledger['rows']
    exhausted=read(folder/'technical.json')['exhausted']
    allowed=failures()
    assert {k:v['failed_judge'] for k,v in rows.items() if v.get('invalid')}==exhausted
    records={}
    for k,a in answers.items():
        evidence=read(folder/'evidence'/(k+'.json'))
        assert digest(evidence)==a['context'] and read(folder/'inference'/(k+'.json'))==a
        assert evidence['prefix']==a['prefix'] and evidence['memory_tokens']==a['memory']
        rec=dict(prefix=a['prefix'],suite=a['suite'],id=a['id'],bank=a['bank'],memory=a['memory'],
                 preview=a['preview'],n=len(evidence['trace']['ids']))
        for stage,keys in [('search',a['calls']),('reader',[a['key']]),('judge',rows[k]['judge'].values())]:
            acc=Counter()
            for key in keys:
                root=OUT/'rpc'/stage
                spec=read(root/'calls'/(key+'.json'))['spec']
                attempts=verify(root,key,spec)
                assert (spec['stage'],spec['benchmark'],spec['id'],spec['prefix'])==(stage,a['suite'],a['id'],a['prefix'])
                if attempts[-1]['status']!='ok':
                    assert stage=='judge' and key in allowed and key in exhausted[k].values()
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
