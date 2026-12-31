"""Post-score diagnostic for session reach. Does not infer that a returned fact supports an answer."""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
import json
from fsdata import D, OUT, digest, filehash, cases, ident, read, save
from grade import outputs, read_answers
from error_views import marked
from results import detail, profile
from native_cost import intake, ledger
from retrieve import connect, table


STAGES=('retained','retrieved','shortlist','delivered')
REPORT=OUT/'analysis/native-source-stages.json'


@lru_cache(maxsize=12)
def snapshot(bank,view,prefix,n):
    folder=D/'banks'/bank/f'view-{view:03d}'
    state=read(folder/'state.json')
    docs=read(D/'inputs'/(bank+'.json'))['docs'][:n]
    assert len(docs)==state['documents']==n and digest(docs)==prefix
    assert digest({d['document_id']:d['content'] for d in docs})==state['doc_hash']
    assert all(d['document_id']==f'S{i:05d}' for i,d in enumerate(docs,1))
    path=folder/'tables.json.gz'
    assert filehash(path)==state['file']
    saved=json.loads(gzip.decompress(path.read_bytes()))
    assert digest(saved)==state['state']
    units={x[0]:x[1] for x in saved['units']}
    assert len(units)==len(saved['units']) and set(units.values())<={d['document_id'] for d in docs}
    db,_=connect(dict(bank=bank,view=view,prefix=prefix,n=n))
    try:
        mapping={k:f"S{v['f']:05d}" for k,v in table(db).items()}
    finally:
        db.close()
    return folder,units,mapping,state['state']


def reach(ids,targets):
    found=set(ids)&set(targets)
    return 'all' if found==set(targets) else 'some' if found else 'none'


def flow(row,q,k,selected,ref,answer):
    folder,docs,lines,root=snapshot(row['bank'],row['view'],row['prefix'],row['n'])
    path=folder/'recall'/(row['q']['id']+'.json')
    assert filehash(path)==q['recall_sha']
    raw=read(path)
    assert row['prefix']==raw['request']['prefix'] and row['q']['retrieval']==raw['request']['query']
    obj=raw['data'];trace=obj['trace']
    union={j['node_id'] for lane in trace['retrieval_results'] for j in lane['results']}
    ranked={x['node_id']:x['final_rrf_rank'] for x in trace['rrf_merged']}
    cut={x['node_id'] for x in trace['reranked']}
    final=[x['id'] for x in obj['results']]
    assert set(ranked)==union and len(ranked)==int(q['fused'])
    assert len(cut)==int(q['reranked']) and len(final)==int(q['final'])
    assert set(final)<=cut<=union<=set(docs)
    assert cut=={k for k,v in ranked.items() if v<=16}
    assert final==[r['fact_id'] for r in selected]
    assert all(r['document_id']==docs[r['fact_id']] for r in selected)
    by_stage={stage:set(docs[j] for j in ids) for stage,ids in zip(STAGES,(docs,union,cut,final),strict=True)}
    targets={i for group in ref['refs'] for i in group}
    target_docs={lines[i] for i in targets}
    assert targets and target_docs
    statuses={s:reach(group,target_docs) for s,group in by_stage.items()}
    misses=next((s for s in STAGES if statuses[s]!='all'),'none')
    frame=read(outputs('F8',row['split'])/'evidence'/(k+'.json'))
    assert digest(frame)==answer['context'] and answer['prefix']==row['prefix']
    visible=frame['trace']['ids']
    shown=reach(visible,targets)
    assert shown==ref['visible']['kind']
    file_sessions=reach([lines[i] for i in visible],target_docs)
    assert file_sessions=='all' or shown!='all'
    ranks={d:min((rank for i,rank in ranked.items() if docs[i]==d),default=None) for d in sorted(target_docs)}
    return dict(documents=sorted(target_docs),lines=sorted(targets),depth=statuses,
                rrf_first=ranks,first_gap=misses,native_facts=len(final),native_docs=len(by_stage['delivered']),
                file_sessions=file_sessions,file_lines=shown,db=root,recall=q['recall_sha'],
                file_memory=answer['context'])


def summarize(records):
    result=Counter()
    for v in records:
        result['inputs']+=1
        result[v['source']]+=1
        if v['source']!='mapped':
            continue
        result['native_pass']+=v['native']
        result['file_pass']+=v['file']
        for stage in STAGES:
            result[stage]+=v['depth'][stage]=='all'
        for name in ('file_sessions','file_lines'):
            result[name]+=v[name]=='all'
        miss=v['first_gap']
        result['gap_'+miss]+=1
        result['missed_'+miss]+=1-v['native']
    assert sum(result['gap_'+s] for s in (*STAGES,'none'))==result['mapped']
    assert result['gap_none']==result['delivered']
    assert sum(result['missed_'+s] for s in (*STAGES,'none'))==result['mapped']-result['native_pass']
    assert result['file_sessions']>=result['file_lines']
    return dict(result)


def audit():
    suites=('long','locomo')
    sample=cases('all',','.join(suites))
    src=marked('F8','all')
    assert len(src)==len(sample)==280
    summaries={tag:detail(tag,'all') for tag in ('F8','native')}
    answer={k:v for split in ('dev','test') for k,v in read_answers(outputs('F8',split))[0].items()}
    _,queries=intake()
    area=D/'audit/native'
    track=read(area/'trace.json')
    assert filehash(area/'selected.csv')==track['selected_sha']
    selected=defaultdict(list)
    for r in ledger(area/'selected.csv'):
        selected[r['suite']+'__'+r['qid']].append(r)
    scores={k:profile(k,'all') for k in summaries}
    out={}
    for row in sorted(sample,key=lambda r:(r['bank'],ident(r))):
        k=ident(row)
        labels=src[k]
        rec=dict(split=row['split'],suite=row['suite'],source=labels['kind'],
                 native=int(scores['native'][k]['score']),file=int(scores['F8'][k]['score']))
        if rec['source']=='mapped':
            assert labels['score']==rec['file']
            rec.update(flow(row,queries[k],k,selected[k],labels,answer[k]))
        out[k]=rec
    stats={p:{s:summarize(v for v in out.values() if v['suite']==s and (p=='all' or v['split']==p))
              for s in suites} for p in ('all','test','dev')}
    report=dict(n=len(out),ledgers={n:x['ledger'] for n,x in summaries.items()},
                native_selected=track['selected_sha'],sources=digest(src),rows=out,
                digest=digest(out),stats=stats)
    save(REPORT,report)
    return report


if __name__=='__main__':
    obj=audit()
    print('Session reach',obj['digest'])
    for sp,v in obj['stats'].items():
        for name,b in v.items():
            print(sp,name,*(str(b.get(key,0)) for key in
                  ('inputs','mapped',*STAGES,'file_sessions','file_lines','native_pass','file_pass')))
