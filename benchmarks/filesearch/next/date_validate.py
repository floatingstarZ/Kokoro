"""Check every intermediate ranking, even the ones omitted from the final Reader material."""
from contextlib import nullcontext
from pathlib import Path
import sys

import day_reuse
from latency import validate
from ledger2 import OUT, V, read, digest, ident, entry, save, filehash
from protocol import bindings, control, rows_for
import neighborhoods as nh


def replay(panel):
    if panel=='dev':
        folder = OUT/'experiments/Flex/dev'
        origin = read(folder/'answers.json')
        source = origin['rows']
        assert origin['digest']==digest(source)
        rows = rows_for('dev')
        scope = nullcontext()
    else:
        assert panel=='Y528'
        closed = entry(panel,'Flex')
        folder,source = closed['folder'],closed['answers']
        rows = rows_for('y')
        scope = bindings('y',rows)
    assert {ident(r) for r in rows}==set(source)
    proofs = {}
    different = 0
    with control('check-ranks',False),scope:
        for row in rows:
            k = ident(row)
            if not source[k]['calls']:
                continue
            saved = read(folder/'evidence'/(k+'.json'))
            assert saved['trace']['gate']['path']=='Q8'
            # Run the independent legacy path at the same point in each actual lookup.
            sequence = []
            class CrossCheck(day_reuse.RequestDays):
                def combine(self, archive_key, records, ranking, routes, query):
                    assert query==row['q']['retrieval']
                    assert archive_key[:3]==(row['bank'],row['view'],row['prefix'])
                    raw = nh.rank_days(records,ranking,routes,query)
                    reuse = super().combine(archive_key,records,ranking,routes,query)
                    assert reuse==raw
                    sequence.append(dict(input=digest([ranking,routes]),order=digest(raw),n=len(raw[0])))
                    return reuse
            instrument = day_reuse.clone(day_reuse.candidate,RequestDays=CrossCheck)
            result = instrument()(row,'active',False)
            assert len(sequence)==3 and sequence[0]==sequence[2]
            different += int(sequence[0]['order']!=sequence[1]['order'])
            signature = validate(row,result,source[k],saved,True)
            proofs[k] = dict(steps=sequence,submitted=signature)
    assert proofs
    data = dict(questions=len(proofs),merges=3*len(proofs),different_middle=different,
                signatures=digest(proofs),rows=proofs,source=filehash(Path(__file__)))
    save(V/'proof'/('merges-'+panel+'.json'),data)
    print('rankings verified',panel,len(proofs),3*len(proofs),'different middle',different,digest(proofs))


if __name__=='__main__':
    assert __debug__
    replay(sys.argv[1])
