"""Use the exact upstream MAB dependencies in a fresh, offline interpreter."""
from fsdata import *
from benchmarks.expansion.mab import replay as mab
from benchmarks.expansion.mab.__main__ import offline
from benchmarks.expansion.mab.data import PAPER,read as mabread
from benchmarks.expansion.mab.selection import stem,LME
sys.addaudithook(offline)
def prepare():
    base=OUT/'confirmation'
    old=mabread(mab.panel_path('mini900-v1')/'private/selection.json')
    def positions(p):return set(map(tuple,p['locations']))
    excluded=positions(old)|positions(mab.select('qa-only',1))|positions(mab.select('mab-wiring-v1',2))
    for i in range(1000):
        p=mab.select('fs-confirm-v1/mab/'+str(i),2)
        if not positions(p)&excluded:break
    else:raise AssertionError('no disjoint seed')
    data=list(mab.build_events(p['locations'],'asof'));keys=mab.build_keys(p['locations'])
    assert len(keys)==28 and Counter(x['source'] for x in keys.values())==dict.fromkeys(PAPER,2)
    assert {x['id'] for x in data if x['op']=='query'}==set(keys)
    assert not set(keys)&{r['q']['id'] for r in cases('all','mab')}
    save(base/'mab/plan.json',p)
    save(base/'mab/blind.json',data)
    save(base/'mab/driver.json',dict(tasks=len(keys),events=digest(data),long_stems=[stem(v['question_id']) for v in keys.values() if v['source']==LME]))
    save(base/'private/mab.json',keys)
    print(stamp(),p['seed'],len(keys),len(data),digest(data),flush=True)
if __name__=='__main__':prepare()
