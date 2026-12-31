"""Off-policy diagnostic using separately sealed full actions. No new calls are available here."""
from collections import Counter
from pathlib import Path
from statistics import fmean
import sys

from attribution import frame
from defer_rule import uncertainty
from ledger2 import entry,agg,read,V,CORE,digest,filehash,save,stamp

P = V/'proof/deferral'
N = Path(__file__).parent
LOCK = P/'frozen.json'


def design():
    code = {k:filehash(N/k) for k in ('DEFERRAL.md','defer_rule.py','test_defer.py','deferral.py',
                                      'attribution.py','ledger2.py')}
    if not LOCK.exists():
        assert not (V/'studies/Y528/done.json').exists()
        save(LOCK,dict(at=stamp(),code=code))
    frozen = read(LOCK)
    assert frozen['code']==code
    return digest(frozen)


def add(left,right):
    return {key:left.get(key,0)+right.get(key,0) for key in ['wall','calls','totalTokens']}


def study(name):
    assert name in ('Days189','Y528')
    plan = design()
    if name=='Y528':
        assert read(LOCK)['at']<read(V/'studies/Y528/done.json')['at']
    first = entry(name,'Index')
    intents = {k:uncertainty(v['answer']) for k,v in first['answers'].items() if v['suite'] in CORE}
    assert len(intents)==(149 if name=='Days189' else 400)
    save(P/(name+'-signals.json'),dict(trigger=intents,signature=plan))
    base = agg({k:first['costs'][k] for k in intents})
    scores = {}
    for method in ('Ask','W2'):
        later = entry(name,method)
        detailed,costs = {},{}
        counts = {s:Counter() for s in (*CORE,'all')}
        for k,rules in sorted(intents.items()):
            a,b = first['answers'][k],later['answers'][k]
            assert not a['calls'] and a['prefix']==b['prefix']
            assert (a['suite'],a['bank'],a['id'])==(b['suite'],b['bank'],b['id'])
            if method=='Ask':
                assert frame(first,k)['template']==frame(later,k)['template']
                assert len(b['calls']) in (0,1)
                assert b['calls'] or a['key']==b['key']
            else:
                assert not b['calls']
            active = bool(rules)
            new_reader = a['key']!=b['key']
            possible = bool(b['calls']) or new_reader
            second = active and possible
            ac,bc = first['costs'][k],later['costs'][k]
            use = dict(ac)
            if second:
                use['search'] = add(ac['search'],bc['search'])
                if new_reader:
                    use['reader'] = add(ac['reader'],bc['reader'])
                    use['memory'] += bc['memory']
                use['preview'] += bc['preview']
                use['judge'] = bc['judge']
            costs[k] = use
            x,y = first['rows'][k]['score'],later['rows'][k]['score']
            assert x is not None and y is not None
            if not new_reader:
                assert x==y and a['answer']==b['answer']
            effect = y-x
            detailed[k] = dict(trigger=active,eligible=possible,changed=new_reader,delta=effect,used=second)
            for key in (a['suite'],'all'):
                counts[key].update(n=1,trigger=int(active),possible=int(possible),used=int(second),
                    additional_reader=int(second and new_reader),all_delta=effect,prior=x,
                    win=int(second and effect>0),loss=int(second and effect<0),tie=int(second and effect==0),
                    delta=effect if second else 0)
        for s,t in counts.items():
            assert t['win']+t['tie']+t['loss']==t['used']
            if s!='all':
                t['random_delta'] = t['all_delta']*t['used']/t['possible'] if t['possible'] else 0.
        expected = fmean(100*counts[s]['random_delta']/counts[s]['n'] for s in CORE)
        effect = fmean(100*counts[s]['delta']/counts[s]['n'] for s in CORE)
        initial = fmean(100*counts[s]['prior']/counts[s]['n'] for s in CORE)
        full = agg({k:later['costs'][k] for k in intents})
        replay = agg(costs)
        assert replay['reader']==len(intents)+counts['all']['additional_reader']
        assert replay['search']==(counts['all']['used'] if method=='Ask' else 0)
        if name=='Y528':
            assert all(c['n']==80 for k,c in counts.items() if k!='all')
        stats = dict(counts=counts,effect=effect,expected=expected,starting=initial,
                     base=base,full=full,simulated=replay,above_random=effect>expected,
                     cheaper=replay['online']<full['online'],proof=digest([detailed,costs]))
        save(P/(name+'-'+method+'.json'),dict(stats=stats,decisions=detailed,costs=costs))
        scores[method] = stats
        print(name,method,counts['all']['trigger'],counts['all']['used'],
              [counts['all'][key] for key in ('win','tie','loss')],round(effect,3),
              'random',round(expected,3),'online',round(replay['online']),'always',round(full['online']))
    save(P/(name+'.json'),dict(plan=plan,methods=scores,decisions=digest(intents)))


if __name__=='__main__':
    assert __debug__
    for item in sys.argv[1:]:
        study(item)
