"""Measure ex-ante switching on sealed results. No branch choice uses this module."""
from collections import Counter,defaultdict
import math
from statistics import fmean
from fsdata import *
from grade import outputs,read_answers
from compare import sealed
from results import parts,profile,detail
from value import row as costrow

def describe(split,left,right):
    x=profile(left,split);y=profile(right,split)
    answers={};ref={};costs={};baseline={};paths={}
    for p in parts(split):
        folder=outputs(left,p)
        other=outputs(right,p)
        a=read_answers(folder)[0];b=read_answers(other)[0]
        gate=read(folder/'gate.json')
        assert digest(a)==gate['answers'] and digest(gate['rows'])==gate['digest']
        paths.update(gate['rows']);answers.update(a);ref.update(b)
        costs.update(sealed(folder/'costs.json'));baseline.update(sealed(other/'costs.json'))
    assert all(x.keys()==z.keys() for z in [paths,y,answers,ref,costs,baseline])
    groups=defaultdict(list);info={}
    for k,choice in paths.items():
        c=choice['choice']
        assert choice['calls']==len(answers[k]['calls'])
        keys=[c,'any']
        if choice['calls']:keys+=['called']
        for g in keys:groups[g].append(k)
    for part,keys in groups.items():
        tally=Counter();hist=defaultdict(float);changes=defaultdict(float)
        cohort=Counter();suites=Counter();dispersed=Counter()
        for k in keys:
            a=x[k];b=y[k];s=a['suite'];suites[s]+=1
            if answers[k]['key']==ref[k]['key']:
                tally['identical_request']+=1
                assert a['reader']==b['reader']
            else:dispersed[s]+=1
            if a['score'] is None:
                assert b['score'] is None
                tally['pre']+=1
                continue
            d=float(a['score'])-float(b['score'])
            kind='win' if d>1e-9 else 'loss' if d< -1e-9 else 'tie'
            tally[kind]+=1
            hist[(s,a['bank'])]+=d
            if s in CORE:
                cohort[kind]+=1
                changes[s]+=d
        cnt=Counter(a['suite'] for a in x.values() if a['suite'] in CORE)
        macro=fmean(changes.get(s,0)/cnt[s] for s in CORE)
        info[part]=dict(n=len(keys),by_suite=suites,changed_by_suite=dispersed,raw=tally,core=cohort,
            contributing=macro,histories=len({x[k]['bank'] for k in keys}),positive=sum(v>1e-9 for v in hist.values()),
            negative=sum(v< -1e-9 for v in hist.values()),left_cost=costrow(costs,keys),right_cost=costrow(baseline,keys))
    assert sum(v['n'] for n,v in info.items() if n not in ('any','called'))==len(x)
    assert math.isclose(info['any']['contributing'],detail(left,split)['scores']['core']-detail(right,split)['scores']['core'],abs_tol=1e-10)
    assert math.isclose(sum(v['contributing'] for n,v in info.items() if n not in ('any','called')),info['any']['contributing'],abs_tol=1e-10)
    return dict(groups=info,left=left,right=right,split=split,answers=[digest(answers),digest(ref)],route=digest(paths))

if __name__=='__main__':
    rec=describe(*sys.argv[1:]);path=OUT/'analysis'/('route-'+'-'.join(sys.argv[1:])+'.json')
    save(path,rec)
    for name,g in rec['groups'].items():print(name,g['n'],g['core'],round(g['contributing']*100,3),g['by_suite'])
