"""Freeze together, answer all arms before judging, replay evidence from raw frames."""
from protocol import *
import argparse,statistics,math
def infer(d,arm,method,mode,rows,live,lanes):
    folder=arm_dir(d['name'],arm)
    spec=dict(trial=dict(name=arm,split=d['split'],only='all',style=method.__name__,mode=mode),
              lock=digest(d),rows=digest(rows))
    save(folder/'manifest.json',spec)
    if not (folder/'start.json').exists():save(folder/'start.json',dict(at=stamp(),sha=digest(spec)))
    assert read(folder/'start.json')['sha']==digest(spec)
    live=live and not (folder/'answers.json').exists()
    def do(r):
        t=time.monotonic()
        a=engine.execute(r,folder,method,mode,live)
        f=folder/'first_time'/(ident(r)+'.json')
        if not f.exists():save(f,dict(seconds=round(time.monotonic()-t,5),at=stamp(),answer=digest(a)))
        assert read(f)['answer']==digest(a)
        return a
    results=batch.batch('reader-'+arm,rows,do,lanes)
    check_closure(d)
    out=dict(experiment=digest(spec),rows=results,digest=digest(results))
    save(folder/'answers.json',out)
    if not (folder/'end.json').exists():save(folder/'end.json',dict(at=stamp(),sha=digest(out)))
    assert grade.read_answers(folder)[0]==results
    print(stamp(),'reader sealed',arm,len(results),out['digest'],flush=True)
def audit_arm(d,arm):
    folder=arm_dir(d['name'],arm)
    records=cost.stages(folder,True)
    info=dict(scores=filehash(folder/'scores.json'),answers=filehash(folder/'answers.json'),rows=records,digest=digest(records),costs=cost.summarize(records))
    save(folder/'costs.json',info)
    scores=read(folder/'scores.json')
    print('RESULT',d['name'],arm,{k:round(100*v,3) for k,v in scores['report']['scores'].items()},
          'mean T',round(sum(info['costs'][s].get('totalTokens',0) for s in ('search','reader','judge'))/len(records),1),
          'P95',info['costs']['answer_wall']['p95'],'search',info['costs']['search'].get('calls',0),flush=True)
    return digest(info)
def run(name,part,live,lanes):
    if not __debug__:raise RuntimeError('assertions required')
    assert 1<=lanes<=8
    fscall.check_env()
    d,m,rows=verify(name);dest=root(name)
    assert not live or not (dest/'done.json').exists()
    with bindings(d['split'],rows),control(name,live):
        if part in ('infer','all'):
            for arm,(method,mode) in m.items():infer(d,arm,method,mode,rows,live,lanes)
        if part=='infer':return
        # Complete inference for all arms is a prerequisite to ANY label read.
        for arm in m:
            a,t=grade.read_answers(arm_dir(name,arm))
            assert t['lock']==digest(d) and set(a)==set(map(ident,rows))
        report={}
        for arm in m:
            f=arm_dir(name,arm)
            grade.score(f,live and not (f/'scores.json').exists(),lanes)
            report[arm]=audit_arm(d,arm)
        check_closure(d)
        done=dest/'done.json'
        if not done.exists():save(done,dict(at=stamp(),lock=digest(d),receipts=report))
        assert read(done)['receipts']==report and read(done)['lock']==digest(d)
        print('COMPLETE',name,digest(read(done)),flush=True)
def cli():
    p=argparse.ArgumentParser(allow_abbrev=False)
    sub=p.add_subparsers(dest='cmd',required=True)
    f=sub.add_parser('freeze',allow_abbrev=False)
    f.add_argument('name');f.add_argument('split',choices=STAGES)
    f.add_argument('plan');f.add_argument('arms',nargs='+',metavar='Arm=module:mode')
    s=sub.add_parser('run',allow_abbrev=False)
    s.add_argument('name');s.add_argument('--part',choices=['infer','judge','all'],default='all')
    s.add_argument('--live',action='store_true');s.add_argument('--lanes',type=int,choices=range(1,9),default=8)
    a=p.parse_args()
    if not __debug__:raise RuntimeError('assertions required')
    with batch.owner():
        if a.cmd=='freeze':
            arms={item.split('=')[0]:item.split('=')[1].split(':') for item in a.arms}
            assert len(arms)==len(a.arms)
            freeze(a.name,a.split,arms,a.plan)
        else:run(a.name,a.part,a.live,a.lanes)
if __name__=='__main__':
    try:cli()
    except Exception:
        if allowance.STOP.exists():sys.exit(10)
        raise
