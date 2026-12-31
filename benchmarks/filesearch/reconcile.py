"""Offline reconciliation of the campaign's Weekly authorizations with actual RPC attempts.

This deliberately does not consult the live service or grant permission to run. Time is
second-resolution and RPC start is recorded just after admission. The comparison checks
the number of admissions, their spacing and the gating snapshots, not provider billing.
"""
import argparse
import json
import re
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path

from fsdata import OUT, W, digest, read, save, filehash
from progress import identity,progress
from weekly import STOP_PERCENT


def capacity(value):
    if value is None or value <= STOP_PERCENT:
        return 0
    return 1 if value == 21 else 8 if value == 22 else 24 if value <= 28 else 64


def ts(value):
    t = datetime.fromisoformat(value)
    assert t.tzinfo is not None
    return int(t.timestamp())


def observations(after):
    by = defaultdict(list)
    for b in (W / 'weekly.jsonl').read_bytes().splitlines(keepends=True):
        if not b.endswith(b'\n'):
            continue
        rec = json.loads(b)
        task = rec.get('task', [])
        if ts(rec['at']) < ts(after) or not task or Path(task[0]).name != 'locked.py':
            continue
        assert rec['source'] == 'account/rateLimits/read'
        assert task[1]=='all' and task[3] in ('test','confirm') and '--run' in task
        periods=[z['remaining'] for z in rec.get('windows',{}).values() if z.get('minutes')==10080]
        assert rec['weekly']==min(periods,default=None)
        by[(task[3],task[2])].append((rec['at'],rec['weekly'],rec['admitted']))
    return by


def parse_runs(lines):
    runs = []
    pending = []
    for s in lines:
        if m := re.fullmatch(r'Weekly (\S+) (None|\d+) remaining % (\d+) calls admitted',s):
            at,val,n=m.groups()
            if pending and int(n)==0 and capacity(pending[0][1])==0:
                # An initial denial occurs before the launcher enters its try/finally.
                runs.append((pending,0))
                pending=[]
            pending.append((at, None if val=='None' else int(val), int(n)))
        elif m := re.fullmatch(r'Admitted (\d+)',s):
            assert pending
            runs.append((pending,int(m[1])))
            pending=[]
    if pending:
        assert len(pending)==1 and capacity(pending[0][1])==pending[0][2]==0
        runs.append((pending,0))
    return runs


def check_windows(runs,starts):
    """Each interval starts at the recorded count of pre-existing authorizations."""
    assert starts==sorted(starts)
    cursor=0
    observed=[]
    for events,n in runs:
        assert events and events[0][2]==0
        for i,(at,val,prev) in enumerate(events):
            last=events[i+1][2] if i+1<len(events) else n
            used=last-prev
            assert 0 <= used <= capacity(val), (at,val,prev,last)
            if used:
                assert cursor+last <= len(starts)
                first_at=starts[cursor+prev]
                last_at=starts[cursor+last-1]
                assert ts(at)<=first_at
                # Timestamp precision is one second. The capture context is opened after admission.
                assert last_at-ts(at)<=152, (at,last_at-ts(at))
                if i+1<len(events):
                    assert last_at<=ts(events[i+1][0])+2
                observed.append(dict(at=at,remaining=val,attempts=used,
                                     last_start_s=last_at-ts(at)))
            else:
                observed.append(dict(at=at,remaining=val,attempts=0))
        cursor+=n
    assert cursor==len(starts), (cursor,len(starts))
    return observed


def entries(folder):
    ans=read(folder/'answers.json')
    scores=read(folder/'scores.json')
    assert ans['digest']==digest(ans['rows'])==scores['answers']
    assert scores['digest']==digest(scores['rows'])
    assert set(ans['rows'])==set(scores['rows'])
    calls=set()
    for k,item in ans['rows'].items():
        assert item['key']==scores['rows'][k]['reader']
        if item['key'] is not None:
            calls.add(('reader',item['key']))
        else:
            assert item['failed_stage']=='search' and item['answer'] is None
            assert item['calls'][-1]==item['failed_inference']==scores['rows'][k]['failed_inference']
            assert not scores['rows'][k]['judge']
        calls.update(('judge',x) for x in scores['rows'][k]['judge'].values())
        calls.update(('search',x) for x in item['calls'])
    return calls


def raw(stage,key):
    obj=read(OUT/'rpc'/stage/'calls'/(key+'.json'))
    assert digest(obj['spec'])==key and obj['spec']['stage']==stage
    assert digest(obj['attempts'])==obj['digest']
    return obj['attempts']


def audit(final=False):
    when,lock=identity()
    assert STOP_PERCENT==20
    snap=progress()
    observed=observations(when['at'])
    seen=set()
    physical=Counter()
    slots=defaultdict(list)
    checked=[]
    for rec in snap['stages']:
        if rec['stage'] not in ('checked','sealed'):
            assert not final, rec
            break
        sp,name=rec['split'],rec['arm']
        folder=OUT/'experiments'/name/sp
        log=OUT/'logs'/f'{name}-{sp}.log'
        runs=parse_runs(log.read_text().splitlines())
        checks=[evt for seq,_ in runs for evt in seq]
        assert checks and checks==observed[sp,name],(sp,name)
        required=entries(folder)
        new=required-seen
        seen.update(required)
        starts=[]
        fresh=Counter()
        for stage,key in sorted(new):
            for a in raw(stage,key):
                if ts(a['start']) < ts(when['at']):
                    continue
                begin=ts(a['start'])
                end=ts(a['end'])
                assert 0<=a['slot']<8 and begin<=end
                slots[a['slot']].append((begin,end))
                starts.append(begin)
                fresh[stage]+=1
                fresh['attempts']+=1
                fresh['success' if a['status']=='ok' else 'fail']+=1
                fresh['recorded_tokens']+=a.get('usage',{}).get('totalTokens',0)
                if 'usage' not in a:
                    fresh['without_usage']+=1
        physical.update(fresh)
        polls=check_windows(runs,sorted(starts))
        checked.append(dict(split=sp,arm=name,unique_dependencies=len(required),
                            unseen_dependencies=len(new),actual=dict(fresh),polls=polls,
                            log=filehash(log),receipts=digest(sorted(required))))
    for seq in slots.values():
        seq.sort()
        assert all(a[1]<=b[0] for a,b in zip(seq,seq[1:]))
    if final:
        assert snap['checked']==len(snap['stages'])==len(checked)
        assert set(observed)=={(x['split'],x['arm']) for x in checked}
        # Check for any post-freeze attempts outside these arms, including failed attempts.
        for stage in ('reader','judge','search'):
            for p in (OUT/'rpc'/stage/'calls').glob('*.json'):
                if (stage,p.stem) not in seen:
                    assert all(ts(a['start'])<ts(when['at']) for a in raw(stage,p.stem))
    return dict(freeze=when,final=final,stop=STOP_PERCENT,trials=checked,
                attempts_by_slot={str(k):len(v) for k,v in slots.items()},
                total=dict(physical),allowance=lock['package']['allowance.py'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--final',action='store_true')
    p.add_argument('--save',action='store_true')
    a=p.parse_args()
    obj=audit(a.final)
    print('Complete arm/split pairs',len(obj['trials']),'Actual',obj['total'])
    print('Gate observations',sum(len(x['polls']) for x in obj['trials']))
    if a.save:
        output=OUT/'proof'/('weekly-'+digest(obj)[:16]+'.json')
        save(output,obj)
        print(output)
