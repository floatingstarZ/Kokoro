"""One retrospective development-only diagnostic. Keeps shortlist size fixed. No model or model outputs scored."""
from collections import Counter
from pathlib import Path
from fsdata import D, W, cases, digest, filehash, ident, read, save
from source_routes import ranks
from source_audit import snapshot


AREA_CODE=Path(__file__).resolve()
AREA=W/'review'
PLAN=AREA_CODE.with_name('SOURCE_DEV.md')
LOCK=AREA/'source-dev-choices.json'
REPORT=AREA/'source-dev-report.json'


def choose(ordered,semantic):
    """Only ranks and candidate IDs are available. No suite or outcome."""
    assert len(set(ordered))==len(ordered)
    base=ordered[:16]
    change=semantic is not None and semantic not in base
    if change:
        assert len(ordered)>16 and semantic in ordered
    result=dict(base=base,guard=base[:-1]+[semantic] if change else base,
                border=base[:-1]+[ordered[16]] if change else base)
    assert all(len(x)==len(set(x))==len(base) for x in result.values())
    return result


def raw(row):
    assert row['split']=='dev'
    folder=D/'banks'/row['bank']/f"view-{row['view']:03d}"
    path=folder/'recall'/(row['q']['id']+'.json')
    rec=read(path)
    assert rec['request']['prefix']==row['prefix']
    assert rec['request']['query']==row['q']['retrieval']
    return rec['data']['trace'],filehash(path)


def freeze():
    rows={}
    for row in cases('dev','locomo,long'):
        trace,receipt=raw(row)
        first,merged=ranks(trace)
        baseline=sorted(merged,key=lambda k:merged[k]['final_rrf_rank'])
        arms=choose(baseline,first.get('semantic'))
        assert set(arms['base'])=={n['node_id'] for n in trace['reranked']}
        rows[ident(row)]=dict(arms=arms,receipt=receipt)
    assert len(rows)==58
    obj=dict(code=filehash(AREA_CODE),plan=filehash(PLAN),rows=rows,digest=digest(rows))
    save(LOCK,obj)
    print('58 dev choices',filehash(LOCK))


def evaluate():
    from error_views import marked
    frozen=read(LOCK)
    assert frozen['code']==filehash(AREA_CODE) and frozen['plan']==filehash(PLAN)
    assert digest(frozen['rows'])==frozen['digest']
    samples=cases('dev','locomo,long')
    labels=marked('F8','dev')
    assert set(frozen['rows'])==labels.keys()=={ident(r) for r in samples}
    records={}
    summary={s:Counter() for s in ('long','locomo')}
    for r in samples:
        key=ident(r)
        by=summary[r['suite']]
        by['n']+=1
        pick=frozen['rows'][key]
        assert raw(r)[1]==pick['receipt']
        label=labels[key]
        if label['kind']!='mapped':
            continue
        _,docs,lines,_=snapshot(r['bank'],r['view'],r['prefix'],r['n'])
        targets={lines[n] for group in label['refs'] for n in group}
        assert targets
        arms=pick['arms']
        presented={name:{docs[j] for j in a} for name,a in arms.items()}
        hits={n:v&targets for n,v in presented.items()}
        changed=arms['base']!=arms['guard']
        assert changed==(arms['base']!=arms['border'])
        by['mapped']+=1
        by['triggered']+=changed
        by['same_insert']+=changed and arms['guard']==arms['border']
        base=hits['base']
        by['base_all']+=base==targets
        for n in ('guard','border'):
            by[n+'_all']+=hits[n]==targets
            by[n+'_win']+=hits[n]==targets and base!=targets
            by[n+'_loss']+=hits[n]!=targets and base==targets
            by[n+'_recover']+=bool(hits[n]-base)
            by[n+'_drop']+=bool(base-hits[n])
        records[key]=dict(targets=sorted(targets),changed=changed,
                          last={name:docs[ids[-1]] if ids else None for name,ids in arms.items()},
                          hits={n:sorted(v) for n,v in hits.items()})
    for s,a in summary.items():
        for n in ('guard','border'):
            assert a['base_all']+a[n+'_win']-a[n+'_loss']==a[n+'_all']
        print(s,dict(a))
    out=dict(inputs=filehash(LOCK),labels=digest(labels),rows=records,digest=digest(records),stats=summary)
    save(REPORT,out)
    print('Report',filehash(REPORT))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=('freeze','evaluate'))
    a=parser.parse_args()
    (freeze if a.stage=='freeze' else evaluate)()
