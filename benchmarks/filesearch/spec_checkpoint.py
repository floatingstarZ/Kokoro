"""Record and validate a blind inference checkpoint. Does not access grading material or send requests."""
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import sys
from fsdata import OUT,SRC,W,filehash,save,read,digest,ident,cases,sha
from reconcile import parse_runs,check_windows,ts,observations
from batch import owner
import fscall
import special
import engine

ROOT=OUT/'proof'/'pause-spec-000758'
FOLDER=OUT/'experiments/Spec/test'
LOG=OUT/'logs/Spec-test.log'
STOP=W/'STOP'
HISTORY=W/'STOP.spec-000758.cleared'


def replay_missing(row,ref):
    """Run frozen prepare() against real read-only responses up to the exact first missing request."""
    try:
        info,msg,schema=special.prepare(row,'active',False)
    except ValueError as exc:
        assert ref['stage']=='search' and str(exc)=='missing sealed response '+ref['key'],str(exc)
        return None
    assert ref['stage']=='reader'
    assert digest(fscall.make_spec('reader',msg,schema,row,'answer'))==ref['key']
    raw=read(FOLDER/'evidence'/(ident(row)+'.json'))
    assert info['body']==raw['body'] and info['trace']==raw['trace']
    assert info['trace']['calls']==ref['search']
    return raw


def capture(row,ref):
    """Single-threaded and offline. Observe the exact list of generated request keys."""
    keys=[]
    original=fscall.make_spec
    def traced(*args,**kwargs):
        z=original(*args,**kwargs)
        keys.append((z['stage'],digest(z)))
        return z
    with patch.object(fscall,'make_spec',traced):
        replay_missing(row,ref)
    assert keys==[('search',x) for x in ref['search']]+([('reader',ref['key'])] if ref['stage']=='reader' else [])
    return keys


def build():
    assert STOP.exists() and not (FOLDER/'answers.json').exists()
    rows={ident(r):r for r in cases('test')};assert len(rows)==711
    f=FOLDER
    assert read(f/'manifest.json')==read(OUT/'locks/Spec.json')['manifest']
    assert engine.code(special)==read(f/'manifest.json')['source']
    earliest=ts(read(f/'start.json')['at'])
    latest=int(STOP.stat().st_mtime)
    prior=[f,OUT/'durations/Spec/test']
    files={str(p.relative_to(OUT)):filehash(p) for root in prior for p in root.rglob('*') if p.is_file()}
    events={};states={};chron=[];finish=[];paths={}
    for stage in ('search','reader'):
        home=OUT/'rpc'/stage
        for p in sorted((home/'calls').glob('*.json')):
            if p.stat().st_mtime<earliest-2:continue
            obj=read(p);spec=obj['spec']
            if ts(obj['attempts'][0]['start'])<earliest:continue
            uid=spec['benchmark']+'__'+spec['id']
            assert uid in rows and rows[uid]['prefix']==spec['prefix']
            attempts=fscall.verify(home,p.stem,spec)
            assert stage==spec['stage'] and len(attempts) in (1,2)
            chron.extend(ts(x['start']) for x in attempts)
            finish.extend(x['end'] for x in attempts)
            events[p.stem]=dict(stage=stage,history=digest(attempts),n=len(attempts),uid=uid)
            paths.setdefault(uid,[]).append((attempts[0]['start'],stage,p.stem))
            if attempts[-1]['status']=='failed':
                assert uid not in states and all('output' not in v and 'usage' not in v for v in attempts)
                states[uid]=dict(stage=stage,key=p.stem,part=spec['part'],attempts=len(attempts))
                if len(attempts)==2:
                    assert all(x['code']=='workspace routing discovery failed' for x in attempts)
                save(ROOT/'calls'/p.name,obj)
    done={p.stem for p in (f/'inference').glob('*.json')}
    assert not done&set(states) and done|set(states)==set(paths)
    assert (len(done),len(states),len(paths),len(events),len(chron))==(142,10,152,468,475)
    assert max(chron)<=latest and sum(v['attempts'] for v in states.values())==17
    for uid,seq in paths.items():
        ordered=sorted(seq)
        searches=[k for _,s,k in ordered if s=='search']
        readers=[k for _,s,k in ordered if s=='reader']
        if uid in done:
            a=read(f/'inference'/(uid+'.json'))
            assert a['calls']==searches and readers==[a['key']]
            assert a['context']==digest(read(f/'evidence'/(uid+'.json')))
        else:
            rec=states[uid]
            assert ordered[-1][2]==rec['key']
            rec['search']=searches
            capture(rows[uid],rec)
    log=LOG.read_bytes()
    runs=parse_runs(log.decode().splitlines())
    windows=check_windows(runs,sorted(chron))
    assert len(windows)==8 and min(v['remaining'] for v in windows)==42
    assert observations(read(f/'start.json')['at'])['test','Spec']==runs[0][0]
    cp=dict(files=files,inputs=events,pending=states,last_end=max(finish),last_start=max(chron),stop_time=latest,
            admission=windows,log=sha(log),log_bytes=len(log),marker=filehash(STOP),code=filehash(Path(__file__)))
    save(ROOT/'checkpoint.json',cp)
    return cp


def validate():
    doc=read(ROOT/'checkpoint.json')
    assert doc['code']==filehash(Path(__file__))
    assert sha(LOG.read_bytes()[:doc['log_bytes']])==doc['log']
    assert filehash(HISTORY if HISTORY.exists() else STOP)==doc['marker']
    for n,h in doc['files'].items():
        assert filehash(OUT/n)==h,n
    for key,old in doc['inputs'].items():
        base=OUT/'rpc'/old['stage']
        z=read(base/'calls'/(key+'.json'))
        hist=fscall.verify(base,key,z['spec'])
        assert digest(hist[:old['n']])==old['history'] and old['n']<=len(hist)<=2
    rows={ident(r):r for r in cases('test')}
    failures={}
    for uid,record in doc['pending'].items():
        key=record['key']
        obj=read(ROOT/'calls'/(key+'.json'))
        assert len(obj['attempts'])==record['attempts'] and digest(obj['spec'])==key
        assert obj['digest']==doc['inputs'][key]['history']==digest(obj['attempts'])
        if record['attempts']==2:
            capture(rows[uid],record)
            failures[uid]=record
    assert Counter(v['stage'] for v in failures.values())=={'search':6,'reader':1}
    print('Checkpoint',digest(doc),'files',len(doc['files']),'requests',len(doc['inputs']),
          'pending',len(doc['pending']),'exhausted',len(failures),'last',doc['last_end'],flush=True)
    return failures


if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in (['--capture'],['--check'])
    with owner():
        if sys.argv[1]=='--capture':build()
        validate()
