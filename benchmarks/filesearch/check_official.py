"""Use the original Mini700 and two expansion prompt builders for byte-level comparison."""
import argparse
from fsdata import *
from reader import panels,prompt
import mini700_run as m,hs900_extensions as ex
def compare(rows,bodies):
    data={s:{} for s in TOTAL}
    for r in rows:
        k=ident(r);q=r['q'];text=bodies[k]
        assert text and k not in data[r['suite']]
        data[r['suite']][q['id']]=dict(q,native=text)
    def cases_amb():
        for s in CORE:
            if data[s]:yield s,panels()[s],data[s]
    old=m.ARMS,m.cases
    want={}
    try:
        m.ARMS=['native'];m.cases=cases_amb
        for (s,qid,arm),extra,jobs in m.reader_jobs():
            (req,)=jobs
            assert arm=='native' and digest(req[0]) and extra['context']==sha(data[s][qid][arm].encode())
            want[s+'__'+qid]=req
        for s,qid,text,schema,info in ex.extension_readers(data):want[s+'__'+qid]=text,schema
    finally:m.ARMS,m.cases=old
    hashes={}
    for r in rows:
        k=ident(r)
        got=prompt(r,bodies[k],'standard')
        assert got==want[k],k
        hashes[k]=digest(got)
    assert len(hashes)==len(want)==len(rows)
    return hashes
def check(split,name=None):
    from trial import outputs
    from confirm_panel import confirm
    rows=cases(split) if split!='confirm' else confirm()['items']
    if name:
        base=outputs(name,split)
        hashes=compare(rows,{ident(r):read(base/'evidence'/(ident(r)+'.json'))['body'] for r in rows})
        ledger=read(base/'answers.json')['rows']
        for k,h in hashes.items():
            obj=read(OUT/'rpc/reader/calls'/(ledger[k]['key']+'.json'))
            txt=read(base/'evidence'/(k+'.json'))['body']
            from reader import prompt as build
            msg,schema=build(next(r for r in rows if ident(r)==k),txt,'standard')
            assert h==digest((msg,schema)) and obj['spec']['input']==sha(msg.encode()) and schema==obj['spec']['schema']
        save(base/'official-templates.json',dict(n=len(rows),digest=digest(hashes)))
    else:
        hashes=compare(rows,{ident(r):'S00001 @1 U | example sentence.' for r in rows})
    print(split,name,len(rows),digest(hashes))
if __name__=='__main__':check(*sys.argv[1:])
