"""Content-pinned variant runner, keeping held-out answers and grading separate."""
import importlib, re, shutil, argparse, sys
from fsdata import *
from batch import owner,batch
from fscall import check_env,call
from trial import outputs,SOURCES
from retrieve import nt
def code(method):
    names=sorted(set([*SOURCES,'engine.py',method.__name__+'.py',*method.SOURCES]))
    return {p:filehash(SRC/p) for p in names}
def freeze(folder,rows,method,args):
    src=code(method)
    version=dict(name=args.name,split=args.split,style=method.__name__,only=args.only,mode=args.mode)
    obj=dict(panel=panel()['id'],rows=digest(rows),trial=version,source=src,policy=filehash(SRC/'PLAN.md'))
    if args.run:
        folder.mkdir(parents=True,exist_ok=True)
        for p in src:
            path=folder/'code'/p;path.parent.mkdir(exist_ok=True)
            if not path.exists():shutil.copyfile(SRC/p,path)
            assert filehash(path)==src[p]
        save(folder/'manifest.json',obj)
        if not (folder/'start.json').exists():save(folder/'start.json',dict(at=stamp(),sha=digest(obj)))
    assert read(folder/'manifest.json')==obj and read(folder/'start.json')['sha']==digest(obj)
    return obj
def execute(row,folder,method,mode,live):
    k=ident(row)
    info,query,schema=method.prepare(row,mode,live)
    text=info['body'];tr=info['trace']
    assert len(set(tr['ids']))==len(tr['ids']) and tr['calls']==list(dict.fromkeys(tr['calls']))
    ctx=dict(body=text,trace=tr,prefix=row['prefix'],memory_tokens=nt(text))
    save(folder/'evidence'/(k+'.json'),ctx)
    key,response,cached=call('reader',query,schema,row,'answer',live)
    ans=response['choice'].lower().strip('(). ') if 'choice' in response else response['answer']
    assert ans.strip()
    ansrow=dict(suite=row['suite'],id=row['q']['id'],bank=row['bank'],view=row['view'],prefix=row['prefix'],
                context=digest(ctx),answer=ans,key=key,calls=tr['calls'],memory=ctx['memory_tokens'],preview=tr['preview'])
    save(folder/'inference'/(k+'.json'),ansrow)
    return ansrow
def run(args):
    check_env()
    assert re.fullmatch('[a-z][a-z0-9_]*',args.method)
    method=importlib.import_module(args.method)
    assert args.mode in method.MODES and re.fullmatch(r'[a-zA-Z0-9_-]+',args.name)
    folder=outputs(args.name,args.split)
    rows=cases(args.split,args.only)
    with owner():
        spec=freeze(folder,rows,method,args)
        live=args.run and not (folder/'answers.json').exists()
        if args.split=='test':
            lock=read(OUT/'locks'/f'{args.name}.json')
            assert spec==lock['manifest']
        res=batch('reader-'+args.name,rows,lambda r:execute(r,folder,method,args.mode,live),args.lanes)
        assert code(method)==spec['source']
        out=dict(experiment=digest(spec),rows=res,digest=digest(res))
        save(folder/'answers.json',out)
        if not (folder/'end.json').exists():save(folder/'end.json',dict(at=stamp(),sha=digest(out)))
        print(stamp(),'sealed',digest(out),len(res),'memory',sum(v['memory'] for v in res.values()),flush=True)
def parser():
    p=argparse.ArgumentParser()
    p.add_argument('name');p.add_argument('split',choices=['dev','test'])
    p.add_argument('method');p.add_argument('--mode',default='active')
    p.add_argument('--only',default='all')
    p.add_argument('--lanes',type=int,default=8);p.add_argument('--run',action='store_true')
    return p
if __name__=='__main__':run(parser().parse_args())
