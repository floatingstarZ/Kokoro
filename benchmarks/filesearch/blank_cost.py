"""Recover censored Reader cost if and only if both attempts actually failed with an empty final field."""
from fsdata import *
from trial import outputs
from fscall import verify
from grade import read_answers
from compare import sealed
from results import rollup_cost
def validate_blank(row,key,body):
    base=OUT/'rpc/reader'
    obj=read(base/'calls'/(key+'.json'));spec=obj['spec']
    assert spec['prefix']==row['prefix'] and spec['id']==row['id'] and spec['part']=='answer'
    attempts=verify(base,key,spec)
    assert len(attempts)==2
    for i,x in enumerate(attempts,1):
        raw=base/'raw'/key/str(i)
        assert x['status']=='failed' and x['code']=='text'
        inp=read(raw/'request.json')['params'];reply=read(raw/'response.json')['params']
        assert body in inp['input'][0]['text']
        assert inp['threadId']==reply['threadId'] and reply['item']['type']=='agentMessage'
        assert not json.loads(reply['item']['text'])['answer'].strip()
    return attempts
def audit(name,split):
    folder=outputs(name,split);answers,man=read_answers(folder);scores=sealed(folder/'scores.json')
    assert any(a.get('invalid') for a in answers.values())
    out={}
    for k,a in answers.items():
        assert bool(scores[k].get('invalid'))==bool(a.get('invalid'))
        ev=read(folder/'evidence'/(k+'.json'))
        assert digest(ev)==a['context']
        v={j:a[j] for j in ['prefix','suite','id','bank','memory','preview']}
        v.update(n=len(ev['trace']['ids']),reader=Counter(),search=Counter(),judge=Counter())
        for stage,keys in [('search',a['calls']),('reader',[a['key']]),('judge',scores[k]['judge'].values())]:
            for key in keys:
                base=OUT/'rpc'/stage
                spec=read(base/'calls'/(key+'.json'))['spec']
                assert (spec['benchmark'],spec['id'],spec['prefix'])==(a['suite'],a['id'],a['prefix'])
                runs=verify(base,key,spec)
                if runs[-1]['status']!='ok':
                    assert a.get('invalid') and stage=='reader'
                    validate_blank(a,key,ev['body'])
                v[stage].update(calls=1,attempts=len(runs))
                for x in runs:
                    v[stage].update(wall=x['wall'])
                    if x['status']=='ok':v[stage].update(x['usage'])
                    else:v[stage].update(failures=1,unreported=1)
        out[k]=v
    costs=rollup_cost(out)
    save(folder/'costs.json',dict(rows=out,digest=digest(out),costs=costs,usage='successful attempts only, failed tokens unavailable'))
    print(name,split,costs['all']['reader'])
if __name__=='__main__':audit(*sys.argv[1:])
