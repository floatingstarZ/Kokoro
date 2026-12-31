"""Local forensic reader for a sealed question. No requests, retrieval decisions or writes."""
import argparse
import json
import re

from fsdata import OUT, read, digest, filehash
from grade import read_answers, outputs
from compare import index, sealed
from retrieve import connect,table
from fscall import verify


def slot(seq,num):
    return seq.index(num)+1 if num in seq else None


def call(stage,key):
    home=OUT/'rpc'/stage
    obj=read(home/'calls'/(key+'.json'))
    attempts=verify(home,key,obj['spec'])
    return dict(stage=stage,role=obj['spec']['part'],key=key,attempts=len(attempts),
                status=attempts[-1]['status'],model=obj['spec']['model'],
                seconds=round(sum(x['wall'] for x in attempts),3),
                tokens=sum(x.get('usage',{}).get('totalTokens',0) for x in attempts))


def inspect(folder,uid):
    answers,_=read_answers(folder)
    a=answers[uid]
    audit=read(folder/'audit.json')
    for path,value in audit['sha'].items():
        assert filehash(folder/path)==value
    z=sealed(folder/'scores.json')[uid]
    ctx=read(folder/'evidence'/(uid+'.json'))
    assert z['reader']==a['key'] and digest(ctx)==a['context']
    j=read(folder/'judgments'/(uid+'.json'))
    assert j['answer']==a['key'] and z['judge']==j['calls']
    tr=ctx['trace']
    marked={}
    if (folder/'support.json').exists():
        ss=read(folder/'support.json')
        assert digest(ss['rows'])==ss['digest']
        marked=ss['rows'].get(uid,{})
    deps=[call('search',key) for key in a['calls']]
    if a['key'] is not None:
        deps.append(call('reader',a['key']))
    else:
        assert a['failed_stage']=='search' and deps[-1]['key']==a['failed_inference']
    deps.extend(call('judge',key) for key in j['calls'].values())
    return a,z,ctx,j,marked,deps


def describe(split,uid,arms,lines=(),text=False,full=False):
    item=index(split)[uid]
    assert all(re.fullmatch(r'[A-Za-z0-9_-]+',arm) for arm in arms)
    out=dict(id=uid,split=split,prefix=item['prefix'],arms={})
    if text:
        out.update(search_question=item['q']['retrieval'],reader_question=item['q']['query'])
    loaded={n:inspect(outputs(n,split),uid) for n in arms}
    requested=list(dict.fromkeys([*lines,*(i for _,_,_,_,m,_ in loaded.values()
                                          for group in m.get('refs',[]) for i in group)]))
    if requested:
        db,_=connect(item)
        try:
            src=table(db)
            records={}
            for i in requested:
                v=src[i]
                ref=dict(file=f"S{v['f']:05d}.json",turn=v['t'],segment=v['p'],date=v['dt'],role=v['role'])
                if text:
                    ref['text']=v['body']
                records[str(i)]=ref
            out['source']=records
        finally:
            db.close()
    for arm,(a,z,ctx,j,m,deps) in loaded.items():
        assert a['prefix']==item['prefix']
        tr=ctx['trace'];view=tr.get('open',{})
        ids=tr.get('ids',[])
        routes=[]
        for group,trace in [('retrieval',tr),('open',view)]:
            for i,route in enumerate(trace.get('routes',[])):
                q,scope,seq=route
                info=dict(stage=group,route=i+1,scope=scope,n=len(seq),top=seq[:5],
                          ranks={str(k):slot(seq,k) for k in requested})
                if text:
                    info['query']=q
                routes.append(info)
        lines_by_stage={}
        for num in requested:
            lines_by_stage[str(num)]=dict(
                rank=slot(tr.get('ranking',[]),num),selection_rank=slot(tr.get('selection_rank',[]),num),
                preview=slot(view.get('preview_ids',[]),num),proposed=slot(view.get('selected',[]),num),
                starred=num in tr.get('anchors',[]),visible=slot(ids,num))
        d=dict(path=tr.get('gate',{}).get('path',arm),score=z['score'],visible_tokens=a['memory'],
               visible_segments=len(ids),context_hash=a['context'],evidence=lines_by_stage,
               source_labels=m.get('kind'),routes=routes,requests=deps)
        if z.get('invalid') or z.get('missing_gate'):
            d['technical']={k:z[k] for k in ('invalid','failed_stage','failed_inference','failed_judge','missing_gate') if k in z}
        if text:
            d.update(answer=a['answer'],judgments=j['out'])
        if full:
            d.update(trace=tr,body=ctx['body'])
        out['arms'][arm]=d
    return out


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('split',choices=['dev','test','confirm'])
    p.add_argument('uid')
    p.add_argument('arms',nargs='+')
    p.add_argument('--lines',type=int,nargs='+',default=[])
    p.add_argument('--text',action='store_true',help='show the question, selected sources, answer and grading locally')
    p.add_argument('--full',action='store_true',help='include the entire recorded search trace and evidence locally')
    args=p.parse_args()
    print(json.dumps(describe(**vars(args)),indent=2,ensure_ascii=False))
