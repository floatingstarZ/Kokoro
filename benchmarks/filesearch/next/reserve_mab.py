"""Use upstream projections only. Block v1, historic pilots and repeated bridge questions."""
from fsdata import *
from benchmarks.expansion.mab import replay as mab, selection as sel
from benchmarks.expansion.mab.__main__ import offline
from benchmarks.expansion.mab.data import PAPER,LME,HOME,SUM
sys.addaudithook(offline)
SEED='kokoro/files/v2/y'
Y=OUT/'v2/panels/y'
def allocate():
    records=list(sel.rows(sel.PROJECTION))
    reserved=sel.old_questions(records)
    for n in ('dev','check'):
        reserved.update(sel.question_key(z['text']) for z in read(W/'bridge'/(n+'.json'))['rows'].values())
    plans=[read(x) for x in sorted((HOME/'pilots').glob('*/private/selection.json'))]
    plans.extend((read(OUT/'confirmation/mab/plan.json'),sel.select('qa-only',1),sel.select('mab-wiring-v1',2)))
    blocked={tuple(loc) for p in plans for loc in p['locations']}
    summary={ (split,i):digest(r['context']) for split,i,r in sel.rows(['context','metadata.source']) if r['metadata']['source']==SUM }
    def key(s,i,j,row):
        return ('document',summary[s,i]) if (s,i) in summary else sel.question_key(row['questions'][j])
    previous=set(sel.stem(x) for a in sel.project_ids().values() for x in a)
    qa_only=set(sel.stem(x) for k,a in sel.project_ids().items() if k!='calibration' for x in a)
    previous.update(sel.stem(x) for x in read(B/'alignment/manifest.json')['panels']['long']['ids'])
    previous.update(sel.stem(x) for x in read(OUT/'confirmation/selection/long.json')['ids'])
    previous.update(read(OUT/'confirmation/mab/driver.json')['long_stems'])
    for split,i,row in records:
        for j,text in enumerate(row['questions']):
            if (split,i,j) in blocked:
                reserved.add(key(split,i,j,row))
                if row['metadata']['source']==LME:
                    qa_only.add(sel.stem(row['metadata']['question_ids'][j]))
                    previous.add(sel.stem(row['metadata']['question_ids'][j]))
    eligible=defaultdict(list)
    for split,i,row in records:
        s=row['metadata']['source']
        if s not in PAPER:continue
        for j,text in enumerate(row['questions']):
            k=key(split,i,j,row)
            if k in reserved or (split,i,j) in blocked:continue
            if s==LME and sel.stem(row['metadata']['question_ids'][j]) in previous:continue
            loc=(split,i,j)
            eligible[s].append((digest([SEED,'mab',s,loc]),loc,k))
    remaining={s:len(eligible[s]) for s in PAPER}
    print('pool',remaining,flush=True)
    for n in range(4,0,-1):
        seen=set();chosen=[]
        for s in sorted(PAPER,key=lambda s:(remaining[s],s)):
            count=0
            for _,loc,k in sorted(eligible[s]):
                if k in seen:continue
                chosen.append(loc);seen.add(k);count+=1
                if count==n:break
        if len(chosen)==len(PAPER)*n:break
    else:raise RuntimeError('insufficient MAB reserve')
    save(Y/'mab/qa_only.json',sorted(qa_only))
    return dict(seed=SEED,per_source=n,eligible=remaining,locations=[list(x) for x in sorted(chosen)],past=sorted(previous),prior=digest(plans))
def make():
    p=allocate()
    data=list(mab.build_events(p['locations'],'asof'));keys=mab.build_keys(p['locations'])
    assert Counter(x['source'] for x in keys.values())==dict.fromkeys(PAPER,p['per_source'])
    assert {x['id'] for x in data if x['op']=='query'}==set(keys)
    assert set(keys).isdisjoint(r['q']['id'] for r in cases('all','mab')+read(OUT/'confirmation/panel.json')['items'])
    save(Y/'mab/plan.json',p);save(Y/'mab/blind.json',data)
    save(Y/'mab/driver.json',dict(tasks=len(keys),events=digest(data),long_stems=[sel.stem(v['question_id']) for v in keys.values() if v['source']==LME]))
    save(Y/'private/mab.json',keys)
    print(stamp(),'reserved',len(keys),digest(data),flush=True)
if __name__=='__main__':make()
