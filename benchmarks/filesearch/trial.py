"""Bounded file agent, independent answer sealing before judges can run."""
import argparse, shutil
from collections import Counter
from fsdata import *
from batch import owner,batch,decide
from fscall import call,check_env
from fsplan import plan,ACTION
from reader import prompt
from retrieve import connect,search,head,pack,split_queries,nt
SOURCES=('batch.py','fsdata.py','fscall.py','fsplan.py','trial.py','retrieve.py','library.py','reader.py')
def find_context(row,style,rev,live):
    query=row['q']['retrieval'];s=row['suite']; keys=[]
    db,meta=connect(row)
    try:
        if style=='fixed':
            first=dict(mode='search',scope='both',queries='-')
        else:
            picked=decide(row,style,live)
            first=picked['action'];keys.append(picked['key'])
        trace=dict(first=first,preview=0,follow=None)
        mode,scope=first['mode'],first['scope']
        fields=split_queries(first['queries'])
        if mode=='skip':return '',dict(**trace,ids=[],calls=keys,ranking=[],routes=[])
        ranking,route=search(db,query,scope,fields)
        if style!='fixed' and meta['total']>51000 and meta['shape']!='examples' and mode!='browse':
            hits=head(db,ranking)
            k,f,_=call('search',plan(row,style,hits),ACTION,row,'follow',live)
            keys.append(k)
            trace.update(preview=nt(hits),preview_sha=sha(hits.encode()),follow=f)
            if f['mode']!='skip':
                more,rr=search(db,query,f['scope'],split_queries(f['queries']))
                orig=ranking
                ranking=list(dict.fromkeys([z[i] for i in range(max(len(orig),len(more))) for z in (orig,more) if i<len(z)]))
                route+=rr
                if f['mode'] in ('browse','timeline'):mode=f['mode']
                if f['scope']!=scope:scope='both'
        body,ids,amount=pack(db,meta,ranking,query,mode,scope,s,'specific' if style=='fixed' else style,rev)
        assert amount==nt(body)
        return body,dict(**trace,ids=ids,calls=keys,ranking=ranking,routes=route)
    finally:db.close()
def outputs(name,split):return OUT/'experiments'/name/split
def execute(row,folder,style,rev,live,readerstyle):
    k=ident(row);start=time.monotonic()
    text,trace=find_context(row,style,rev,live)
    ctx=dict(body=text,trace=trace,prefix=row['prefix'],memory_tokens=nt(text))
    save(folder/'evidence'/(k+'.json'),ctx)
    message,spec=prompt(row,text,readerstyle,rev)
    key,response,cached=call('reader',message,spec,row,'answer',live)
    ans=response['choice'].lower().strip('(). ') if 'choice' in response else response['answer']
    assert ans.strip()
    ansrow=dict(suite=row['suite'],id=row['q']['id'],bank=row['bank'],view=row['view'],prefix=row['prefix'],
                context=digest(ctx),answer=ans,key=key,calls=trace['calls'],memory=ctx['memory_tokens'],preview=trace['preview'])
    save(folder/'inference'/(k+'.json'),ansrow)
    return ansrow
def freeze(folder,rows,version,live):
    src={p:filehash(SRC/p) for p in SOURCES}
    obj=dict(panel=panel()['id'],rows=digest(rows),trial=version,source=src,policy=filehash(SRC/'PLAN.md'))
    if live:
        folder.mkdir(parents=True,exist_ok=True)
        for p in SOURCES:
            path=folder/'code'/p;path.parent.mkdir(exist_ok=True)
            if not path.exists():shutil.copyfile(SRC/p,path)
            assert filehash(path)==src[p]
        save(folder/'manifest.json',obj)
        if not (folder/'start.json').exists():save(folder/'start.json',dict(at=stamp(),sha=digest(obj)))
    assert read(folder/'manifest.json')==obj and read(folder/'start.json')['sha']==digest(obj)
    return obj
def run(args):
    check_env()
    name=args.name;split=args.split;style=args.style;live=args.run
    rows=cases(split,args.only)
    readerstyle=args.reader or style
    version=dict(name=name,split=split,style=style,reader=readerstyle,revision=args.rev,only=args.only)
    folder=outputs(name,split)
    with owner():
        spec=freeze(folder,rows,version,live)
        if (folder/'answers.json').exists():live=False
        res=batch('reader-'+name,rows,lambda r:execute(r,folder,style,args.rev,live,readerstyle),args.lanes)
        out=dict(experiment=digest(spec),rows=res,digest=digest(res))
        save(folder/'answers.json',out)
        if not (folder/'end.json').exists():save(folder/'end.json',dict(at=stamp(),sha=digest(out)))
        print('sealed',digest(out),len(res),'memory',sum(v['memory'] for v in res.values()),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('name');p.add_argument('split',choices=['dev','test','all'])
    p.add_argument('--style',choices=['specific','general','fixed'],default='specific')
    p.add_argument('--reader',choices=['specific','general','standard'])
    p.add_argument('--only',default='all');p.add_argument('--rev',type=int,default=1)
    p.add_argument('--lanes',type=int,default=8);p.add_argument('--run',action='store_true')
    run(p.parse_args())
