"""Freeze a comparison together; then allow one-way blind inference and offline check/replay."""
import argparse, importlib, re, shutil, contextlib
from fsdata import *
import engine,grade,cost,graphcost
from trial import outputs
from compare import sealed
from confirm_panel import CX,confirm,mmdecode
from fscall import check_env
from batch import owner
import dependency
ADDONS=('locked.py','dependency.py','check_mab.py','audit_eval.py','audit_confirm.py','audit_data.py','run','confirm-mab','check_blind.py','check_boundary.py','check_official.py','sensitivity.py','public.py','grade.py','mab_offline.py','confirm_panel.py','confirm_mab.py','cost.py','graphcost.py','compare.py','CONFIRM.md',
        'weekly.py','allowance.py','meter.py','check_times.py','check_gate.py','check_match.py',
        'intervene.py','support.py','policy_dev.py','pick.py','cheap_signals.py','rules.py',
        'test_bounded.py','test_allowance.py','test_neighborhoods.py','test_citations.py',
        'test_episode.py','source_coverage.py','check_onehop.py','check_archive.py','test_graph.py',
        'results.py','route_stats.py','value.py','roles_dev.py','role_signal.py','card.py','demand.py',
        'PLAN.md','DEV.md','RELATED.md','campaign.py','test_campaign.py','crosscheck.py','robustness.py')
def confirm_rows(split,only):
    assert split=='confirm' and only=='all'
    return confirm()['items']
def confirm_keys(rows):
    cf=confirm()
    assert rows==cf['items']
    gold={}
    for s,v in cf['sources'].items():
        f=CX/'private'/(s+'.json');assert filehash(f)==v
        gold[s]=mmdecode(f.read_bytes()) if s=='meme' else read(f)
    return {ident(r):gold[r['suite']][r['q']['id']] for r in rows}
def make(name,split):
    assert re.fullmatch(r'[a-zA-Z0-9_-]+',name)
    folder=outputs(name,'dev')
    m=read(folder/'manifest.json')
    v=m['trial']
    assert v['name']==name and v['only']=='all' and v['split']=='dev'
    assert m['source']==engine.code(importlib.import_module(v['style']))
    assert m['policy']==filehash(SRC/'PLAN.md')
    assert digest(cases('dev'))==m['rows'] and m['panel']==panel()['id']
    if split=='test':
        return {**m,'trial':{**v,'split':'test'},'rows':digest(cases('test'))}
    assert split=='confirm'
    return {**m,'trial':{**v,'split':'confirm'},'rows':digest(confirm_rows('confirm','all')),'panel':confirm()['id']}
def package():
    return {p:filehash(SRC/p) for p in ADDONS}
def lock_all(names,plan):
    assert len(names)>=2 and len(names)==len(set(names))
    assert re.fullmatch(r'[A-Za-z0-9_-]+\.md',plan)
    records={}
    for name in names:
        dev=outputs(name,'dev')
        scores=sealed(dev/'scores.json')
        assert len(scores)==189
        assert not any((outputs(name,sp)/'answers.json').exists() for sp in ('test','confirm'))
        records[name]=dict(manifest=make(name,'test'),confirm=make(name,'confirm'),dev=digest(scores))
    from source_coverage import verify as verify_closure
    verify_closure(names)
    sources={}
    for entry in records.values():
        for filename,checksum in entry['manifest']['source'].items():
            assert sources.setdefault(filename,checksum)==checksum
    shared=dict(sources=sources,deps=dependency.dependencies(),group=records,package=package(),plan=plan,design=filehash(SRC/plan),index=filehash(OUT/'index-audit.json'),schedule=filehash(CX/'panel.json'))
    key=digest(shared);d=OUT/'locks';d.mkdir(exist_ok=True)
    save(d/(key+'.json'),shared)
    for name,item in records.items():save(d/(name+'.json'),dict(key=key,**item))
    dependency.backup(d/'code'/key,shared['deps'])
    for p in sorted(set((*ADDONS,plan,*sources))):
        dest=d/'code'/key/p;dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists():shutil.copyfile(SRC/p,dest)
        assert filehash(dest)==filehash(SRC/p)
    rec=d/(key+'.time.json')
    if not rec.exists():save(rec,dict(key=key,at=stamp()))
    save(CX/'schedule.json',dict(mab=dict(driver=read(CX/'mab/driver.json')['events'])))
    print('frozen',read(rec),names)
    return key
def check(name,split):
    entry=read(OUT/'locks'/(name+'.json'));group=entry['key'];freeze=read(OUT/'locks'/(group+'.json'))
    assert group==digest(freeze) and freeze['package']==package()
    dependency.verify(OUT/'locks/code'/group,freeze['deps'])
    for p,h in {**freeze['sources'],**freeze['package'],freeze['plan']:freeze['design']}.items():
        assert filehash(SRC/p)==filehash(OUT/'locks/code'/group/p)==h,p
    assert filehash(SRC/freeze['plan'])==freeze['design']
    assert filehash(CX/'panel.json')==freeze['schedule'] and filehash(OUT/'index-audit.json')==freeze['index']
    assert read(CX/'schedule.json')['mab']['driver']==read(CX/'mab/driver.json')['events']
    assert read(OUT/'locks'/(group+'.time.json'))['key']==group
    for n,r in freeze['group'].items():
        assert read(OUT/'locks'/(n+'.json'))==dict(key=group,**r)
    cfg=entry['manifest' if split=='test' else 'confirm']
    assert make(name,split)==cfg
    return cfg
@contextlib.contextmanager
def bind(split):
    # Dependency-inject only the frozen blind sample and the gold provider. No scoring logic is patched.
    if split!='confirm':
        yield
        return
    vals=engine.panel,engine.cases,grade.cases,grade.keys_for,grade.LOCK
    try:
        engine.panel=confirm;engine.cases=grade.cases=confirm_rows;grade.keys_for=confirm_keys;grade.LOCK=CX/'schedule.json'
        yield
    finally:
        engine.panel,engine.cases,grade.cases,grade.keys_for,grade.LOCK=vals
def run(name,split,stage,live,lanes):
    assert split in ('test','confirm') and 1<=lanes<=8
    cfg=check(name,split);f=outputs(name,split);v=cfg['trial']
    check_env()
    with bind(split):
        if stage in ('infer','all','audit'):
            args=argparse.Namespace(name=name,split=split,method=v['style'],mode=v['mode'],only=v['only'],run=live and stage!='audit',lanes=lanes)
            engine.run(args)
            assert read(f/'manifest.json')==cfg
        if stage in ('judge','all','audit'):
            assert read(f/'manifest.json')==cfg
            with owner():
                if live and not (f/'judge-start.json').exists():save(f/'judge-start.json',dict(at=stamp(),answers=filehash(f/'answers.json')))
                assert read(f/'judge-start.json')['answers']==filehash(f/'answers.json')
                grade.score(f,live and stage!='audit' and not (f/'scores.json').exists(),lanes)
                if not (f/'judge-end.json').exists():save(f/'judge-end.json',dict(at=stamp(),scores=filehash(f/'scores.json')))
                assert read(f/'judge-end.json')['scores']==filehash(f/'scores.json')
                cost.audit(name,split,True)
                print('build',graphcost.extract(f))
    assert cfg==check(name,split)
def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest='cmd',required=True)
    lock=sub.add_parser('freeze');lock.add_argument('plan');lock.add_argument('names',nargs='+')
    for cmd in ('infer','judge','audit','all'):
        r=sub.add_parser(cmd);r.add_argument('name');r.add_argument('split',choices=['test','confirm'])
        r.add_argument('--lanes',type=int,default=8);r.add_argument('--run',action='store_true')
    a=p.parse_args()
    if a.cmd=='freeze':
        with owner():lock_all(a.names,a.plan)
    else:
        assert not (a.cmd=='audit' and a.run)
        run(a.name,a.split,a.cmd,a.run,a.lanes)
if __name__=='__main__':main()
