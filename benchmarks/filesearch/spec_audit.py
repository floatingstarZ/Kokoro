"""Offline Spec audit of sealed answers, damaged MEME gates and missing inference. Never fabricate an output for a failed call."""
import json,math,re,os,sys,shutil,subprocess
from statistics import fmean
from collections import Counter,defaultdict
from fsdata import *
from fscall import verify
from grade import outputs,keys_for,read_answers
from confirm_panel import confirm
from locked import confirm_keys
from library import nt,linkpath
from benchmarks.expansion.meme.sources import GATED
from compare import sealed
from graphcost import extract
def check_mab(jobs):
    env=dict(PATH='/opt/homebrew/bin:/usr/bin:/bin',LANG='en_US.UTF-8',HOME=str(OUT),
        PYTHONPATH=os.pathsep.join([str(B/'expansion/mab/deps'),str(ROOT)]))
    return json.loads(subprocess.check_output([shutil.which('python3.13'),'-B',str(SRC/'check_mab.py')],input=encode(jobs),env=env,cwd=ROOT))
def ok(a,b):return a==b if None in (a,b) else math.isclose(a,b,abs_tol=1e-10)
def check(name,split):
    from incident_score import failures
    from spec_transport import CHECKPOINT, SUPPLEMENT
    from spec_checkpoint import validate
    assert name=='Spec'
    terminal=validate()
    assert split=='test'
    f=outputs(name,split)
    ans,man=read_answers(f)
    ledger=sealed(f/'scores.json')
    case=read(f/'spec-transport.json')
    assert case['unanswered']==terminal
    assert {k:v['failed_inference'] for k,v in ledger.items() if v.get('failed_inference')}=={k:v['key'] for k,v in terminal.items()}
    assert case['checkpoint']==CHECKPOINT and case['code']==filehash(SUPPLEMENT)
    assert case['answers']==digest(ans)
    lost=case['missing_judgments']
    expected_keys=failures()
    assert lost=={k:v['failed_judge'] for k,v in ledger.items() if v.get('failed_judge')}
    assert all(set(z.values())<=set(expected_keys) for z in lost.values())
    assert all(filehash(f/'code'/p)==v for p,v in man['source'].items())
    rows=confirm()['items'] if split=='confirm' else cases(split,man['trial']['only'])
    assert digest(rows)==man['rows'] and set(map(ident,rows))==set(ans)==set(ledger)
    assert read(f/'scores.json')['answers']==digest(ans)
    assert read(f/'start.json')['sha']==digest(man)
    assert read(f/'start.json')['at']<=read(f/'end.json')['at']
    if (f/'judge-start.json').exists():
        assert read(f/'end.json')['at']<=read(f/'judge-start.json')['at']<=read(f/'judge-end.json')['at']
    golds=confirm_keys(rows) if split=='confirm' else keys_for(rows)
    checks=Counter();ids=Counter();by=defaultdict(list);task=defaultdict(list);mab={};passed={};gated={}
    files=defaultdict(dict)
    meme=read(f/'meme.json')['rows']
    for r in rows:
        k=ident(r);a=ans[k];v=ledger[k];g=golds[k];s=r['suite']
        assert v['reader']==a['key'] and a['id']==v['id']==r['q']['id'] and v['bank']==a['bank']==r['bank']
        assert read(f/'inference'/(k+'.json'))==a
        assert a['prefix']==r['prefix']
        ctx=read(f/'evidence'/(k+'.json'));tr=ctx['trace']
        assert a['context']==digest(ctx) and tr['calls']==a['calls'] and ctx['prefix']==a['prefix']
        assert a['memory']==nt(ctx['body'])==ctx['memory_tokens']
        meta=read(linkpath(r))
        assert meta['n']==r['n'] and meta['prefix']==r['prefix']
        assert len(set(tr['ids']))==len(tr['ids']) and all(1<=i<=meta['rows'] for i in tr['ids'])
        if 'open' in tr:
            b=tr['open'];assert set(b['selected'])<=set(b['preview_ids'])
            checks.update(opens=1,requested=len(b['selected'])+len(b['rejected']),rejected=len(b['rejected']),additional=int(bool(b['routes'])))
        if not tr['ids']:checks['empty_context']+=1
        if tr.get('follow'):checks['follow']+=1
        j=read(f/'judgments'/(k+'.json'))
        failed=j.get('failed',{})
        assert failed==lost.get(k,{})
        assert j['calls']==v['judge'] and j['answer']==a['key']
        assert j['out'].keys()==j['calls'].keys()-failed.keys()
        assert all(j['calls'][part]==code and expected_keys[code]['uid']==k for part,code in failed.items())
        if k in terminal:
            miss=terminal[k]
            assert j['unanswered']==a['failed_inference']==miss['key']==v['failed_inference']
            assert not j['calls'] and not j['out'] and not failed and a['invalid'] and v['invalid']
            assert a['answer'] is None and a['calls']==miss['search']
            if miss['stage']=='search':
                assert a['key'] is None and not tr['ids'] and not ctx['body'] and tr['unavailable']==miss['key']
            else:
                assert a['key']==miss['key'] and a['memory']>0
        else:
            assert a['key'] and a['answer'] and 'unanswered' not in j
        reader=[('reader','answer',a['key'])] if a['key'] else []
        for stage,part,key in [*reader,*[('search',None,x) for x in a['calls']],*[('judge',kk,z) for kk,z in j['calls'].items()]]:
            base=OUT/'rpc'/stage;obj=read(base/'calls'/(key+'.json'));spec=obj['spec']
            assert (spec['stage'],spec['benchmark'],spec['prefix'],spec['id'])==(stage,s,a['prefix'],r['q']['id'])
            if part:assert part==spec['part']
            runs=verify(base,key,spec)
            checks[stage]+=1
            assert 1<=len(runs)<=2
            for i,x in enumerate(runs):
                checks['attempts']+=1;checks['failed_attempts']+=int(x['status']!='ok')
                checks['requests']+=int('request' in x['frames']);checks['responses']+=int('response' in x['frames'])
            files[stage][key]=obj['digest']
            z=runs[-1]
            if z['status']!='ok':
                assert len(runs)==2 and all(t['status']=='failed' and 'output' not in t for t in runs)
                assert v['invalid'] and part not in j['out']
                if stage=='judge':
                    assert failed.get(part)==key and runs==expected_keys[key]['attempts'] and v['score']==0
                else:
                    assert stage==terminal[k]['stage'] and terminal[k]['key']==key
                    assert v['score']==0 or (s=='meme' and g['phase']=='before' and v['score'] is None)
                checks['invalid']+=1
                continue
            if stage=='reader':
                expected=z['output']['choice'].strip('(). ').lower() if 'choice' in z['output'] else z['output']['answer']
                assert a['answer']==expected
            if stage=='judge':assert j['out'][part]==z['output']
        ids[s]+=1
        actual=v['score'];z=j['out']
        if s in CORE:
            if k in terminal:
                assert not z
                expected=0
            elif s=='replay':
                allowed=[x.strip('(). ').lower() for x in g['answers'] if len(x.strip('(). '))==1]
                assert len(allowed)==1 and len(z)==0
                expected=int(a['answer']==allowed[0])
            elif s=='beam':
                assert len(z)+len(failed)==max(1,len(g['meta']['rubric'])) and all(x['score'] in (0,.5,1) for x in z.values())
                expected=0 if failed else fmean(x['score'] for x in z.values())
                checks['rubrics']+=len(z)
                checks['unavailable_rubrics']+=len(failed)
            else:
                assert len(z)==1 and type(z['0']['correct'])==bool
                expected=int(z['0']['correct'])
            if not a['memory']:expected=0
            assert ok(expected,actual),k
            by[s].append(expected)
        elif s=='meme':
            t=g['task'];expected=None
            if k in terminal:
                assert not z
                expected=False
            elif failed:
                assert t=='Abs' and g['phase']=='after' and not z
                ms=read(f/'meme.json')['rows'][v['id']]
                assert ms['invalid'] and ms['after_pass'] is None and ms['correct'] is False
                expected=False
            elif t=='ER':
                if g['phase']=='after':
                    value=next(iter(g['entity_values'].values()))
                    expected=' '.join(value.lower().split()) in ' '.join(a['answer'].lower().split())
                assert not z
            elif t=='Agg':
                obj=z['judgment']['results']
                assert [x['value'] for x in obj]==list(g['entity_values'].values())
                expected=all(x['present'] for x in obj)
            else:expected=z['judgment']['correct']
            passed[k]=expected
            if g['phase']=='after':gated[k]=g
            else:assert actual is None
        else:
            assert s=='mab'
            mab[k]=dict(answer=a['answer'],source=g['source'],replies=z,gold=g['gold'],score=actual,points=len(g.get('keypoints',[])))
    for k,g in gated.items():
        t=g['task'];expected=passed[k]
        if t in GATED:
            prior='meme__'+g['before_id']
            assert golds[prior]['phase']=='before' and golds[prior]['episode']==g['episode']
            expected=passed[k] and passed[prior]
            checks['gated']+=1
        report=meme[ledger[k]['id']]
        assert ok(expected,ledger[k]['score']) and report['correct']==bool(expected),k
        lost_after=k in terminal or k in lost
        lost_before=t in GATED and prior in terminal
        assert bool(report.get('invalid'))==bool(lost_after or lost_before)
        assert report['after_pass']==(None if lost_after else passed[k])
        assert report['before_pass']==(None if lost_before or t not in GATED else passed[prior])
        if lost_before and not lost_after:assert ledger[k]['missing_gate']==g['before_id']
        task[t].append(expected)
    recomputed={s:fmean(x) for s,x in by.items()}
    if set(by)==set(CORE):recomputed['core']=fmean(recomputed.values())
    if len(task)==6:recomputed['meme']=fmean(map(fmean,task.values()))
    verified={}
    if mab:
        verified=check_mab(mab)
        if verified['macro']!=None:recomputed['mab']=verified['macro']
    old=read(f/'scores.json')['report']['scores']
    assert set(old)==set(recomputed) and all(ok(old[s],v) for s,v in recomputed.items())
    bill=extract(f)
    receipt=dict(trial=man['trial'],computed=recomputed,counts=ids,quality=checks,builds=bill,sources=verified,links=digest(files),
        sha={p:filehash(f/p) for p in ('answers.json','manifest.json','scores.json','build-cost.json','start.json','end.json')})
    assert checks['invalid']==len(lost)+len(terminal)==sum(bool(v.get('invalid')) for v in ledger.values())
    receipt['technical']=filehash(f/'spec-transport.json')
    receipt['sha']['spec-transport.json']=receipt['technical']
    save(f/'audit.json',receipt)
    print(name,split,len(rows),digest(receipt),checks,flush=True)
    return receipt
if __name__=='__main__':
    for n in sys.argv[2:]:check(n,sys.argv[1])
