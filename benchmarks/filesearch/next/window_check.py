"""Only after all decisions close, join each chosen path with its verified frame and cost."""
from collections import Counter,defaultdict
from statistics import fmean
from unittest.mock import patch
import sys

import admit_audit
from attribution import frame
from ledger2 import V, CORE, read, save, entry, digest, filehash, agg
from protocol import fscall
from window_study import cohort, STORE, NAMES


def summarize(chosen, paths, scores, fees, flags):
    groups=defaultdict(list)
    histories=defaultdict(float)
    by=defaultdict(Counter)
    for k,mode in chosen.items():
        x=scores[k]
        s=x['suite']
        groups[s].append(k)
        delta=x[mode]-x['stay']
        histories[s,x['bank']]+=delta
        by[s].update(n=1,switch=int(mode=='open'),win=int(delta>0),tie=int(delta==0),loss=int(delta<0))
    assert set(groups)==set(CORE)
    for s,keys in groups.items():
        assert all(k in paths for k in keys)
        allowed=[k for k in keys if flags[k]]
        by[s]['grade']=100*fmean(scores[k][chosen[k]] for k in keys)
        by[s]['base']=100*fmean(scores[k]['stay'] for k in keys)
        by[s]['gain']=by[s]['grade']-by[s]['base']
        by[s]['eligible']=len(allowed)
        random=fmean(scores[k]['open']-scores[k]['stay'] for k in allowed) if allowed else 0
        by[s]['random']=100*random*sum(chosen[k]=='open' for k in allowed)/len(keys)
    micro=Counter()
    for part in by.values():
        micro.update({i:part[i] for i in ['n','switch','win','tie','loss','eligible']})
    macro={k:fmean(t[k] for t in by.values()) for k in ['grade','gain','random']}
    return dict(macro=macro,counts=micro,by=by,fees=agg(fees),
                good=sum(d>1e-10 for d in histories.values()),bad=sum(d< -1e-10 for d in histories.values()))


def promote(stat,base):
    return (stat['macro']['gain']>1e-10 and stat['good']>=2 and
            stat['fees']['online']<=base['fees']['online'])


def verify(name):
    assert name in NAMES
    folder=cohort(name)
    frozen=read(folder/'frozen.json')
    lock=read(folder/'lock.json')
    sealed=read(folder/'done.json')
    actions=read(folder/'decisions.json')
    assert digest(actions)==sealed['actions'] and digest(lock)==sealed['lock']==frozen['digest']
    assert set(actions)==set(lock['items'])
    history=[]
    totals=Counter()
    charges={}
    cache=STORE/'rpc/search'
    for k,choice in actions.items():
        fact=lock['items'][k]
        assert choice['program']==fact['preview']['program']
        expected=lock['model'] and fact['preview']['eligible']
        assert ('key' in choice)==expected
        tally=Counter()
        if expected:
            key=choice['key']
            assert key==fact['key']
            spec=read(cache/'calls'/(key+'.json'))['spec']
            assert spec['stage']=='search' and spec['part']=='file-window'
            assert k==spec['benchmark']+'__'+spec['id']
            attempts=fscall.verify(cache,key,spec)
            assert attempts[-1]['output']==dict(mode=choice['agent'],reason=choice['reason'])
            for i,a in enumerate(attempts):
                history.append((a['start'],a['end'],'search',key,i,a['slot']))
                tally['wall']+=a['wall']
                tally.update(a.get('usage',{}))
                tally['attempts']+=1
                assert 0<=a['slot']<8
            tally['calls']=1
        else:
            assert choice['agent']==('stay' if lock['model'] else None)
        totals.update(tally)
        charges[k]=tally
    with patch.object(admit_audit,'V',STORE):
        check=admit_audit.block(name,history)
    assert len(history)==check['calls']==totals['attempts']
    ends={}
    for begin,end,_,_,_,lane in sorted(history):
        assert ends.get(lane,'')<=begin<=end
        ends[lane]=end
    # No grade, answer, cost or trial-level assessment before the decision checks.
    inputs={'stay':entry('Days189','Index'),'open':entry('Days189','W2')}
    rows,handles,flags={},{},{}
    same=0
    for k in actions:
        assert all(not v['answers'][k]['calls'] for v in inputs.values())
        assert lock['items'][k]['source']==[v['answers'][k]['context'] for v in inputs.values()]
        baseline=inputs['stay']['rows'][k]
        rows[k]=dict(suite=baseline['suite'],bank=baseline['bank'],
                     **{z:float(v['rows'][k]['score']) for z,v in inputs.items()})
        handles[k]={z:frame(v,k) for z,v in inputs.items()}
        same+=int(handles[k]['open']['template']==handles[k]['stay']['template'])
        flags[k]=lock['items'][k]['preview']['eligible']
    evaluations={}
    paths={}
    methods=['Index','W2','program']+(['agent'] if lock['model'] else [])
    for run in methods:
        choices={}
        costs={}
        for k,a in actions.items():
            mode=({'Index':'stay','W2':'open'}[run] if run in ('W2','Index') else a[run])
            assert mode in ('stay','open')
            choices[k]=mode
            costs[k]=inputs[mode]['costs'][k].copy()
            assert not costs[k]['search']
            if run=='agent':
                costs[k]['search']=charges[k]
                costs[k]['preview']=sum(lock['items'][k]['preview']['tokens']) if charges[k] else 0
        evaluations[run]=summarize(choices,handles,rows,costs,flags)
        paths[run]=digest({k:[handles[k][x],costs[k]] for k,x in choices.items()})
    more={m:m in evaluations and promote(evaluations[m],evaluations['W2']) for m in ('agent','program')}
    reasons=Counter(a['reason'] for a in actions.values() if 'reason' in a)
    report=dict(seal=digest(sealed),methods=evaluations,promotion=more,templates_same=same,
                controller=dict(physical=totals,admissions=len(check['observations']),gate=digest(check),
                                calls=check['calls'],reasons=reasons),
                paths=paths,n=len(actions),prepare_ms={k:frozen[k] for k in ('mean_ms','p95_ms')})
    save(STORE/'reports'/(name+'.json'),report)
    print('verified',name,len(history),totals['totalTokens'],'physical tokens',same,'matched',more)
    for label,a in evaluations.items():
        print(label,a['counts']['switch'],round(a['macro']['grade'],3),round(a['macro']['gain'],3),
              round(a['macro']['random'],3),[a['counts'][z] for z in ('win','tie','loss')],a['good'],a['bad'],
              round(a['fees']['online']),round(a['fees']['tokens']),round(a['fees']['p95'],3))
    return report


if __name__=='__main__':
    assert __debug__
    verify(sys.argv[1])
