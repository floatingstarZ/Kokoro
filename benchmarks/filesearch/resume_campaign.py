"""Continue the same frozen campaign after the quota service interruption.

The only additions are the two terminal judge records documented in INCIDENT.md.
The original code lock and Weekly gate remain checked. No automations or retries here.
"""
from pathlib import Path
import sys
from unittest.mock import patch
import campaign
from fsdata import OUT,SRC,filehash,digest,read,save,stamp, W

SUPPLEMENT=OUT/'proof/technical-v1.json'
SOURCES=('resume_campaign.py','incident_score.py','incident_audit.py','INCIDENT.md','paused.py')
EVIDENCE=OUT/'proof/pause-afd7a64f6e493320'
ORIGINAL=campaign.logcmd


def manifest():
    key=read(OUT/'locks/Lite8.json')['key']
    snap=read(OUT/'locks'/(key+'.json'))
    assert digest(snap)==key
    for path,expected in snap['package'].items():
        assert filehash(SRC/path)==expected
    return dict(original=key,pause=digest(read(EVIDENCE/'checkpoint.json')),
                files={p:filehash(SRC/p) for p in SOURCES})


def guard():
    obj=read(SUPPLEMENT)
    assert obj['details']==manifest() and digest(obj['details'])==obj['digest']
    return obj['digest']


def seal():
    from paused import validate
    from incident_score import failures
    from batch import owner
    with owner():
        assert (W/'STOP').exists()
        z=validate(EVIDENCE)
        assert z['stop']==filehash(W/'STOP') and z['weekly_threshold']==20
        assert len(failures())==2
        info=manifest()
        if not SUPPLEMENT.exists():
            save(SUPPLEMENT,dict(at=stamp(),details=info,digest=digest(info)))
        print('Addendum',guard(),'anchored to',info['original'])


def invoke(mode,name):
    """Keep original inference, entry gate and validations. Only score/stages know about failed judge keys."""
    import grade,cost,locked,incident_score
    assert mode in ('complete','audit')
    before=guard()
    with patch.object(grade,'score',incident_score.score),patch.object(cost,'stages',incident_score.stages):
        if mode=='complete':
            import meter
            meter.run(['all',name,'test','--run'])
        else:
            locked.run(name,'test','audit',False,8)
    assert before==guard()


def command(name,cmd,log):
    data=OUT/'experiments'/name/'test'
    if cmd==['meter.py','all',name,'test','--run']:
        cmd=['resume_campaign.py','complete',name]
    elif cmd==['locked.py','audit',name,'test'] and (data/'technical.json').exists():
        cmd=['resume_campaign.py','offline',name]
    elif cmd==['audit_eval.py','test',name] and (data/'technical.json').exists():
        cmd=['incident_audit.py','test',name]
    return ORIGINAL(name,cmd,log)


if __name__=='__main__':
    assert __debug__
    op=sys.argv[1]
    if op=='seal':
        seal()
    elif op in ('complete','offline'):
        assert len(sys.argv)==3
        invoke('complete' if op=='complete' else 'audit',sys.argv[2])
    else:
        assert op in ('check','run','replay')
        print(stamp(),'Technical addendum',guard(),flush=True)
        with patch.object(campaign,'logcmd',command):
            campaign.main()
        guard()
