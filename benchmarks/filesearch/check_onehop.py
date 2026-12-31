"""Account for every activation and compare answer templates without evidence."""
from collections import defaultdict,Counter
from fsdata import *
from grade import outputs,read_answers
from confirm_panel import confirm
import cheap_signals
from check_match import verify

def inspect(split):
    names=('Q8','P8','F8');rec=verify(split,*names)
    assert not rec['diff']
    data={n:read_answers(outputs(n,split))[0] for n in names}
    rows=confirm()['items'] if split=='confirm' else cases(split)
    stats=defaultdict(Counter)
    seen=set();routed=set()
    for r in rows:
        key=ident(r);a,p,f=[data[n][key] for n in names]
        sig=cheap_signals.inspect(r)
        calls=a['calls']
        assert len(calls)==int(sig['interleaved'])<=1
        assert not p['calls'] and not f['calls']
        assert max(z['memory'] for z in (a,p,f))<=8192
        if calls:
            t=read(outputs('Q8',split)/'evidence'/(key+'.json'))['trace']
            assert 'open' not in t and t['expand']['initial_tokens']==t['preview']<=2850
            pg=read(outputs('P8',split)/'evidence'/(key+'.json'))['trace']
            assert pg['lexical']['initial_sha']==t['expand']['initial_sha']
            call=read(OUT/'rpc/search/calls'/(calls[0]+'.json'))
            assert call['spec']['part']=='expand'
            routed.add(a['bank'])
        else:
            assert a==p==f
        seen.add(a['bank'])
        for s in (r['suite'],'all'):
            stats[s].update(n=1,activated=bool(calls),different=a['key']!=p['key'],
                differs_fixed=a['key']!=f['key'],program_differs_fixed=p['key']!=f['key'])
    result=dict(counts=stats,archives=len(seen),routed=len(routed),templates=rec['digest'],answers={n:digest(v) for n,v in data.items()})
    save(OUT/'analysis'/('onehop-'+split+'.json'),result)
    print(split,stats['all'],len(routed),'of',len(seen),'archives')
if __name__=='__main__':inspect(*sys.argv[1:])
