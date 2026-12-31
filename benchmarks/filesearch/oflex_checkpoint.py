"""Offline continuity check for OFlex/confirm. Never invokes a model or reads labels."""
from pathlib import Path
import sys
from batch import owner
from fsdata import OUT, W, digest, filehash, ident, read, save, sha
from reconcile import parse_runs, check_windows, ts, observations
from confirm_panel import confirm
from trial import outputs
import locked, partial_labels, fscall

PROOF=OUT/'proof/pause-oflex-041415'
F=outputs('OFlex','confirm')
G=OUT/'logs/OFlex-confirm.log'
MARK='0ecc184761abdcd585da4914dba5758353c322c64ce55237b1b8b74515b4ee3e'
CLEARED=W/'STOP.oflex-041415.cleared'

def capture():
    stop=W/'STOP'
    assert filehash(stop)==MARK and not CLEARED.exists()
    assert not (F/'answers.json').exists()
    rows={ident(r):r for r in confirm()['items']}
    at=read(F/'start.json')['at']
    files={str(p.relative_to(OUT)):filehash(p)
           for directory in (F,OUT/'durations/OFlex/confirm') for p in directory.rglob('*') if p.is_file()}
    complete={}
    for p in (F/'inference').glob('*.json'):
        a=read(p)
        assert p.stem in rows and rows[p.stem]['prefix']==a['prefix']
        assert a['context']==digest(read(F/'evidence'/p.name))
        obj=read(OUT/'rpc/reader/calls'/(a['key']+'.json'))
        assert fscall.verify(OUT/'rpc/reader',a['key'],obj['spec'])[-1]['status']=='ok'
        complete[p.stem]=a['key']
    starts=[]; ends=[]; failures={}; events={}
    for stage in ('reader','judge','search'):
        base=OUT/'rpc'/stage
        for p in (base/'calls').glob('*.json'):
            if p.stat().st_mtime<ts(at)-2:continue
            obj=read(p)
            if ts(obj['attempts'][0]['start'])<ts(at):continue
            spec=obj['spec']
            attempts=fscall.verify(base,p.stem,spec)
            assert len(attempts)==1 and stage==spec['stage']=='reader'
            uid=spec['benchmark']+'__'+spec['id']
            assert uid in rows and rows[uid]['prefix']==spec['prefix']
            entry=attempts[0]
            starts.append(ts(entry['start']));ends.append(entry['end'])
            events[p.stem]=dict(uid=uid,history=digest(attempts),status=entry['status'])
            if entry['status']=='failed':
                assert uid not in complete and uid not in failures and 'output' not in entry
                assert (F/'evidence'/(uid+'.json')).is_file()
                failures[uid]=p.stem
                save(PROOF/'calls'/p.name,obj)
            else:
                assert complete[uid]==p.stem
    assert (len(rows),len(complete),len(failures),len(events))==(300,261,8,232)
    assert max(starts)<=int(stop.stat().st_mtime)
    log=G.read_bytes()
    runs=parse_runs(log.decode().splitlines())
    assert len(runs)==1 and observations(at)['confirm','OFlex']==runs[0][0]
    windows=check_windows(runs,sorted(starts))
    assert len(windows)==4 and min(v['remaining'] for v in windows)==35
    doc=dict(code=filehash(Path(__file__)),files=files,complete=complete,events=events,
             failures=failures,unanswered=sorted(set(rows)-set(complete)),admission=windows,
             last_start=max(starts),last_end=max(ends),stop=stop.read_text(),log=sha(log),count=len(log))
    assert filehash(stop)==MARK
    save(PROOF/'checkpoint.json',doc)

def check():
    doc=read(PROOF/'checkpoint.json')
    assert doc['code']==filehash(Path(__file__))
    assert sha(doc['stop'].encode())==filehash(CLEARED if CLEARED.exists() else W/'STOP')==MARK
    assert sha(G.read_bytes()[:doc['count']])==doc['log']
    for rel,h in doc['files'].items():assert filehash(OUT/rel)==h,rel
    recovered=0
    base=OUT/'rpc/reader'
    for k,old in doc['events'].items():
        obj=read(base/'calls'/(k+'.json'))
        hist=fscall.verify(base,k,obj['spec'])
        assert digest(hist[:1])==old['history']
        if old['status']=='ok':
            assert len(hist)==1
        else:
            assert doc['failures'][old['uid']]==k and len(hist)<=2
            orig=read(PROOF/'calls'/(k+'.json'))
            assert orig['spec']==obj['spec'] and orig['attempts']==hist[:1] and orig['digest']==old['history']
            if len(hist)==2 and hist[1]['status']=='ok':recovered+=1
    if (F/'answers.json').exists():
        assert recovered==len(doc['failures'])
        assert len(list((F/'inference').glob('*.json')))==300
    print('OFlex checkpoint',digest(doc),'files',len(doc['files']),'ready',len(doc['complete']),
          'remaining',len(doc['unanswered']),'failed once',len(doc['failures']),'recovered',recovered,'last',doc['last_end'])

if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in (['--capture'],['--check'])
    with owner():
        assert partial_labels.validate()
        assert locked.check('OFlex','confirm')==read(F/'manifest.json')
        if sys.argv[1]=='--capture':capture()
        check()
