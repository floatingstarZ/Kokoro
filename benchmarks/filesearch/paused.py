"""Read-only reconstruction of interrupted evaluation dependencies. Can seal a private checkpoint."""
import argparse
from collections import Counter,defaultdict
import logging
from statistics import fmean
from datetime import datetime
from fsdata import (OUT,W,CORE,digest,filehash,ident,read,save,stamp,sha)
from grade import outputs,read_answers
import grade
import locked
from batch import owner
from fscall import make_spec,verify
from reconcile import parse_runs,check_windows,ts,observations
from progress import identity
from weekly import STOP_PERCENT


def judge_parts(r,answer,g,requests):
    s=r['suite'];qid=r['q']['id']
    if s in CORE:
        return grade.core_job(r,answer,g)
    if s=='mab':
        return grade.mab_jobs(g,answer)
    if qid not in requests:
        return []
    ex=grade.ex
    shape=ex.schema(results=dict(type='array',items=ex.schema(value=ex.TEXT,present=ex.BOOL)),reason=ex.TEXT) if g['task']=='Agg' else ex.schema(correct=ex.BOOL,reason=ex.TEXT)
    return [('judgment',requests[qid]['input'],shape)]


def plan(folder):
    ans,manifest=read_answers(folder)
    conf=manifest['trial'];rows=grade.cases(conf['split'],conf['only'])
    assert digest(rows)==manifest['rows'] and ans.keys()=={ident(r) for r in rows}
    gold=grade.keys_for(rows)
    prompts=grade.extension_jobs(rows,ans,gold)[-1]
    jobs={}
    for row in rows:
        k=ident(row)
        calls={}
        for part,prompt,schema in judge_parts(row,ans[k]['answer'],gold[k],prompts):
            spec=make_spec('judge',prompt,schema,row,part)
            calls[part]=spec
        jobs[k]=calls
    return ans,gold,jobs


def assess(folder):
    ans,gold,jobs=plan(folder)
    rows={};pending={};counts=Counter();evidence={}
    for k,parts in jobs.items():
        a=ans[k]
        saved=folder/'judgments'/(k+'.json')
        calls={p:digest(t) for p,t in parts.items()}
        point=dict(answer=a['key'],expected=calls,written=saved.exists())
        refs=[('search',i) for i in a['calls']]+[('reader',a['key'])]
        for stage,code in refs:
            rpc=OUT/'rpc'/stage
            data=read(rpc/'calls'/(code+'.json'))
            at=verify(rpc,code,data['spec'])
            assert at[-1]['status']=='ok'
            assert data['spec']['prefix']==a['prefix']
            evidence[stage,code]=at
            counts[stage]+=1
        frame=read(folder/'evidence'/(k+'.json'))
        assert digest(frame)==a['context'] and read(folder/'inference'/(k+'.json'))==a
        out={};fails={}
        for p,code in calls.items():
            rpc=OUT/'rpc/judge'
            rec=rpc/'calls'/(code+'.json')
            attempts=verify(rpc,code,parts[p]) if rec.exists() else []
            if attempts:
                evidence['judge',code]=attempts
            if attempts and attempts[-1]['status']=='ok':
                out[p]=attempts[-1]['output']
                counts['judge_ok']+=1
            else:
                state=('unissued','one_attempt_left','exhausted')[len(attempts)]
                counts[state]+=1
                fails[p]=state
                pending[code]=dict(uid=k,part=p,status=state,attempts=attempts)
        if saved.exists():
            assert not fails
            assert read(saved)==dict(calls=calls,out=out,answer=a['key'])
            counts['written']+=1
        point['missing']=fails
        counts['rows']+=1
        s=a['suite']
        if s in CORE:
            if not a['memory']:
                bounds=(0,0)
            elif s=='replay':
                x=grade.m._score_mcq(a['answer'],gold[k]['answers'])[0]
                bounds=(int(x),int(x))
            elif s=='beam':
                have=sum(v['score'] for v in out.values())
                bounds=(have/len(parts),(have+len(fails))/len(parts))
            elif fails:
                bounds=(0,1)
            else:
                x=int(out['0']['correct']);bounds=(x,x)
            if 'exhausted' in fails.values():
                point['protocol_bounds']=[0,0]
            else:
                # Other still-incomplete requests could have technical failures, including a failure
                # that voids the whole question. Show a conservative lower limit.
                point['protocol_bounds']=[0 if fails else bounds[0],bounds[1]]
        rows[k]=point
    return rows,pending,counts,evidence


def audit(name,split,gate):
    start,pack=identity()
    f=outputs(name,split)
    assert locked.check(name,split)==read(f/'manifest.json')
    with locked.bind(split):
        rows,pending,counts,evidence=assess(f)
    stamp_file=OUT/'logs'/f'{name}-{split}.log'
    events=parse_runs(stamp_file.read_text().splitlines())
    assert [o for run,_ in events for o in run]==observations(start['at'])[split,name]
    fresh=[];physical=Counter();slot=defaultdict(list)
    begin=read(f/'start.json')['at']
    for (stage,key),attempts in evidence.items():
        for a in attempts:
            if ts(a['start'])<ts(begin):
                continue
            fresh.append(a)
            slot[a['slot']].append((a['start'],a['end']))
            physical.update(attempts=1,known_tokens=a.get('usage',{}).get('totalTokens',0))
            physical['missing_usage']+=int('usage' not in a)
            physical[stage+'_'+a['status']]+=1
    for j,entries in slot.items():
        seq=sorted(entries)
        assert 0<=j<8 and all(x[1]<=y[0] for x,y in zip(seq,seq[1:]))
    starts=sorted(ts(a['start']) for a in fresh)
    assert max(starts)<=ts(gate)
    verified=check_windows(events,starts)
    bound={}
    for s in CORE:
        group=[x['protocol_bounds'] for k,x in rows.items() if k.startswith(s+'__')]
        bound[s]=[fmean(seq) for seq in zip(*group)]
    bound['core']=[fmean(bound[s][j] for s in CORE) for j in (0,1)]
    stop=W/'STOP'
    assert stop.is_file() and STOP_PERCENT==20
    manifest={str(p.relative_to(f)):filehash(p) for p in f.rglob('*') if p.is_file()}
    record=dict(name=name,split=split,stop=filehash(stop),stop_time=gate,last_start=max(a['start'] for a in fresh),
                last_end=max(a['end'] for a in fresh),polls=verified,admitted=physical,summary=counts,
                inputs=manifest,files_sha=digest(manifest),attempts=digest({s+'/'+k:z for (s,k),z in evidence.items()}),
                rows=rows,pending=pending,log=filehash(stamp_file),code=filehash(__import__('pathlib').Path(__file__)),
                weekly_threshold=STOP_PERCENT,unscored_bounds=bound)
    print('Freeze complete',name,split,counts,physical)
    print('Last activity',record['last_start'],record['last_end'],'quota stops',len(verified))
    print('Conservative bound, no reported score',bound['core'])
    return record


def persist(z):
    ref=digest(z)
    path=OUT/'proof'/('pause-'+ref[:16])
    save(path/'checkpoint.json',z)
    stop=W/'STOP'
    copy=path/'STOP.txt'
    if not copy.exists():
        copy.write_bytes(stop.read_bytes())
    assert filehash(copy)==filehash(stop)==z['stop']
    for key,v in z['pending'].items():
        if v['attempts']:
            base=OUT/'rpc/judge'
            save(path/'calls'/(key+'.json'),read(base/'calls'/(key+'.json')))
            for i,item in enumerate(v['attempts'],1):
                for frame,proof in item['frames'].items():
                    file=base/'raw'/key/str(i)/(frame+'.json')
                    assert filehash(file)==proof
    print(ref,path)


def validate(path):
    f=path/'checkpoint.json'
    z=read(f)
    assert path.name=='pause-'+digest(z)[:16] and filehash(path/'STOP.txt')==z['stop']
    data=outputs(z['name'],z['split'])
    for file,code in z['inputs'].items():
        assert filehash(data/file)==code,file
    base=OUT/'rpc/judge'
    for key,x in z['pending'].items():
        if not x['attempts']:
            continue
        original=read(path/'calls'/(key+'.json'))
        assert original['attempts']==x['attempts'] and digest(x['attempts'])==original['digest']
        later=verify(base,key,original['spec'])
        assert len(later)<=2 and later[:len(x['attempts'])]==x['attempts']
        if x['status']=='exhausted':
            assert len(later)==2 and all(k['status']=='failed' for k in later)
    print('Preserved',len(z['inputs']),'files, including',z['summary']['written'],'completed evaluations')
    return z


if __name__=='__main__':
    from pathlib import Path
    p=argparse.ArgumentParser()
    p.add_argument('--record',nargs=3,metavar=('ARM','SPLIT','STOP_ISO_TIME'))
    p.add_argument('--check',type=Path)
    opts=p.parse_args()
    assert __debug__ and bool(opts.record)!=bool(opts.check)
    logging.disable(logging.WARNING)
    if opts.record:
        with owner():
            persist(audit(*opts.record))
    else:
        validate(opts.check)
