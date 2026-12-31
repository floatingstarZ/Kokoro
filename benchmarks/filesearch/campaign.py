"""Foreground-only execution of named parts of a single frozen experiment.

No scheduling, services or retries here. Live passes go through the common allowance
and timing checks. All other commands are offline. A failing stage stops the queue.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse, subprocess,sys,time
from fsdata import *
from trial import outputs

# Order affects exact reuse and which arms have direct measurements of end-to-end latency.
PRIMARY=('Lite8','F8','Q8','P8','FlexF','Flex','Spec')
COMPARE=('OLite8','OF8','OFlex')
DIAGNOSTICS=('AM8','RM8','Gate8','Scout8','W2','GF2')
BLOCKS=(
    ('holdout','test',PRIMARY),
    ('independent','confirm',PRIMARY),
    ('templates','test',COMPARE),
    ('mechanism','test',DIAGNOSTICS),
    ('repeat','confirm',DIAGNOSTICS),
    ('extra_templates','confirm',COMPARE))
GATES={'Lite8','Scout8','Gate8','Flex','FlexF'}
OFFICIAL=set(COMPARE)

def blocks(archive=False):
    seq=list(BLOCKS)
    if archive:
        seq.insert(2,('extra_archive','test',('Archive',)))
        seq.insert(3,('repeat_archive','confirm',('Archive',)))
    return seq

def steps(groups,archive=False):
    valid={n for n,_,_ in blocks(archive)}
    if not set(groups)<=valid:raise ValueError('blocks '+str(sorted(valid)))
    for n,sp,arms in blocks(archive):
        if not groups or n in groups:
            for arm in arms:yield sp,arm

def logcmd(label,cmd,log):
    with log.open('a') as stream:
        print(stamp(),*cmd,file=stream,flush=True)
        p=subprocess.run([str(SRC/'run'),*cmd],cwd=SRC,stdout=stream,stderr=subprocess.STDOUT)
    if p.returncode:
        print(stamp(),label,'FAILED',log,flush=True)
        raise subprocess.CalledProcessError(p.returncode,cmd)

def verify_one(sp,n):
    path=outputs(n,sp)
    cfg=read(path/'manifest.json')
    pkg=cfg['trial']['style']
    log=OUT/'logs'/('verify-'+n+'-'+sp+'.log')
    tests=[['audit_eval.py',sp,n],['check_times.py',n,sp],['support.py',sp,n]]
    if n in OFFICIAL:tests.append(['check_official.py',sp,n])
    if n!='Spec':tests.append(['check_boundary.py',pkg,sp,n])
    if n in GATES:tests.append(['check_gate.py',sp,n])
    for args in tests:logcmd(n,args,log)
    print(stamp(),sp,n,'checked',len(tests),'checks',flush=True)

def stage(sp,n,action,background):
    log=OUT/'logs'/(n+'-'+sp+'.log')
    folder=outputs(n,sp)
    print(stamp(),sp,n,action,flush=True)
    if action=='run':
        if (W/'STOP').exists():raise RuntimeError('suspended')
        if not (folder/'costs.json').exists():
            logcmd(n,['meter.py','all',n,sp,'--run'],log)
        else:
            print(stamp(),sp,n,'already sealed, no new calls',flush=True)
        for f in ('judge-end.json','scores.json','answers.json','costs.json'):
            assert (folder/f).exists()
        print(stamp(),sp,n,'sealed',filehash(folder/'scores.json'),flush=True)
    elif action=='replay':
        logcmd(n,['locked.py','audit',n,sp],OUT/'logs'/('replay-'+n+'-'+sp+'.log'))
        print(stamp(),sp,n,'replayed',flush=True)
    needed=['audit.json','timing.json','support.json']
    if n!='Spec':needed.append('boundary.json')
    if n in GATES:needed.append('gate.json')
    if n in OFFICIAL:needed.append('official-templates.json')
    if action=='check' or (action=='run' and any(not (folder/s).exists() for s in needed)):
        return background.submit(verify_one,sp,n)
    return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['plan','run','check','replay'])
    p.add_argument('groups',nargs='*')
    p.add_argument('--archive',action='store_true')
    p.add_argument('--only',nargs='+')
    a=p.parse_args()
    plan=list(steps(a.groups,a.archive))
    if a.only:
        assert set(a.only)<={n for _,n in plan}
        plan=[(sp,n) for sp,n in plan if n in a.only]
    if a.action=='plan':
        from demand import forecast
        forecast(plan)
        return
    assert plan and __debug__
    (OUT/'logs').mkdir(exist_ok=True)
    keys={read(OUT/'locks'/(n+'.json'))['key'] for _,n in plan}
    assert len(keys)==1
    snapshot=read(OUT/'locks'/(next(iter(keys))+'.json'))
    assert next(iter(keys))==digest(snapshot)
    for p,v in snapshot['package'].items():assert filehash(SRC/p)==v,p
    # Only the post-run, offline evidence pass can overlap the next job. There is one live batch at a time.
    with ThreadPoolExecutor(max_workers=1) as verify:
        reviews=[]
        for sp,n in plan:
            for future in reviews:
                if future.done():future.result()
            job=stage(sp,n,a.action,verify)
            if job:reviews.append(job)
        for future in reviews:future.result()
    print(stamp(),'finished',len(plan),a.action,flush=True)

if __name__=='__main__':main()
