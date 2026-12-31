"""Offline, single-process paired timing of actual retrieval up to the Reader boundary."""
from ledger2 import *
from protocol import N,methods,bindings,control,rows_for,fscall
from retrieve import nt
import fastgate,platform
from time import perf_counter_ns
SEED='fs/v2/rotate/20261231'
EXTRA={'fastFlex':('Flex','active'),'fastFlexF':('FlexF','fixed')}
def source():
    return {f:filehash(N/f) for f in ('latency.py','fastgate.py','test_fastgate.py','TIMING.md')}
def plan():
    f=V/'proof/timing-plan.json'
    if not f.exists():
        assert not (V/'proof/y-once.json').exists()
        save(f,dict(at=stamp(),seed=SEED,source=source(),extra=EXTRA))
    return design()
def design():
    z=read(V/'proof/timing-plan.json')
    assert z['source']==source() and z['seed']==SEED and digest(z['extra'])==digest(EXTRA)
    return digest(z)
def metrics(values):
    return dict(n=len(values),mean_ms=fmean(values),median_ms=quantile(values,.5),p95_ms=quantile(values))
def validate(row,pack,answer,original,alt):
    info,msg,schema=pack
    k=ident(row)
    key=digest(fscall.make_spec('reader',msg,schema,row,'answer'))
    assert key==answer['key'],(k,'request key mismatch')
    assert digest(original)==answer['context']
    ctx=dict(body=info['body'],trace=info['trace'],prefix=row['prefix'],memory_tokens=nt(info['body']))
    assert ctx['trace']['calls']==answer['calls'] and ctx['memory_tokens']==answer['memory']
    if alt:
        details=ctx['trace']['gate']['features']
        assert set(details)=={'records','archive','interleaved'}
        rich=original['trace']['gate']['features']
        assert details=={i:rich[i] for i in details}
        original['trace']['gate']['features']=details
    assert digest(ctx)==digest(original),(k,'unexpected evidence change')
    return digest([key,ctx])
def run(study):
    assert study in ('Unread45','Y528') and __debug__
    signature=design()
    root=V/'studies'/study
    complete=read(root/'done.json')
    d=read(root/'lock.json')
    methods_all=methods(d['arms'])
    if study=='Unread45':methods_all={a:methods_all[a] for a in ('W2','FlexF','Flex')}
    frozen={a:entry(study,a) for a in methods_all}
    methods_all.update({a:(fastgate,mode) for a,(_,mode) in EXTRA.items()})
    target=V/'proof'/('timing-'+study+'.json')
    records=rows_for(d['split'])
    assert digest(records)==d['inputs']['items']
    order=sorted(records,key=lambda r:digest([SEED,ident(r)]))
    names=sorted(methods_all)
    times={k:{} for k in names};proofs={k:{} for k in names}
    t0=stamp()
    with control(study,False),bindings(d['split'],records):
        for i,r in enumerate(order):
            k=ident(r);q=i%len(names)
            seq=names[q:]+names[:q]
            for a in seq:
                module,mode=methods_all[a]
                alt=a in EXTRA
                origin=frozen[EXTRA[a][0] if alt else a]
                start=perf_counter_ns()
                pack=module.prepare(r,mode,False)
                elapsed=perf_counter_ns()-start
                times[a][k]=elapsed/1_000_000
                ctx=read(origin['folder']/'evidence'/(k+'.json'))
                proofs[a][k]=validate(r,pack,origin['answers'][k],ctx,alt)
                del ctx,pack
            if (i+1)%25==0:print(stamp(),study,i+1,'/',len(order),flush=True)
    sums={a:metrics(list(ts.values())) for a,ts in times.items()}
    effects={}
    for fast,(a,_) in EXTRA.items():
        deltas=[times[a][k]-times[fast][k] for k in times[a]]
        effects[fast]=dict(faster=sum(t>0 for t in deltas),paired=metrics(deltas),
                           mean_saved_fraction=1-sums[fast]['mean_ms']/sums[a]['mean_ms'])
    deterministic=dict(plan=signature,study=digest(complete),order=digest([ident(r) for r in order]),
                       proofs={a:digest(p) for a,p in proofs.items()})
    if target.exists():assert read(target)['verified']==deterministic
    else:
        save(target,dict(start=t0,end=stamp(),os=platform.system(),machine=platform.machine(),
                         verified=deterministic,summary=sums,paired=effects,milliseconds=times))
    print(study,len(records),'fully checked',digest(deterministic),flush=True)
    print(read(target)['summary'])
    print(read(target)['paired'])
if __name__=='__main__':
    if sys.argv[1:]==['plan']:print(plan())
    else:run(sys.argv[1])
