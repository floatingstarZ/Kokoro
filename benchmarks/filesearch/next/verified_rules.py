"""Show that a compiled action is identical to drawing the selected stored execution, without a model call."""
from protocol import *
from ledger2 import *
import compiled,evolve
def check():
    proof=read(V/'proof/evolution.json')
    assert digest(compiled.RULES)==digest(proof['main']['program'])
    assert digest(evolve.train())==digest(proof)
    seed=read(V/'proof/signals.json')['rows']
    rows=cases('dev');samples=evolve.read_trials()
    from routekit import decide,measure
    selections={ident(r):decide(seed[ident(r)],compiled.RULES) for r in rows}
    output={k:samples[a][k]['reader'] for k,a in selections.items()}
    def actual(r):
        k=ident(r);method=selections[k]
        assert measure(r)==seed[k]
        info,query,schema=compiled.prepare(r,'auto',False)
        trace=info['trace'];assert trace['routing']['action']==method
        source=OUT/'experiments'/method/'dev'
        expected=read(source/'inference'/(k+'.json'))
        req=fscall.make_spec('reader',query,schema,r,'answer')
        assert digest(req)==expected['key']==output[k]
        assert trace['calls']==expected['calls']
        old=read(source/'evidence'/(k+'.json'))
        assert info['body']==old['body'] and trace['ids']==old['trace']['ids']
        fscall.verify(OUT/'rpc/reader',output[k],req)
        return dict(path=method,key=output[k],search=trace['calls'])
    with control('compiled-check',False):
        values=batch.batch('verify-policy',rows,actual,4)
    rec=dict(proof=digest(proof),selections=digest(selections),rows=values,code={f:filehash(N/f) for f in ('verified_rules.py','compiled.py','routekit.py')})
    save(V/'proof/compiled.json',rec)
    print('compiled equal',len(values),Counter(selections.values()),digest(rec))
if __name__=='__main__':check()
