"""Score only sealed answers. All prompts and parsed judgments come from frozen adapters."""
import argparse, subprocess,sys,shutil,statistics,functools
from types import SimpleNamespace
from collections import defaultdict
from statistics import fmean
from batch import batch, owner
from fsdata import *
from fscall import call,check_env
from trial import outputs
from reader import dataset,panels
import mini700_run as m
import hs900_extensions as ex
from benchmarks.expansion.meme import scoring as ms
from benchmarks.expansion.mab.data import SOURCES,REC,PAPER,SUM,LME
from benchmarks.expansion.mab.protocol import judge_prompts

def keys_for(rows):
    lock=read(LOCK)
    mk=ex.MEME/'private/gold.json'
    bk=ex.MAB/'private/key.json'
    assert filehash(mk)==lock['meme']['gold'] and filehash(bk)==lock['mab']['gold']
    gold={'meme':ex.ma.decode(mk.read_bytes()),'mab':read(bk)}
    for s in CORE:
        g=read(B/'mini700'/s/'gold.json');assert digest(g)==panels()[s]['gold']
        gold[s]=g
    return {ident(r):gold[r['suite']][r['q']['id']] for r in rows}
def core_job(row,answer,gold):
    s=row['suite'];c=row['q'];ds=dataset(s);meta=gold['meta']
    cap=m.Capture()
    if s=='replay':
        return []
    if s=='beam':
        ds.score_result(SimpleNamespace(query=c['query'],answer=answer,gold_answers=gold['answers'],meta=meta,query_id=c['id']),cap)
        assert len(cap.tasks)==max(1,len(meta['rubric']))
    else:
        fn=ds.get_judge_prompt_fn(meta.get('question_type') or meta.get('category'),meta=meta) if hasattr(ds,'get_judge_prompt_fn') else ds.build_judge_prompt
        m.a.GeminiJudge(llm=cap).score(c['query'],answer,gold['answers'],fn)
        assert len(cap.tasks)==1
    return [(str(i),p,schema) for i,(p,schema) in enumerate(cap.tasks)]
def mab_jobs(g,ans):
    if g['source'] not in (LME,SUM):return []
    schemas=dict(correct=ex.schema(correct=ex.BOOL),fluency=ex.schema(fluency=dict(type='integer',enum=[0,1])),
                 recall=ex.schema(supported_key_points=dict(type='array',items=ex.INT),recall=ex.INT),
                 precision=ex.schema(precision=ex.INT,sentence_count=ex.INT))
    return [(k,p,schemas[k]) for k,p in judge_prompts(g,ans).items()]
def read_answers(folder):
    manifest=read(folder/'manifest.json')
    a=read(folder/'answers.json')
    assert read(folder/'end.json')['sha']==digest(a) and a['digest']==digest(a['rows']) and a['experiment']==digest(manifest)
    return a['rows'],manifest
def extension_jobs(rows,a,golds):
    rlist=[r for r in rows if r['suite']=='meme']
    blind={r['q']['id']:r['q'] for r in rlist}
    keys={r['q']['id']:golds[ident(r)] for r in rlist}
    # Directly bind the actual specialized Reader prompt digest instead of fabricating a generic one.
    readers={}
    for r in rlist:
        k=r['q']['id'];key=a[ident(r)]['key']
        rec=read(OUT/'rpc/reader/calls'/(key+'.json'))
        assert digest(rec['spec'])==key
        readers[k]=dict(request_sha256=rec['spec']['input'])
    ans={r['q']['id']:dict(answer=a[ident(r)]['answer'],request_sha256=readers[r['q']['id']]['request_sha256']) for r in rlist}
    jobs=ms.judge_requests(blind,keys,readers,ans)
    return blind,keys,readers,ans,jobs
def score_mab(rows,a,golds,outputs):
    subset=[r for r in rows if r['suite']=='mab']
    sample=read(LOCK)['mab']['driver']
    keys={r['q']['id']:golds[ident(r)] for r in subset}
    submission=dict(sample=sample,outputs={r['q']['id']:a[ident(r)]['answer'] for r in subset})
    dec={}
    for r in subset:
        k=ident(r);raw=outputs[k]['out']
        if raw:dec[r['q']['id']]={part:value for v in raw.values() for part,value in v.items() if part!='supported_key_points'}
    env=dict(PATH='/opt/homebrew/bin:/usr/bin:/bin',LANG='en_US.UTF-8',HOME=str(OUT),
        PYTHONPATH=os.pathsep.join([str(B/'expansion/mab/deps'),str(ROOT)]))
    data=dict(sample=sample,keys=keys,submission=submission,decisions=dec)
    return json.loads(subprocess.check_output([shutil.which('python3.13'),'-B',str(SRC/'mab_offline.py')],input=encode(data),env=env,cwd=ROOT))
def mab_macro(by_source):
    if set(by_source)!=set(PAPER):return {},None
    groups={}
    for group in sorted(set(SOURCES[s][0] for s in by_source)):
        part={s:val for s,val in by_source.items() if SOURCES[s][0]==group}
        groups[group]=((part[REC]+fmean(val for s,val in part.items() if s.startswith('icl_')))/2 if group=='Test_Time_Learning' else fmean(part.values()))
    assert len(groups)==4
    return groups,fmean(groups.values())
def summarize(rows):
    by=defaultdict(list);meme=defaultdict(list);mab=defaultdict(list)
    for z in rows.values():
        if z['score'] is None:continue
        by[z['suite']].append(z['score'])
        if z['suite']=='meme':meme[z['task']].append(z['score'])
        if z['suite']=='mab':mab[z['source']].append(z['score'])
    result={s:fmean(v) for s,v in by.items() if s in CORE}
    if all(s in result for s in CORE):result['core']=fmean(result[s] for s in CORE)
    if len(meme)==6:result['meme']=fmean(fmean(x) for x in meme.values())
    groups,value=mab_macro({s:fmean(x) for s,x in mab.items()})
    if value is not None:result['mab']=value
    return dict(scores=result,denominators={s:len(v) for s,v in by.items()},meme={t:[sum(v),len(v)] for t,v in meme.items()},mab=groups)
def score(folder,live,lanes):
    sealed,manifest=read_answers(folder);spec=manifest['trial']
    rows=cases(spec['split'],spec['only'])
    assert digest(rows)==manifest['rows'] and set(sealed)==set(map(ident,rows))
    golds=keys_for(rows)
    blind,keys,readers,answers,requests=extension_jobs(rows,sealed,golds)
    def go(r):
        key=ident(r);s=r['suite'];qid=r['q']['id'];ans=sealed[key]['answer'];gold=golds[key]
        jobs=[]
        if s in CORE:jobs=core_job(r,ans,gold)
        elif s=='mab':jobs=mab_jobs(gold,ans)
        elif qid in requests:
            schema=ex.schema(results=dict(type='array',items=ex.schema(value=ex.TEXT,present=ex.BOOL)),reason=ex.TEXT) if gold['task']=='Agg' else ex.schema(correct=ex.BOOL,reason=ex.TEXT)
            jobs=[('judgment',requests[qid]['input'],schema)]
        out={};calls={}
        for part,text,schema in jobs:
            fn=functools.partial(ex.validate,gold,part) if s not in CORE else None
            key2,response,hit=call('judge',text,schema,r,part,live,fn)
            calls[part]=key2;out[part]=response
        item=dict(calls=calls,out=out,answer=sealed[key]['key'])
        save(folder/'judgments'/(key+'.json'),item)
        return item
    results=batch('judge-'+spec['name'],rows,go,lanes)
    meme=None;mab=None
    if blind:
        replies={k:dict(output=results['meme__'+k]['out']['judgment'],request_sha256=job['request_sha256']) for k,job in requests.items()}
        meme=ms.score(blind,keys,readers,answers,replies)
        save(folder/'meme.json',meme)
    if any(r['suite']=='mab' for r in rows):
        mab=score_mab(rows,sealed,golds,results)
        save(folder/'mab.json',mab)
    ledger={}
    for r in rows:
        k=ident(r);g=golds[k];s=r['suite'];qid=r['q']['id'];a=sealed[k];out=results[k]['out'];more={}
        if s=='meme':
            v=meme['rows'].get(qid,{}).get('correct')
            more.update(phase=g['phase'],task=g['task'])
        elif s=='mab':
            v=mab['items'][qid]['value'];assert v is not None
            more.update(source=g['source'])
        elif s=='replay':
            v=m._score_mcq(a['answer'],g['answers'])[0]
            letters=[x.lower().strip('(). ') for x in g['answers'] if len(x.strip('(). '))==1]
            assert len(letters)==1;more['literal']=int(letters[0]==a['answer'])
        elif s=='beam':v=fmean(x['score'] for x in out.values())
        else:v=out['0']['correct']
        if s in CORE and not a['memory']:
            more['without_empty_penalty']=v
            v=0
        assert v is None or 0<=v<=1
        ledger[k]=dict(suite=s,id=qid,bank=r['bank'],view=r['view'],split=r['split'],score=v,reader=a['key'],judge=results[k]['calls'],**more)
    report=summarize(ledger)
    save(folder/'scores.json',dict(digest=digest(ledger),answers=digest(sealed),rows=ledger,report=report))
    print(stamp(),report,flush=True)
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('name');p.add_argument('split');p.add_argument('--run',action='store_true');p.add_argument('--lanes',type=int,default=8)
    args=p.parse_args()
    with owner():
        check_env()
        target=outputs(args.name,args.split)
        score(target,args.run and not (target/'scores.json').exists(),args.lanes)
