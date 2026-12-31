"""Keep frozen launch and admission checks. Stop immediately on transport errors, never auto-resume."""
from contextlib import contextmanager
from functools import partial
import sys
from unittest.mock import patch
from fsdata import OUT,SRC,W,digest,read,save,filehash,stamp
import campaign
import resume_campaign as original
from spec_transport import SUPPLEMENT,CHECKPOINT
from spec_checkpoint import ROOT,STOP

FILES=('transport_campaign.py','spec_transport.py','spec_checkpoint.py','spec_audit.py',
       'TRANSPORT.md','test_transport.py')


def manifest():
    assert digest(read(ROOT/'checkpoint.json'))==CHECKPOINT
    return dict(previous=original.guard(),checkpoint=CHECKPOINT,files={p:filehash(SRC/p) for p in FILES})


def guard():
    doc=read(SUPPLEMENT)
    assert doc['details']==manifest() and doc['digest']==digest(doc['details'])
    return doc['digest']


def seal():
    from batch import owner
    import spec_checkpoint,spec_transport
    with owner():
        assert STOP.exists()
        assert spec_checkpoint.validate()==spec_transport.unavailable()
        details=manifest()
        if not SUPPLEMENT.exists():
            save(SUPPLEMENT,dict(at=stamp(),details=details,digest=digest(details)))
        print('Transport supplement',guard())


def hold(marker,reason):
    try:
        with marker.open('x') as f:
            f.write(f'{stamp()} {reason} · verify service and current Weekly before a manual restart.\n')
    except FileExistsError:
        pass


@contextmanager
def halt_on_error(path=STOP):
    """Only the transport adapter is observed. Do not edit its returns, request data or failure frames."""
    import fscall
    invoke=fscall.tr.invoke
    def protected(*args,**kwargs):
        try:
            return invoke(*args,**kwargs)
        except Exception as exc:
            if not isinstance(exc,ValueError) or str(exc) not in ('text','fields','choice','bad schema'):
                hold(path,'Model transport or service failure')
            raise
    with patch.object(fscall.tr,'invoke',protected):
        yield


def run_spec(live):
    import engine,meter,locked,grade,cost,spec_transport
    missing=spec_transport.unavailable()
    with patch.object(engine,'execute',partial(spec_transport.execute,terminal=missing)), \
         patch.object(grade,'score',spec_transport.score),patch.object(cost,'stages',spec_transport.stages):
        if live:
            meter.run(['all','Spec','test','--run'])
        else:
            locked.run('Spec','test','audit',False,8)


def run_arm(name,sp):
    import meter
    assert (sp,name) in set(campaign.steps([]))
    with halt_on_error():
        if sp=='test':
            if name=='Spec':run_spec(True)
            else:original.invoke('complete',name)
        else:
            meter.run(['all',name,sp,'--run'])


def forward(name,cmd,log):
    if len(cmd)==5 and cmd==['meter.py','all',name,cmd[3],'--run']:
        return original.ORIGINAL(name,['transport_campaign.py','live',name,cmd[3]],log)
    if cmd==['locked.py','audit','Spec','test']:
        return original.ORIGINAL(name,['transport_campaign.py','offline'],log)
    if cmd==['audit_eval.py','test','Spec']:
        return original.ORIGINAL(name,['spec_audit.py','test','Spec'],log)
    return original.command(name,cmd,log)


def main():
    assert __debug__
    op=sys.argv[1]
    if op=='seal':
        seal()
        return
    before=guard()
    if op=='live':
        assert len(sys.argv)==4
        run_arm(*sys.argv[2:])
    elif op=='offline':
        assert len(sys.argv)==2
        run_spec(False)
    else:
        assert op in ('check','run','replay')
        print(stamp(),'Transport supplement',before,flush=True)
        with patch.object(campaign,'logcmd',forward):
            campaign.main()
    assert before==guard()

if __name__=='__main__':main()
