"""Post-choice source audit on the developer pilot. No scoring, new choices or prompts."""
from collections import Counter,defaultdict
from pathlib import Path

from ledger2 import V,digest,entry,read,save
from navcheck import targets
from window_study import STORE
from protocol import fscall
from attribution import frame


def inspect():
    path=STORE/'studies/Window45'
    closed=read(path/'done.json')
    report=read(STORE/'reports/Window45.json')
    lock=read(path/'lock.json')
    actions=read(path/'decisions.json')
    assert closed['lock']==digest(lock) and closed['actions']==digest(actions) and digest(closed)==report['seal']
    assert not any(report['promotion'].values())
    labels=targets('dev')
    arms=[entry('Days189',name) for name in ('Index','W2')]
    records={}
    sums=defaultdict(Counter)
    requests=set()
    seen=Counter()
    for k,v in actions.items():
        source=lock['items'][k]
        note=v.get('reason','skip')
        cell=sums[note]
        cell.update(n=1,expanded=int(v['agent']=='open'))
        if 'key' in v:
            key=v['key']
            assert key==source['key'] and key not in requests
            requests.add(key)
            root=STORE/'rpc/search'
            spec=read(root/'calls'/(key+'.json'))['spec']
            attempts=fscall.verify(root,key,spec)
            assert len(attempts)==1
            attempt=attempts[0]
            assert attempt['output']==dict(mode=v['agent'],reason=note)
            seen.update(attempt['usage'])
        else:
            assert not source['preview']['eligible'] and v['agent']=='stay'
        if k not in labels:
            continue
        ids=set(labels[k])
        assert ids
        coverage=[]
        checks=[]
        for i,a in enumerate(arms):
            e=read(a['folder']/'evidence'/(k+'.json'))
            assert digest(e)==source['source'][i]==a['answers'][k]['context']
            coverage.append(ids<=set(e['trace']['ids']))
            checks.append(frame(a,k))
        idx=int(coverage[0])+2*int(coverage[1])
        label=('neither','index','wide','both')[idx]
        change=arms[1]['rows'][k]['score']-arms[0]['rows'][k]['score']
        cell.update(mapped=1)
        cell.update([label])
        cell.update([label+('/up' if change>0 else '/down' if change<0 else '/same')])
        records[k]=dict(note=note,coverage=coverage,archive=digest(checks),addresses=digest(sorted(ids)),
                        wide_delta=change)
    assert requests=={p.stem for p in (STORE/'rpc/search/calls').glob('*.json')}
    assert requests=={p.name for p in (STORE/'rpc/search/raw').iterdir() if p.is_dir()}
    assert len(requests)==report['controller']['calls']
    assert seen['totalTokens']==report['controller']['physical']['totalTokens']
    assert sum(x['n'] for x in sums.values())==45
    info=dict(ledger=digest(report),reasons=sums,records=digest(records),requests=digest(sorted(requests)))
    save(STORE/'reports/Window45-labels.json',dict(summary=info,details=records))
    print('decision coverage audit',len(records),'mapped',dict(sums))


if __name__=='__main__':
    assert __debug__
    inspect()
