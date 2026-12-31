"""Explain the fixed local Hindsight retrieval path from sealed records without changing any ranks."""
from collections import Counter
from math import isclose
from source_audit import snapshot, REPORT, STAGES, summarize
from fsdata import OUT, D, filehash, digest, read, save, ident, cases
from mirror_native import rowmap, QA
from case_cli import describe


FILE=OUT/'analysis/native-first-lanes.json'
LANES=('semantic','bm25','graph','temporal')


def ranks(trace):
    merged={r['node_id']:r for r in trace['rrf_merged']}
    assert len(merged)==len(trace['rrf_merged'])
    first={}
    for key,r in merged.items():
        src={name.removesuffix('_rank'):rank for name,rank in r['source_ranks'].items()}
        assert src.keys()<=set(LANES)
        assert isclose(r['rrf_score'],sum(1/(60+k) for k in src.values()),abs_tol=1e-9,rel_tol=0)
        for label,rank in src.items():
            if rank==1:
                assert label not in first
                first[label]=key
    return first,merged


def inspection():
    obj=read(REPORT)
    rows=obj['rows']
    assert digest(rows)==obj['digest'] and len(rows)==280
    p=D/'ops/protocol.json'
    protocol=read(p);c=protocol['config']
    assert filehash(p)==read(D/'audit/native/native.json')['protocol']
    assert c['RERANKER_MAX_CANDIDATES']==16 and protocol['recall']['max_tokens']==4096
    assert protocol['hindsight']=='1.4.1' and c['RETAIN_EXTRACTION_MODE']=='concise'
    assert c['EMBEDDINGS_ONNX_MODEL_ID']=='BAAI/bge-m3' and c['RERANKER_PROVIDER']=='onnx'
    assert c['LLM_MODEL']=='gpt-6-luna' and c['LLM_REASONING_EFFORT']=='low'
    samples={ident(r):r for r in cases('all','locomo,long')}
    assert samples.keys()==rows.keys()
    example=min(k for k,r in rows.items() if r['suite']=='locomo' and r.get('first_gap')=='shortlist'
                and r['file'] and not r['native'] and r['file_lines']=='all')
    assert example=='locomo__conv-26_q17'
    answer=rowmap(QA/'answers.json')[example]
    summary={}
    proof={}
    for k in sorted(rows,key=lambda uid:samples[uid]['bank']):
        r=rows[k]
        if r['source']!='mapped':
            continue
        sample=samples[k]
        home,docs,_,state=snapshot(sample['bank'],sample['view'],sample['prefix'],sample['n'])
        path=home/'recall'/(sample['q']['id']+'.json')
        assert filehash(path)==r['recall'] and state==r['db']
        tr=read(path)['data']['trace']
        first,order=ranks(tr)
        top={x['node_id'] for x in tr['reranked']}
        targets=set(r['documents'])
        cutdocs={docs[i] for i in top}
        lane={}
        for label,id_ in first.items():
            lost=id_ not in top
            origin=docs[id_] in targets
            missing=docs[id_] not in cutdocs
            assert (order[id_]['final_rrf_rank']>16)==lost
            if origin and missing:
                assert lost and r['depth']['shortlist']!='all'
            lane[label]=dict(seen=1,lost=int(lost),target=int(origin),lost_source=int(origin and missing),
                             source_miss=int(origin and missing and not r['native']))
        proof[k]=lane
        if k==example:
            assert answer['recall']==r['recall'] and r['lines']==[89]
            x=describe('test',k,['F8'],[89],True)
            assert x['arms']['F8']['context_hash']==r['file_memory']
            assert 'this month' in x['source']['89']['text'] and x['source']['89']['date']=='2023-07-03'
            assert 'July' in x['arms']['F8']['answer'] and 'don’t say' in answer['answer']
            hit=order[first['semantic']]
            cutoff=next(t for t in order.values() if t['final_rrf_rank']==16)
            assert 'conferencia transgénero' in hit['text'] and 'julio de 2023' in hit['text']
            assert 'art show' in cutoff['text'] and 'painting' not in hit['text']
            assert hit['source_ranks']==dict(semantic_rank=1,bm25_rank=28) and hit['final_rrf_rank']==51
            assert docs[first['semantic']]=='S00005' and 'S00005' not in cutdocs
            def slim(item):
                return {key:item[key] for key in ('rrf_score','final_rrf_rank','source_ranks')}
            example_summary=dict(target=slim(hit),cut=slim(cutoff),key=k,query=r['recall'],native=answer['keys'][0],
                                 reader=next(z['key'] for z in x['arms']['F8']['requests'] if z['stage']=='reader'))
    for part in ('dev','test','all'):
        summary[part]={}
        for s in ('long','locomo'):
            subset={k:r for k,r in rows.items() if r['suite']==s and (part=='all' or r['split']==part)}
            assert summarize(subset.values())==obj['stats'][part][s]
            summary[part][s]={}
            for label in LANES:
                a=Counter()
                for k in subset:
                    a.update(proof.get(k,{}).get(label,{}))
                if a:
                    summary[part][s][label]=dict(a)
    result=dict(source=filehash(REPORT),protocol=filehash(p),summary=summary,case=example_summary,
                rows=proof,digest=digest(proof))
    save(FILE,result)
    return result


def source_data():
    r=read(REPORT);t=read(FILE)
    assert t['source']==filehash(REPORT) and r['digest']==digest(r['rows']) and t['digest']==digest(t['rows'])
    assert filehash(D/'ops/protocol.json')==t['protocol']
    return dict(files=[t['source'],filehash(FILE)],protocol=t['protocol'],ledgers=r['ledgers'],
                stages=r['stats'],lanes=t['summary'],case=t['case'])


if __name__=='__main__':
    inspection()
    z=source_data()
    print('Receipts',z['files'])
    for name,item in z['lanes']['all'].items():
        print(name,item)
