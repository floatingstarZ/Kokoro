"""Study V2. Freeze compatible source snapshots, blind inputs, imports and evaluation."""
from fsdata import *
from reserve import V,N,load,base
from pathlib import Path
from contextlib import contextmanager,ExitStack
from unittest.mock import patch
import importlib,shutil,re,threading,sqlite3
import library,grade,cost,batch,dependency,engine,fscall,allowance,weekly,transport_campaign
from confirm_panel import mmdecode
STAGES=('dev','probe','p85','k','y','extra','quick','edge','p2','p3')
def rows_for(split):
    assert split in STAGES
    if split in ('k','y'):return load(split)['items']
    dev=cases('dev')
    if split=='dev':return dev
    extra=[r for r in dev if r['suite'] not in CORE]
    if split=='extra':return extra
    # Three unused folds of 9 per core plus the remaining core tail. No labels.
    fold={'probe':0,'p85':0,'p2':1,'p3':2}.get(split,0)
    target=[]
    for s in CORE:
        rows=sorted((r for r in dev if r['suite']==s),key=lambda r:digest(['v2/probe',ident(r)]))
        target.extend(rows[9*fold:9*fold+9] if split!='quick' else rows[:2])
    if split=='p85':target+=extra
    if split=='edge':target=[r for r in dev if r['suite'] in ('long','beam','life')]
    return sorted(target,key=lambda r:digest(['v2/order',ident(r)]))
def data_seal(split,rows):
    files={'PLAN.md':filehash(N/'PLAN.md'),'panel':filehash(PANEL),'archive':filehash(OUT/'index-audit.json')}
    if split in ('k','y'):
        dest=base(split)
        proof=read(dest/'checked.json')
        assert proof['index']==filehash(dest/'index.json') and proof['panel']==filehash(dest/'panel.json')
        for name,key in proof['checks'].items():assert filehash(N/name)==key
        files.update(checked=filehash(dest/'checked.json'),index=proof['index'],reserve=proof['panel'])
        if split=='y':
            files['schedule']=filehash(dest/'schedule.json')
            assert read(dest/'schedule.json')['mab']['driver']==read(dest/'mab/driver.json')['events']
        with patch.object(library,'OUT',V):
            assert {r['bank']+'/'+str(r['view']):filehash(library.linkpath(r)) for r in rows}==read(dest/'index.json')['views']
    return dict(count=len(rows),items=digest(rows),files=files)
def valid(x):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,54}',x):raise ValueError('bad study name')
    return x
def root(name):return V/'studies'/valid(name)
def arm_dir(name,arm):return root(name)/'arms'/valid(arm)
def methods(arms):
    out={}
    for arm,(module,mode) in arms.items():
        valid(arm);assert re.fullmatch('[a-z][a-z_0-9]*',module)
        method=importlib.import_module(module)
        assert mode in method.MODES and Path(method.__file__).resolve().parent in (N,SRC)
        out[arm]=(method,mode)
    return out
def sources(plan):
    # Include every v1 Python adapter and all loaded v2 modules. A later sibling need not rewrite old campaigns.
    if not re.fullmatch(r'[A-Z0-9_-]+\.md',plan):raise ValueError('plan')
    paths=set(SRC.glob('*.py'))|{N/f for f in ('xn','flow.py','protocol.py','reserve.py','reserve_mab.py','boundaries.py','PLAN.md',plan)}
    for module in list(sys.modules.values()):
        f=getattr(module,'__file__',None)
        if f and Path(f).resolve().parent==N and f.endswith('.py'):paths.add(Path(f).resolve())
    return {str(p.relative_to(SRC)):filehash(p) for p in sorted(paths)}
def freeze(name,split,arms,plan):
    methods(arms);rows=rows_for(split)
    dest=root(name)
    d=dict(name=name,split=split,arms=arms,plan=plan,inputs=data_seal(split,rows),
           code=sources(plan),runtime=dependency.dependencies(),weekly=weekly.STOP_PERCENT)
    assert __debug__ and d['weekly']==20
    if split in ('k','y'):
        assert 'W2' in arms and arms['W2']==['wide2','fixed'] and len(arms)>=2
        save(V/'proof'/(split+'-once.json'),dict(study=name,digest=digest(d)))
    for path,key in d['code'].items():
        f=dest/'source'/path;f.parent.mkdir(parents=True,exist_ok=True)
        if not f.exists():shutil.copyfile(SRC/path,f)
        assert filehash(f)==key
    dependency.backup(dest/'source',d['runtime'])
    save(dest/'lock.json',d)
    if not (dest/'frozen.json').exists():save(dest/'frozen.json',dict(at=stamp(),digest=digest(d)))
    print('sealed',stamp(),name,split,len(rows),list(arms),digest(d),flush=True)
def verify(name):
    dest=root(name);d=read(dest/'lock.json');sp=d['split']
    assert __debug__ and d['name']==name and d['weekly']==weekly.STOP_PERCENT==20
    assert digest(d)==read(dest/'frozen.json')['digest']
    if sp in ('k','y'):
        assert read(V/'proof'/(sp+'-once.json'))==dict(study=name,digest=digest(d))
    for path,k in d['code'].items():
        assert filehash(SRC/path)==filehash(dest/'source'/path)==k,path
    dependency.verify(dest/'source',d['runtime'])
    m=methods(d['arms']);rows=rows_for(sp)
    assert data_seal(sp,rows)==d['inputs']
    check_closure(d)
    return d,m,rows
def check_closure(d):
    for module in list(sys.modules.values()):
        f=getattr(module,'__file__',None)
        if not f or not f.endswith('.py'):continue
        p=Path(f).resolve()
        if p.parent in (N,SRC):assert d['code'].get(str(p.relative_to(SRC)))==filehash(p),f
def panel_keys(split,rows):
    assert rows==rows_for(split)
    p=load(split);gold={}
    for s,h in p['sources'].items():
        path=base(split)/'private'/(s+'.json');assert filehash(path)==h
        gold[s]=mmdecode(path.read_bytes()) if s=='meme' else read(path)
    return {ident(r):gold[r['suite']][r['q']['id']] for r in rows}
def warm_cache(spec):
    # No broad imports. Only a new identical request for a development item may copy an old complete response.
    k=digest(spec);stage=spec['stage'];rel=Path('rpc')/stage;old=OUT/rel;new=V/rel
    item=Path('calls')/(k+'.json')
    if (new/item).exists() or not (old/item).is_file():return
    history=fscall.verify(old,k,spec)
    if not history or history[-1]['status']!='ok':return
    shutil.copytree(old/'raw'/k,new/'raw'/k,dirs_exist_ok=True)
    save(new/item,read(old/item))
    assert fscall.verify(new,k,spec)==history
    save(V/'imports'/stage/(k+'.json'),dict(source=filehash(old/item),key=k))
@contextmanager
def bindings(split,rows):
    def provider(sp,only):
        assert sp==split and only=='all'
        return rows
    with ExitStack() as ctx:
        for module in (grade,cost,fscall):ctx.enter_context(patch.object(module,'OUT',V))
        ctx.enter_context(patch.object(grade,'cases',provider))
        if split in ('k','y'):
            ctx.enter_context(patch.object(library,'OUT',V))
            ctx.enter_context(patch.object(grade,'keys_for',lambda records:panel_keys(split,records)))
            if split=='y':ctx.enter_context(patch.object(grade,'LOCK',base('y')/'schedule.json'))
        else:
            original=fscall.make_spec
            allowed={(r['suite'],r['q']['id'],r['prefix']) for r in rows}
            def cached(*args,**kw):
                spec=original(*args,**kw)
                assert (spec['benchmark'],spec['id'],spec['prefix']) in allowed
                warm_cache(spec)
                return spec
            ctx.enter_context(patch.object(fscall,'make_spec',cached))
        yield
@contextmanager
def control(name,live):
    if not live:
        def offline(*a,**kw):raise RuntimeError('offline mode')
        with patch.object(fscall.tr,'invoke',offline):yield
        return
    assert __debug__ and weekly.STOP_PERCENT==20
    a=allowance.Admission(['v2',name])
    original=fscall.lease
    @contextmanager
    def guarded():
        with original() as slot:
            a.take()
            yield slot
    with transport_campaign.halt_on_error(allowance.STOP),patch.object(fscall,'lease',guarded):
        a.poll()
        try:yield
        finally:
            print(stamp(),'admitted',a.admitted,flush=True)
