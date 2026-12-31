"""Resolve two partial clues in post-score LongMemEval coverage only. All scoring remains frozen."""
from collections import defaultdict
from functools import cache
import sys
from unittest.mock import patch

from fsdata import SRC, OUT, digest, read, save, stamp, filehash
import transport_campaign as transport

SUPPLEMENT=OUT/'proof/partial-labels-v3.json'
ALLOWED={'982b5123_abs':[(40,1,'user')],'gpt4_c27434e8_abs':[(1,1,'user')]}
PANEL='8ac02c00e7969a1dd323f0224ba4ea0a7087bc1307bdddffe7c9e607af576c82'
LONG='d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442'
CODE='996032bee7c8236e16c76425c3be0deee0c00c0fd1aeff721ebd4b18c5b9a1bb'
FILES=['partial_labels.py','test_partial_labels.py','PARTIAL_LABELS.md']
BASE=transport.forward


def manifest():
    from support import PATHS,outputs
    assert filehash(PATHS['long'])==LONG and filehash(SRC/'support.py')==CODE
    return dict(previous=transport.guard(),annotator=CODE,source=LONG,panel=PANEL,
                additions={k:filehash(SRC/k) for k in FILES},
                retained={n:{f:filehash(outputs(n,'confirm')/f) for f in ('answers.json','scores.json')}
                          for n in ('Lite8','F8')})


def validate():
    x=read(SUPPLEMENT)
    assert x['details']==manifest() and x['digest']==digest(x['details'])
    return x['digest']


def original_flags(row):
    return [(i,j,t['role']) for i,s in enumerate(row['haystack_sessions'],1)
            for j,t in enumerate(s,1) if t.get('has_answer')]


def records(k, question, raw, n, groups):
    assert k in ALLOWED and raw['question_id']==k and k.endswith('_abs')
    assert raw['question'].strip()==question.strip() and len(raw['haystack_sessions'])==n
    assert raw['answer'].startswith('The information provided is not enough.')
    assert original_flags(raw)==ALLOWED[k]
    for i,session in enumerate(raw['haystack_sessions'],1):
        for j,turn in enumerate(session,1):
            lines=groups[i,j]
            assert turn['content'].strip()==''.join(row['body'] for row in lines).strip()
            assert all(row['role']==turn['role'] for row in lines)
    # The original evaluator calls this "unannotated". Preserve all scores.
    return [],[]


def check_population():
    from support import material
    from confirm_panel import confirm
    z=confirm()
    assert z['id']==PANEL
    data=material('long')
    keys=[v['q']['id'] for v in z['items'] if v['suite']=='long']
    assert len(set(keys))==len(keys)==40
    conflicts={k:original_flags(data[k]) for k in keys if bool(original_flags(data[k]))==k.endswith('_abs')}
    assert conflicts==ALLOWED
    return conflicts


def audit(name):
    import support
    guard=validate()
    check_population()
    original=support.labels
    reached=set()

    def labels(s,k,bank,view,prefix,n,question):
        if s!='long' or k not in ALLOWED:
            return original(s,k,bank,view,prefix,n,question)
        db,_=support.connect(dict(bank=bank,view=view,prefix=prefix,n=n))
        groups=defaultdict(list)
        try:
            for x in support.table(db).values():
                groups[x['f'],x['t']].append(x)
        finally:
            db.close()
        check=records(k,question,support.material(s)[k],n,groups)
        reached.add(k)
        return check

    with patch.object(support,'labels',labels):
        rec=support.inspect(name,'confirm')
    assert reached==set(ALLOWED)
    for k in ALLOWED:
        assert rec['rows']['long__'+k]==dict(kind='unannotated',missing=[])
    assert guard==validate()
    print('Only partial abstention clues excluded from support',name,sorted(reached),guard)


def forward(name,cmd,log):
    if cmd==['support.py','confirm',name]:
        return transport.original.ORIGINAL(name,['partial_labels.py','annotate',name],log)
    return BASE(name,cmd,log)


def main():
    assert __debug__
    op=sys.argv[1]
    if op=='seal':
        from batch import owner
        with owner():
            print('flags',check_population())
            data=manifest()
            if not SUPPLEMENT.exists():
                save(SUPPLEMENT,dict(at=stamp(),details=data,digest=digest(data)))
            print('Post-score coverage',validate())
        return
    before=validate()
    if op=='annotate':
        assert len(sys.argv)==3 and ('confirm',sys.argv[2]) in set(transport.campaign.steps([]))
        audit(sys.argv[2])
    else:
        assert op in ('check','replay','run','plan')
        print(stamp(),'Post-score coverage',before,flush=True)
        with patch.object(transport,'forward',forward):
            transport.main()
    assert before==validate()


if __name__=='__main__':main()
