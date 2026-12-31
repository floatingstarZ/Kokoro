"""Cheap routing on development ledgers only. Never selects an answer by comparing answers."""
import sys,math
from functools import cache
from statistics import fmean
from collections import Counter,defaultdict
from fsdata import *
from grade import summarize,read_answers,outputs
from compare import sealed,ledger,paired
from results import emit_csv,scaled,SEVEN

@cache
def get(name):
    f=outputs(name,'dev')
    audit=read(f/'audit.json');a=read_answers(f)[0]
    scores=ledger(name,'dev');cost=sealed(f/'costs.json')
    assert audit['trial']['split']=='dev' and scores.keys()==a.keys()==cost.keys()
    assert len(a)==189
    return a,scores,cost

def q95(v):
    return sorted(v)[math.ceil(.95*len(v))-1]
def collect(actions,quiet=False):
    totals=Counter();by=defaultdict(list)
    for k,method in actions.items():
        c=get(method)[2][k]
        for stage in ('search','reader','judge'):
            totals[stage]+=c[stage].get('calls',0)
            totals[stage+'_tokens']+=c[stage].get('totalTokens',0)
        for stages,key in [(('search','reader'),'inference'),(('search','reader','judge'),'full')]:
            for metric in ('wall','calls','totalTokens'):
                by[key+'_'+metric].append(sum(c[step].get(metric,0) for step in stages))
        by['memory'].append(c['memory'])
    out=dict(n=len(actions),**totals)
    for k,z in by.items():
        out[k+'_mean']=round(fmean(z),4);out[k+'_p95']=round(q95(z),4)
    return out

def fixed(name):
    return {k:name for k in get(name)[1]}

def evaluate(policy,actions,base):
    output={k:get(n)[1][k] for k,n in actions.items()}
    scores=summarize(output)['scores'];costs=collect(actions);delta=paired(output,get(base)[1])
    changes=Counter()
    for k,item in output.items():
        b=get(base)[1][k]
        if item['suite'] not in CORE:continue
        v=item['score']-b['score']
        changes['win' if v>0 else 'loss' if v<0 else 'tie']+=1
    return dict(policy=policy,paths=Counter(actions.values()),scores=scores,delta=delta,
                costs=costs,changes=changes,action_sha=digest(actions),score_sha=digest(output))

def flags():
    src=read(OUT/'analysis'/'features-dev.json')
    assert src['code']==filehash(SRC/'cheap_signals.py') and digest(src['rows'])==src['hash']
    return {k:v['actions'] for k,v in src['rows'].items()}

def programs(base,mobile):
    choices=flags()
    assert choices.keys()==get(base)[1].keys()==get(mobile)[1].keys()
    for flag in sorted(next(iter(choices.values()))):
        yield flag,{k:(mobile if value[flag] else base) for k,value in choices.items()}

def compact(table,base):
    rows=[]
    for n,info in table.items():
        s=info['scores'];z=info['costs'];d=info['delta']['core']
        rows.append(dict(rule=n,compared_to=base,**{v:scaled(s[v]) for v in ('core',*SEVEN)},
                         switched=sum(v for k,v in info['paths'].items() if k!=base),
                         wins=info['changes']['win'],losses=info['changes']['loss'],
                         difference=scaled(d['delta']),lo=scaled(d['ci'][0]),hi=scaled(d['ci'][1]),
                         tokens=z['inference_totalTokens_mean'],tokens_with_judge=z['full_totalTokens_mean'],
                         p95=z['inference_wall_p95'],p95_including_judge=z['full_wall_p95'],
                         calls=z['inference_calls_mean'],calls_with_judge=z['full_calls_mean'],
                         search_calls=z['search'],reader_calls=z['reader'],judge_calls=z['judge'],
                         evidence=z['memory_mean'],action_digest=info['action_sha'],score_digest=info['score_sha']))
    return emit_csv(list(rows[0]),rows)
def run(base='F8',mobile='A8',*other):
    out={}
    for name in [base,mobile,*other]:
        out[name]=evaluate(name,fixed(name),base)
    for n,action in programs(base,mobile):
        out[n]=evaluate(n,action,base)
    filename='dev-policy-'+base+'-'+mobile+(''.join('-'+n for n in other))
    report=dict(base=base,active=mobile,options=out,calculation=filehash(SRC/'policy_dev.py'))
    save(OUT/'analysis'/(filename+'.json'),report)
    path=W/(filename+'.csv')
    text=compact(out,base)
    if path.exists():assert path.read_text()==text
    path.write_text(text)
    print('policy core meme mab Δ Win Loss Avg_inference_tokens P95(s) ModelCalls')
    for name,z in out.items():
        c=z['costs'];d=z['changes']
        print(name,*[round(100*z['scores'][m],2) for m in ('core','meme','mab')],round(z['delta']['core']['delta']*100,2),d['win'],d['loss'],
              round(c['inference_totalTokens_mean']),round(c['inference_wall_p95'],1),round(c['inference_calls_mean'],2))
if __name__=='__main__':run(*sys.argv[1:])
