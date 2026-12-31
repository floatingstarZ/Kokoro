"""One controlled comparison on a fresh panel. Both answer sets close before either arm is graded."""
from protocol import *
import flow,standard_reader,paircheck,zpanel,zproject
from reader import prompt
from contextlib import contextmanager
from argparse import ArgumentParser
ORIGINAL={'ZFiles':{'W2std':['standard_reader','wide']},'ZArchive':{'HReplay':['standard_reader','archive']}}

def arms():
    return {n:v.copy() for n,v in ORIGINAL.items()}

def group_rows(name):
    assert name in ORIGINAL
    rows=zpanel.frozen()['items']
    if name=='ZFiles':return rows
    seal=read(zproject.BOX/'seal.json')
    keep=seal['records']
    assert seal['panel']==digest(rows) and seal['pin']==paircheck.AMB
    assert set(keep)=={ident(r) for r in rows if r['suite']!='replay'}-set(seal['excluded'])
    return [r for r in rows if ident(r) in keep]

def layout_for(r):
    template,schema=prompt(r,paircheck.MARKER,'standard')
    assert template.count(paircheck.MARKER)==1
    spec=fscall.make_spec('reader',template,schema,r,'answer')
    spec.pop('input')
    return template,spec
def layout(rows):
    return {ident(r):digest(layout_for(r)) for r in rows}

def preflight():
    # No answer calls. Check all question-specific templates and files before touching upstream.
    rows=group_rows('ZFiles')
    if not (V/'studies/Y528/done.json').exists():
        assert not (zproject.BOX/'seal.json').exists()
    ans={};m=methods(ORIGINAL['ZFiles'])['W2std']
    with control('Preflight',False),patch.object(library,'OUT',V):
        for i,r in enumerate(rows):
            info,msg,schema=m[0].prepare(r,m[1],False)
            template,spec=layout_for(r)
            assert msg==template.replace(paircheck.MARKER,info['body'])
            assert info['body'] and not info['trace']['calls']
            assert spec['schema']==schema
            ans[ident(r)]=dict(key=digest(fscall.make_spec('reader',msg,schema,r,'answer')),
                               prompt=digest([template,spec]),context=digest(info['body']))
    save(zpanel.DEST/'wide-preflight.json',ans)
    print('safe templates',len(ans),digest(ans))
def inputs(name,rows):
    checked=read(zpanel.DEST/'checked.json')
    assert checked['panel']==filehash(zpanel.DEST/'panel.json')
    assert checked['index']==filehash(zpanel.DEST/'index.json')
    assert rows==group_rows(name)
    h=layout(rows)
    proof=read(zpanel.DEST/'wide-preflight.json')
    assert all(h[k]==proof[k]['prompt'] for k in h)
    with patch.object(library,'OUT',V):
        views=read(zpanel.DEST/'index.json')['views']
        for r in rows:assert filehash(library.linkpath(r))==views[r['bank']+'/'+str(r['view'])]
    seal=read(zproject.BOX/'seal.json')
    assert seal['after']==digest(read(V/'studies/Y528/done.json'))
    for f,v in seal['source'].items():assert filehash(N/f)==v
    if name=='ZArchive':
        for r in rows:
            item,query,schema=standard_reader.prepare(r,'archive',False)
            assert item['trace']['reference']==digest(seal)
    return dict(items=digest(rows),count=len(rows),panel=filehash(zpanel.DEST/'checked.json'),
                provenance=digest(seal),layout=digest(h),preflight=digest(proof))
def code():
    d=sources('ZFINAL.md')
    for f in ('ZPLAN.md','CUTOFF.md','NEXT-QUESTION.md','zflow.py','zpanel.py','zproject.py',
              'standard_reader.py','paircheck.py','test_projection.py','test_zflow.py'):
        d['next/'+f]=filehash(N/f)
    return d
def campaigns(freeze=False):
    assert __debug__ and weekly.STOP_PERCENT==20
    tables=arms();out={}
    modules={s:methods(m) for s,m in tables.items()}
    for name,defs in tables.items():
        rows=group_rows(name)
        a=inputs(name,rows)
        assert rows and len(rows)==len({ident(r) for r in rows})
        dest=root(name)
        d=dict(name=name,split='z',arms=defs,plan='ZFINAL.md',inputs=a,code=code(),
               runtime=dependency.dependencies(),weekly=weekly.STOP_PERCENT)
        if freeze:
            for f,h in d['code'].items():
                path=dest/'source'/f;path.parent.mkdir(parents=True,exist_ok=True)
                if not path.exists():shutil.copyfile(SRC/f,path)
                assert filehash(path)==h
            dependency.backup(dest/'source',d['runtime'])
            save(dest/'lock.json',d)
            if not (dest/'frozen.json').exists():save(dest/'frozen.json',dict(at=stamp(),digest=digest(d)))
        assert d==read(dest/'lock.json') and digest(d)==read(dest/'frozen.json')['digest']
        for f,h in d['code'].items():assert filehash(dest/'source'/f)==filehash(SRC/f)==h
        dependency.verify(dest/'source',d['runtime'])
        check_closure(d)
        out[name]=(d,modules[name],rows)
    digest_map={n:digest(d) for n,(d,_,_) in out.items()}
    if freeze:save(V/'proof/z-once.json',digest_map)
    assert read(V/'proof/z-once.json')==digest_map
    print('two linked panels',digest_map,flush=True)
    return out

def scoring_only(rows):
    bank=zpanel.frozen()
    gold={s:read(zpanel.DEST/'private'/(s+'.json')) for s in {r['suite'] for r in rows}}
    return {ident(r):gold[r['suite']][r['q']['id']] for r in rows}

@contextmanager
def use(rows):
    def provider(sp,part):
        assert (sp,part)==('z','all')
        return rows
    with ExitStack() as ctx:
        for module in (library,grade,cost,fscall):ctx.enter_context(patch.object(module,'OUT',V))
        ctx.enter_context(patch.object(grade,'cases',provider))
        ctx.enter_context(patch.object(grade,'keys_for',scoring_only))
        yield

def evidence_frame(name,arm,k):
    f=arm_dir(name,arm);r=read(f/'inference'/(k+'.json'));z=read(f/'evidence'/(k+'.json'))
    assert r['context']==digest(z)
    root=V/'rpc/reader';key=r['key'];spec=read(root/'calls'/(key+'.json'))['spec']
    n=len(fscall.verify(root,key,spec))
    req=read(root/'raw'/key/str(n)/'request.json')['params']
    return z['body'],req['input'][0]['text'],spec

def verify_pair(records):
    templates=read(zpanel.DEST/'wide-preflight.json')
    index={}
    for name,(d,m,rows) in records.items():
        for a in m:
            data,man=grade.read_answers(arm_dir(name,a))
            assert man['lock']==digest(d) and set(data)==set(map(ident,rows))
            for k,x in data.items():
                record=index.setdefault(k,{})
                if a=='W2std':assert x['key']==templates[k]['key']
                record[a]=x['key']
    pairs=0;empty=0
    for r in group_rows('ZFiles'):
        k=ident(r);template,spec=layout_for(r)
        wide=evidence_frame('ZFiles','W2std',k)
        assert templates[k]['context']==digest(wide[0])
        assert wide[1]==template.replace(paircheck.MARKER,wide[0])
        for a in index[k]:
            if a=='W2std':continue
            origin='ZArchive' if a=='HReplay' else 'ZFiles'
            other=evidence_frame(origin,a,k)
            if a=='HReplay':assert other[0]==standard_reader.archived(r)['body']
            if not other[0]:
                assert a=='HReplay' and other[1]==template.replace(paircheck.MARKER,'')
                empty+=1
            else:
                paircheck.check_readers(template,spec,other,wide)
            pairs+=1
    seal=dict(record=digest(index),template=digest(templates),n=len(index),pairs=pairs,empty=empty,
              external_scope='conditional on provided evidence only')
    save(V/'proof/z-frame-pairs.json',seal)
    print('verified actual reader inputs',seal,flush=True)
    return seal
def run(live=False,lanes=8):
    assert 1<=lanes<=8
    fscall.check_env(); work=campaigns()
    assert not live or not all((root(name)/'done.json').exists() for name in work)
    with control('Z200',live):
        for name,(d,m,rows) in work.items():
            with use(rows):
                for a,(method,mode) in m.items():flow.infer(d,a,method,mode,rows,live,lanes)
        verify_pair(work)
        for name,(d,m,rows) in work.items():
            receipts={}
            with use(rows):
                for a in m:
                    f=arm_dir(name,a)
                    grade.score(f,live and not (f/'scores.json').exists(),lanes)
                    receipts[a]=flow.audit_arm(d,a)
            check_closure(d)
            end=root(name)/'done.json'
            if not end.exists():save(end,dict(at=stamp(),lock=digest(d),receipts=receipts))
            assert read(end)['receipts']==receipts and read(end)['lock']==digest(d)
        save(V/'proof/z-complete.json',{n:digest(read(root(n)/'done.json')) for n in work})
        print('COMPLETE Z200',flush=True)
def main():
    parser=ArgumentParser(allow_abbrev=False)
    cmds=parser.add_subparsers(dest='cmd',required=True)
    cmds.add_parser('preflight',allow_abbrev=False)
    cmds.add_parser('freeze',allow_abbrev=False)
    cmd=cmds.add_parser('run',allow_abbrev=False)
    cmd.add_argument('--live',action='store_true')
    cmd.add_argument('--lanes',type=int,choices=range(1,9),default=8)
    args=parser.parse_args()
    if args.cmd=='preflight':return preflight()
    with batch.owner():
        if args.cmd=='freeze':campaigns(True)
        else:run(args.live,args.lanes)
if __name__=='__main__':
    try:main()
    except Exception:
        if allowance.STOP.exists():sys.exit(10)
        raise
