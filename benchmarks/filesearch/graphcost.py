"""Charge compilation once per unique input prefix. Never charge it as a query retry."""
from fsdata import *
from fscall import verify
from trial import outputs
from grade import read_answers
def extract(folder):
    ans,_=read_answers(folder);builds={}
    for k,a in sorted(ans.items()):
        ctx=read(folder/'evidence'/(k+'.json'));assert digest(ctx)==a['context']
        for key in ctx['trace'].get('build',[]):
            unit=read(OUT/'build'/(key+'.json'))
            assert digest(unit)==ctx['trace']['revision'] and unit['prefix']==a['prefix'] and unit['key']==key
            base=OUT/'rpc/search'
            spec=read(base/'calls'/(key+'.json'))['spec']
            assert (spec['part'],spec['prefix'],spec['id'],spec['benchmark'])==('conditional-index',a['prefix'],'build.'+a['prefix'],a['suite'])
            if key not in builds:
                runs=verify(base,key,spec);z=runs[-1]
                builds[key]=dict(suite=a['suite'],prefix=a['prefix'],attempts=len(runs),wall=sum(r['wall'] for r in runs),usage=z['usage'],cases=[])
            builds[key]['cases'].append(k)
    totals=dict(calls=len(builds),cases=sum(len(x['cases']) for x in builds.values()),wall=sum(x['wall'] for x in builds.values()),tokens=sum(x['usage']['totalTokens'] for x in builds.values()))
    save(folder/'build-cost.json',dict(builds=builds,digest=digest(builds),totals=totals))
    return totals
if __name__=='__main__':print(extract(outputs(*sys.argv[1:])))
