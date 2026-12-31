"""Post-score wrapper for a single previously unsupported partial abstention clue."""
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import sys

import support
from ledger2 import V, SRC, digest, entry, filehash, read, save
from partial_labels import LONG, CODE, original_flags
from protocol import rows_for

HERE = Path(__file__).resolve().parent
KEY = 'e5ba910e_abs'
FLAG = [(23,1,'user')]
CLOSED = '48f4ccad45758c8a04eab1d185ffa600fc8562b2b0eae43b4e9bbddf63f65a7c'
WEIGHTS = '98bf96de24833e5b242e2c73945c15b9779efe2760a3ac54488e3fae5c9c7068'


def records(key, question, row, n, groups):
    assert row['question_id']==key==KEY and key.endswith('_abs')
    assert row['question'].strip()==question.strip() and row['question_type']=='multi-session'
    assert len(row['haystack_sessions'])==n==48 and len(row['answer_session_ids'])==2
    assert row['answer'].startswith('The information provided is not enough.')
    assert original_flags(row)==FLAG
    turns = {(i,j):t for i,s in enumerate(row['haystack_sessions'],1) for j,t in enumerate(s,1)}
    assert not set(groups).difference(turns)
    for location,turn in turns.items():
        lines = groups[location]
        assert turn['content'].strip()==''.join(y['body'] for y in lines).strip()
        assert all(y['role']==turn['role'] for y in lines)
    return [],[]


def files():
    assert filehash(support.PATHS['long'])==LONG and filehash(SRC/'support.py')==CODE
    assert filehash(V/'proof/navigation/weights.json')==WEIGHTS
    assert digest(read(V/'studies/Y528/done.json'))==CLOSED
    from source2 import ARMS
    archives = {arm:entry('Y528',arm)['folder'] for arm in ARMS}
    return dict(panel=CLOSED,source=LONG,labels=CODE,weights=WEIGHTS,exception=FLAG,
                files={k:filehash(HERE/k) for k in ('PARTIAL_Y.md','partial_y.py','source2.py','navigation.py')},
                arms={arm:{f:filehash(p/f) for f in ('answers.json','scores.json','costs.json')}
                      for arm,p in archives.items()})


def population():
    series = support.material('long')
    keys = [r['q']['id'] for r in rows_for('y') if r['suite']=='long']
    assert len(set(keys))==len(keys)==80
    assert {k:original_flags(series[k]) for k in keys
            if bool(original_flags(series[k]))==k.endswith('_abs')}=={KEY:FLAG}


def run(mode):
    assert mode in ('source','navigation')
    before = files()
    population()
    old = support.labels
    seen = []

    def checked(s,k,bank,view,prefix,n,question):
        if s!='long' or k!=KEY:
            return old(s,k,bank,view,prefix,n,question)
        db,_ = support.connect(dict(bank=bank,view=view,prefix=prefix,n=n))
        groups = defaultdict(list)
        with closing(db):
            for row in support.table(db).values():
                groups[row['f'],row['t']].append(row)
        seen.append(k)
        return records(k,question,support.material(s)[k],n,groups)

    with patch.object(support,'labels',checked):
        if mode=='source':
            import source2
            source2.audit('Y528')
            row = read(V/'proof/source-Y528.json')['rows']['long__'+KEY]
            assert row==dict(status='unannotated',refs=[],missing=0,by={})
        else:
            import navigation
            navigation.run('Y528')
            assert read(navigation.ROOT/'Y528/diagnosis.json')['missing']['long__'+KEY]=='unannotated'
    assert support.labels is old and seen==[KEY] and before==files()
    record = V/'proof/partial-y.json'
    certified = dict(key=KEY,details=before,digest=digest(before))
    if record.exists():
        assert read(record)==readable(certified)
    else:
        save(record,certified)
    print('partial abstention source only',mode,KEY,certified['digest'])


def readable(obj):
    import json
    return json.loads(json.dumps(obj))


if __name__=='__main__':
    assert __debug__
    run(sys.argv[1])
