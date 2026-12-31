"""Reconcile archived second-round attempts with actual admission records and lane ownership."""
from collections import defaultdict
from datetime import datetime
import json
import sys

from ledger2 import W,V,read,digest,save,filehash,SRC
from verify2 import DEV,PANEL
import weekly

LOOP = ('search','reader','judge')


def block(group, keys):
    if group=='Z200':
        names = ('ZFiles','ZArchive')
    else:
        names = (group,)
    frozen,closed = [],[]
    for name in names:
        folder = V/'studies'/name
        lock = read(folder/'lock.json')
        assert lock['weekly']==weekly.STOP_PERCENT==20
        assert lock['code']['weekly.py']==filehash(SRC/'weekly.py')
        assert lock['code']['allowance.py']==filehash(SRC/'allowance.py')
        frozen.append(read(folder/'frozen.json')['at'])
        closed.append(read(folder/'done.json')['at'])
    start,end = min(frozen),max(closed)
    attempts = sorted(t for t in keys if start<=t[0]<=end)
    assert all(start<=t[0]<=t[1]<=end for t in attempts)
    logs = []
    for line in (W/'weekly.jsonl').read_text().splitlines():
        v = json.loads(line)
        if v.get('task')==['v2',group] and start<=v['at']<=end:
            assert v['source']=='account/rateLimits/read'
            logs.append({k:v[k] for k in ('at','admitted','weekly')})
    if not attempts:
        assert not logs or all(l['admitted']==0 for l in logs)
        return dict(calls=0,observations=logs)
    # Each new take happens after the recorded poll. Timestamps are second-resolution.
    assert logs and logs[0]['admitted']==0
    for i,log in enumerate(logs):
        lo = log['admitted']
        hi = logs[i+1]['admitted'] if i+1<len(logs) else len(attempts)
        margin = log['weekly']-20
        assert margin>0 and log['at']<=attempts[lo][0]
        size = 64 if margin>8 else 24 if margin>2 else 8 if margin>1 else 1
        assert 0<hi-lo<=size,(group,i,lo,hi,size)
        age = datetime.fromisoformat(attempts[hi-1][0])-datetime.fromisoformat(log['at'])
        assert age.total_seconds()<=151
    return dict(calls=len(attempts),observations=logs,attempts=digest(attempts))


def audit(mode):
    panels = list(DEV)
    if mode!='dev':
        panels+=list(PANEL)
    if mode=='all':
        assert (V/'proof/z-complete.json').exists()
        panels.append('Z200')
    ranges = [(read(V/'studies'/key/'frozen.json')['at'],read(V/'studies'/key/'done.json')['at'])
              for key in (DEV if mode=='dev' else [*DEV,*PANEL])]
    last = max(r[1] for r in ranges)
    if mode=='all':
        last = max(read(V/'studies'/n/'done.json')['at'] for n in ('ZFiles','ZArchive'))
    by_lane = defaultdict(list)
    attempts = []
    for stage in LOOP:
        for p in sorted((V/'rpc'/stage/'calls').glob('*.json')):
            if (V/'imports'/stage/p.name).exists():
                continue
            call = read(p)
            for i,a in enumerate(call['attempts']):
                if a['start']>last:
                    continue
                assert a['status']=='ok' or i<len(call['attempts'])-1
                assert 0<=a['slot']<8
                t = (a['start'],a['end'],stage,p.stem,i,a['slot'])
                by_lane[a['slot']].append(t)
                attempts.append(t)
    for lane,items in by_lane.items():
        end = ''
        for x in sorted(items):
            assert end<=x[0]<=x[1],(lane,end,x[0])
            end = x[1]
    proofs = {name:block(name,attempts) for name in panels}
    assert sum(x['calls'] for x in proofs.values())==len(attempts)
    levels = [r['weekly'] for x in proofs.values() for r in x['observations']]
    if mode!='dev':
        totals = read(V/'proof'/('usage-with-z.json' if mode=='all' else 'usage.json'))
        assert len(attempts)==sum(s['attempts'] for s in totals['stages'].values())
    result = dict(attempts=len(attempts),lanes=len(by_lane),readings=len(levels),
                  minimum=min(levels),maximum=max(levels),gates=proofs)
    save(V/'proof'/('admission-'+mode+'.json'),result)
    print('checked admission',mode,len(attempts),'attempts',len(by_lane),'lanes',len(levels),'readings',
          min(levels),max(levels))


if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in (['dev'],['y'],['all'])
    audit(sys.argv[1])
