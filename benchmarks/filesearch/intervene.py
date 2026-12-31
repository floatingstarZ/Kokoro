"""Certify what is held constant in the 8k addresses-vs-retrieval experiment."""
from collections import Counter,defaultdict
from statistics import fmean
import sys
from fsdata import *
from trial import outputs
from compare import sealed
from grade import read_answers
from library import nt
from bounded import WINDOW

def measure(split,left='A8',right='R8',fixed='F8'):
    paths={n:outputs(n,split) for n in [left,right,fixed]}
    tables={n:read_answers(f)[0] for n,f in paths.items()}
    costs={n:sealed(f/'costs.json') for n,f in paths.items()}
    scores={n:sealed(f/'scores.json') for n,f in paths.items()}
    asked=set(tables[left])
    assert all(set(rows)==asked for group in (tables,costs,scores) for rows in group.values())
    result={};stats=defaultdict(Counter)
    for key in sorted(asked):
        items={n:read(f/'evidence'/(key+'.json')) for n,f in paths.items()}
        a,b,c=[items[n]['trace'] for n in (left,right,fixed)]
        assert all(0<nt(obj['body'])==obj['memory_tokens']<=WINDOW for obj in items.values())
        assert all(digest(obj)==tables[n][key]['context'] for n,obj in items.items())
        assert a['calls']==b['calls'] and not c['calls']
        assert costs[left][key]['search']==costs[right][key]['search']
        # Check that the rank control uses identical planning, preview, OPEN and follow-up queries.
        for field in set(a)|set(b):
            if field not in ('point_sha','file_reads','ids','anchors','address_action'):
                assert a.get(field)==b.get(field),(key,field)
        suggested=a.get('open',{}).get('selected',[])
        assert bool(suggested)==a['address_action'] and not b['address_action'] and not c['address_action']
        same=items[left]['body']==items[right]['body']
        if not suggested:assert same
        if not a['calls']:
            assert items[left]==items[fixed] and tables[left][key]['key']==tables[fixed][key]['key']
        if same:assert tables[left][key]['key']==tables[right][key]['key']
        record=dict(suite=tables[left][key]['suite'],same=same,opens='open' in a,selected=bool(suggested),
            anchored=len(suggested),memories={n:f['memory_tokens'] for n,f in items.items()},
            calls=len(a['calls']),abs_difference=abs(items[left]['memory_tokens']-items[right]['memory_tokens']))
        result[key]=record
        for s in ('all',record['suite']):
            stat=stats[s];stat.update(n=1,selected=record['selected'],opened=record['opens'],changed=not same,
                                       model_decisions=record['calls'],unchanged=not record['calls'])
            if not same and scores[left][key]['score'] is not None:
                d=scores[left][key]['score']-scores[right][key]['score']
                stat.update(win=d>0,tie=d==0,loss=d<0)
    for s,c in stats.items():
        diffs=[v['abs_difference'] for v in result.values() if s in ('all',v['suite'])]
        c['mean_absolute_tokens']=round(fmean(diffs),2);c['max_absolute_tokens']=max(diffs)
    obj=dict(rows=result,digest=digest(result),summary=stats,ledgers={n:digest(data) for n,data in scores.items()})
    suffix='' if left=='A8' else '-'+left+'-'+right+'-'+fixed
    save(OUT/'analysis'/('intervention-'+split+suffix+'.json'),obj)
    print(split,stats['all'])
    return obj
if __name__=='__main__':measure(*sys.argv[1:])
