"""Read only raw text, question text, public item keys and previous inclusion lists. No answer columns."""
from collections import Counter
import sys
from fsdata import OUT,W,SRC,digest,filehash,read,save,stamp
from benchmarks.expansion.mab.__main__ import offline
from benchmarks.expansion.mab import data as mab, selection
sys.addaudithook(offline)
GROUP='Conflict_Resolution'
HOME=W/'bridge'
PLAN='35db7e62a79bc5ccf1fd796779063b58771ccfb64cca6da52c3616a6d67a10a2'
SEED='fs900/bridge/v1'
SRCNAME='data/Conflict_Resolution-00000-of-00001.parquet'


def make():
    import pyarrow.parquet as pq
    if filehash(SRC/'BRIDGE.md')!=PLAN:raise ValueError('Design mismatch')
    source=mab.verified('dataset',SRCNAME)
    paths=sorted((mab.HOME/'pilots').glob('*/private/selection.json'))+[OUT/'confirmation/mab/plan.json']
    places={tuple(v) for p in paths for v in read(p)['locations'] if v[0]==GROUP}
    for name,quota in [('qa-only',1),('mab-wiring-v1',2)]:
        places.update(tuple(v) for v in selection.select(name,quota)['locations'] if v[0]==GROUP)
    with pq.ParquetFile(source) as t:
        records=t.read(columns=['context','questions','metadata.source','metadata.qa_pair_ids'],use_threads=False).to_pylist()
    assert len(records)==8 and all(len(d['questions'])==100 for d in records)
    reserved=selection.old_questions([(GROUP,i,r) for i,r in enumerate(records)])
    for group,i,j in places:reserved.add(selection.question_key(records[i]['questions'][j]))
    groups={'dev':{},'check':{}}
    all_question_keys=set(reserved)
    docs={}
    counts=Counter()
    for size,dest,n in [(262,'check',32),(6,'dev',6),(32,'dev',6)]:
        for typ in ('sh','mh'):
            source_id=f'factconsolidation_{typ}_{size}k'
            (pair,)=[(i,r) for i,r in enumerate(records) if r['metadata']['source']==source_id]
            i,row=pair;body=row['context']
            head,*lines=body.splitlines()
            assert lines and all(x.partition('. ')[0].isdigit() and x.partition('. ')[2] for x in lines)
            codes=[int(x.partition('. ')[0]) for x in lines]
            assert codes==list(range(len(codes)))
            doc=digest(body)
            if doc not in docs:
                docs[doc]=len(lines)
                save(HOME/'files'/(doc+'.json'),dict(body=body,hash=doc))
            eligible=[]
            for j,text in enumerate(row['questions']):
                key=selection.question_key(text)
                if key in all_question_keys:continue
                rid=digest([SEED,mab.REVISION,GROUP,i,j])
                eligible.append((rid,j,key,text))
            for rid,j,key,text in sorted(eligible):
                if key in all_question_keys:continue
                all_question_keys.add(key)
                assert (GROUP,i,j) not in places
                groups[dest][rid]=dict(text=text,document=doc,source=source_id,index=[i,j],
                                        official=row['metadata']['qa_pair_ids'][j],hops=typ)
                counts[source_id]+=1
                if counts[source_id]==n:break
            assert counts[source_id]==n
    assert len(groups['dev'])==24 and len(groups['check'])==64 and len(docs)==3
    assert len(all_question_keys)==len(reserved)+88
    for k,v in groups.items():
        save(HOME/(k+'.json'),dict(rows=v,digest=digest(v)))
    details=dict(source=filehash(source),revision=mab.REVISION,plan=PLAN,code=filehash(SRC/'bridge_panel.py'),
                 prior={p.parent.parent.name+'/'+p.name:filehash(p) for p in paths},counts=counts,seed=SEED,
                 excluded=len(reserved),doc_sizes=docs,parts={k:digest(v) for k,v in groups.items()})
    if not (HOME/'panel.json').exists():
        save(HOME/'panel.json',dict(at=stamp(),details=details,digest=digest(details)))
    assert read(HOME/'panel.json')['details']==details
    print('Disjoint normalized questions. Earlier blocked',len(reserved),'groups',dict(counts),
          'files',list(docs.values()),'manifest',digest(details))

if __name__=='__main__':make()
