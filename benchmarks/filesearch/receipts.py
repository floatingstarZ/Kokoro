"""Deduplicate all RPCs, including exploratory runs and failed attempts. Keep all frame material local."""
from fsdata import *
from grade import read_answers
from fscall import verify
from compare import sealed
from datetime import datetime
import argparse,os,io,csv
from statistics import fmean

def referenced(d):
    answers,man=read_answers(d)
    votes=sealed(d/'scores.json')
    assert answers.keys()==votes.keys()
    calls=[]
    for k,x in answers.items():
        ev=read(d/'evidence'/(k+'.json'))
        assert digest(ev)==x['context']
        for key in x['calls']:calls.append(('search',key))
        if x['key'] is not None:
            calls.append(('reader',x['key']))
        else:
            assert x['failed_stage']=='search' and x['answer'] is None
            assert x['calls'][-1]==x['failed_inference']==votes[k]['failed_inference']
            assert not votes[k]['judge']
        for key in votes[k]['judge'].values():calls.append(('judge',key))
        for key in ev['trace'].get('build',[]):calls.append(('search',key))
    return set(calls),read(d/'start.json')['at']

def collect(folders,strict=False):
    groups=defaultdict(list)
    for p in folders:
        calls,begin=referenced(p)
        for pair in calls:groups[pair].append((begin,p.parent.name+'/'+p.name))
    logical=Counter();paid=defaultdict(Counter);by_trial=defaultdict(Counter)
    nodes={};seen=Counter();time_range=[];slots=Counter();errors=Counter()
    for (stage,key),occurrences in sorted(groups.items()):
        base=OUT/'rpc'/stage;path=base/'calls'/(key+'.json')
        obj=read(path);spec=obj['spec'];attempts=verify(base,key,spec)
        assert stage==spec['stage']
        nodes[stage+'/'+key]=filehash(path)
        logical[stage]+=len(occurrences)
        credited=sorted(occurrences)[0][1]
        for _,tag in occurrences:by_trial[tag]['logical']+=1
        by_trial[credited]['unique_first_use']+=1
        paid[stage]['unique']+=1;seen[spec['part']]+=1
        for i,x in enumerate(attempts,1):
            slot=x['slot'];assert type(slot)==int and 0<=slot<8;slots[slot]+=1
            time_range.extend([x['start'],x['end']])
            bill=paid[stage];bill.update(attempts=1,wall=x['wall'])
            for name,v in x['frames'].items():bill[name+'_frames']+=1
            if x['status']=='ok':
                u=x['usage']
                assert u['totalTokens']==u['inputTokens']+u['outputTokens']
                bill.update(u);bill.update(success=1)
                by_trial[credited]['tokens']+=u['totalTokens']
            else:
                errors[x.get('code','unknown')]+=1
                bill.update(failed=1)
                if not x.get('usage'):bill.update(missing_usage=1)
    if strict:
        disk={(st.name,p.stem) for st in (OUT/'rpc').iterdir() for p in (st/'calls').glob('*.json')}
        assert set(groups)==disk,('not attached',sorted(disk-set(groups))[:4])
        for stage in paid:
            seen_dirs={p.name for p in (OUT/'rpc'/stage/'raw').iterdir() if p.is_dir()}
            assert seen_dirs=={k for s,k in groups if s==stage}
    total=sum(paid.values(),Counter())
    reuse={stage:n-paid[stage]['unique'] for stage,n in logical.items()}
    assert sum(logical.values())==total['unique']+sum(reuse.values())
    assert total['unique']==len(nodes) and total['attempts']==sum(slots.values())
    return dict(folders=sorted(d.parent.name+'/'+d.name for d in folders),all_sealed=strict,by_stage=dict(paid),
                first_reference=dict(by_trial),logical=logical,reuse=reuse,unique=total,errors=errors,
                time=[min(time_range),max(time_range)],slots={str(k):v for k,v in slots.items()},parts=seen,sha=digest(nodes))

def write_bundle(stamp_id,paths):
    assert all(p.is_file() and not p.is_symlink() and p.is_relative_to(ROOT) for p in paths)
    rows=[f"{filehash(p)}  {p.relative_to(ROOT)}\n" for p in sorted(set(paths))]
    body=''.join(rows).encode()
    target=OUT/'proof'/(stamp_id+'.sha256');target.parent.mkdir(exist_ok=True,parents=True)
    if not target.exists():target.write_bytes(body)
    assert target.read_bytes()==body
    return dict(path=str(target.relative_to(ROOT)),n=len(rows),sha=filehash(target))
def seal(strict=True):
    folders=[f.parent for f in (OUT/'experiments').glob('*/*/scores.json')]
    if strict:
        pending=[f for f in (OUT/'experiments').glob('*/*/manifest.json') if f.parent not in folders]
        assert not pending,pending
    record=collect(folders,strict)
    if strict:
        scopes=['index','experiments','rpc','locks','build','confirmation','peer','public','analysis','durations']
        paths=[p for item in scopes for p in (OUT/item).rglob('*') if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts]
        paths.extend([PANEL,OUT/'index-audit.json',D/'inputs'/'manifest.json',LOCK])
        paths.extend(p for p in (D/'inputs').glob('*.json') if p.is_file())
        record['evidence']=write_bundle('sources-'+record['sha'][:12],paths)
    key=digest(record);dest=OUT/'proof'/(key+'.json')
    save(dest,record)
    print(stamp(),key,record['logical'],record['reuse'],record['unique'],record.get('evidence'))
    return dest
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--final',action='store_true')
    seal(parser.parse_args().final)
