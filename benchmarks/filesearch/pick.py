"""Evaluate programs on the dev cache. Pick one point from the accuracy–cost curve."""
from policy_dev import *
from rules import options
def book():
    obj=read(OUT/'analysis'/'features-dev.json')
    assert obj['hash']==digest(obj['rows']) and obj['code']==filehash(SRC/'cheap_signals.py')
    return {k:v['features'] for k,v in obj['rows'].items()}
def select(active='AM8',base='F8'):
    feat=book()
    paths={base:fixed(base),active:fixed(active)}
    for key in options(next(iter(feat.values()))):
        paths[key]={k:active if options(v)[key] else base for k,v in feat.items()}
    records={n:evaluate(n,v,base) for n,v in paths.items()}
    score=lambda k:records[k]['scores']['core']
    tokens=lambda k:records[k]['costs']['inference_totalTokens_mean']
    best=max(score(n) for n in records)
    eligible=sorted([n for n in paths if score(n)+.01>=best-1e-12],key=lambda n:(tokens(n),-score(n),n))
    chosen=eligible[0]
    index=sorted([k for k in paths if k not in (base,active)],key=lambda k:(-score(k),tokens(k),k))
    candidate=next((n for n in eligible if n in index),index[0])
    same=[k for k in paths if paths[k]==paths[candidate]]
    entry=dict(paths=paths,summary=records,selected=chosen,candidate=candidate,eligible=eligible,
               identical=same,reference=base,active=active,
               sources={p:filehash(SRC/p) for p in ['rules.py','pick.py','cheap_signals.py','policy_dev.py']})
    filename='pick-dev-'+active+'-'+base
    save(OUT/'analysis'/(filename+'.json'),entry)
    rows=compact(records,base);f=W/(filename+'.csv')
    if f.exists():assert f.read_text()==rows
    f.write_text(rows)
    print('candidate',candidate,'chosen',chosen,'same',same,'eligible',eligible)
    for k in [base,active,*index]:
        z=records[k]
        print(k,z['paths'].get(active,0),round(score(k)*100,3),round(tokens(k)),round(z['costs']['inference_wall_p95'],1))
    return entry
if __name__=='__main__':select(*sys.argv[1:])
