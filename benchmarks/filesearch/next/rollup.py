"""A portable, aggregate-only ledger. All units in score columns are percentage points."""
from ledger2 import *
from grade import summarize
from differences import delta_stats
from verify2 import DEV,PANEL
from choose import dev as checkdev,select

ORDER=('W2','FlexF','Flex','Index','Ask','Auto','AutoF')
SUITES=(*CORE,'meme','mab')
TAG='fs2-y528'
DESCRIPTION={'W2':'程序宽读','FlexF':'按档案调窗口','Flex':'按档案主动改写','Index':'日期与作者目录',
             'Ask':'目录与主动补查','Auto':'开发账本选规则','AutoF':'相同规则关闭改写'}
LABEL=dict(long='LongMemEval-S',locomo='LoCoMo',replay='PersonaMem',beam='BEAM',life='LifeBench',
           meme='MEME',mab='MemoryAgentBench',core='核心均分')
def devset():
    from routekit import decide
    def old(a):
        root=OUT/'experiments'/a/'dev'
        x=read(root/'scores.json');y=read(root/'costs.json')
        assert x['digest']==digest(x['rows']) and y['digest']==digest(y['rows'])
        assert set(x['rows'])==set(y['rows'])
        return dict(rows=x['rows'],costs=y['rows'])
    arms={k:old(k) for k in ('W2','FlexF','Flex')}
    assert arms['W2']['rows']==entry('VerifyW','W2')['rows']
    for a in ('Index','Ask'):arms[a]=entry('Days189',a)
    p=read(V/'proof/evolution.json');sig=read(V/'proof/signals.json')['rows']
    pol=read(V/'proof/compiled.json')['rows']
    replay={'W2':arms['W2'],'Q8':old('Q8')}
    auto={k:decide(b,p['main']['program']) for k,b in sig.items()}
    arms['Auto']={col:{k:replay[a][col][k] for k,a in auto.items()} for col in ('rows','costs')}
    assert all(z['reader']==pol[k]['key'] for k,z in arms['Auto']['rows'].items())
    exp=p['results']['Selected']
    assert summarize(arms['Auto']['rows'])['scores']==exp['scores']
    assert sum(r['search'].get('calls',0) for r in arms['Auto']['costs'].values())==exp['counts']['calls']
    return arms
def points(a):
    r=a['rows'];c=a['costs'];rows=summarize(r)
    if 'report' in a:assert rows==a['report']
    scores={s:100*v for s,v in rows['scores'].items()}
    literal=100*fmean(z['literal'] for z in r.values() if z['suite']=='replay')
    breakdown={s:agg({k:z for k,z in c.items() if z['suite']==s or (s=='core' and z['suite'] in CORE)}) for s in scores}
    return dict(n=len(r),graded=rows['denominators'],scores=scores,literal=literal,details=breakdown,
        costs=agg(c),meme=rows['meme'],mab=rows['mab'],marks=digest(r),ledger=digest(c))
def pairs(a,b):
    result={s:delta_stats(a['rows'],b['rows'],s) for s in ('core',*CORE)}
    assert result['core']['win']+result['core']['tie']+result['core']['loss']==sum(x['suite'] in CORE for x in a['rows'].values())
    return result
def stage(name):
    if name=='D189':
        arms=devset();source=digest(read(V/'proof/choice.json'))
    else:
        assert name in PANEL
        d=read(V/'studies'/name/'done.json')
        assert set(read(V/'proof/independent'/name/'checked.json'))==set(d['receipts'])
        arms={k:entry(name,k) for k in d['receipts']}; source=digest(d)
    data={k:points(v) for k,v in arms.items()}
    if name!='Y528':
        desc=read(V/'proof/choice.json')['dev'] if name=='D189' else read(V/'proof/promotion.json')['validation']
        assert set(arms)==set(desc)
        for k,t in desc.items():
            assert data[k]['details']['core']['n']==t['n']
            assert abs(data[k]['scores']['core']-t['score'])<1e-7
            assert abs(data[k]['details']['core']['online']-t['cost'])<1e-6
    else:
        promo=read(V/'proof/promotion.json')
        assert promo['primary'] in data
    matrix={}
    for left,right in [(a,'W2') for a in arms if a!='W2']+[('Flex','FlexF'),('Ask','Index'),('Auto','AutoF')]:
        if left not in arms or right not in arms:continue
        key=left+'-'+right
        rec=pairs(arms[left],arms[right])
        for s,f in rec.items():assert abs(f['pp']-(data[left]['scores'][s]-data[right]['scores'][s]))<1e-6
        matrix[key]=rec
    result=dict(source=source,methods=data,effects=matrix)
    save(V/'proof/rollup'/(name+'.json'),result)
    print(name,{a:round(item['scores']['core'],2) for a,item in data.items()},digest(result)[:12])
    return result
def compact(studies):
    rec={}
    for s in studies:
        path=V/'proof/attribution'/s
        if not path.exists():continue
        for p in sorted(path.glob('*.json')):
            o=read(p);assert digest(o['rows'])==o['summary']['trace']
            rec.setdefault(s,{})[p.stem]=o['summary']
    return rec
def one_study(n):
    x=read(V/'studies'/n/'done.json')
    return {a:points(entry(n,a)) for a in x['receipts']}
def collect():
    data={k:stage(k) for k in ('D189','K100','Y528')}
    champion=read(V/'proof/promotion.json')
    assert champion['k']==data['K100']['source'] and champion['plan']==data['D189']['source']
    recompute=select(checkdev(),champion['validation'])
    assert all(v==champion[k] for k,v in recompute.items())
    public=read(V/'proof/upstream.json')
    assert public['lock']==data['Y528']['source'] and public['digest']==digest(public['rows'])
    public.pop('rows')
    timing={}
    for batch in ['Unread45','Y528']:
        it=read(V/'proof'/('timing-'+batch+'.json'))
        assert it['verified']['study']==digest(read(V/'studies'/batch/'done.json'))
        it.pop('milliseconds')
        timing[batch]=it
    overlap={k:read(V/'panels'/k/'checked.json')['overlap'] for k in ('k','y')}
    context=read(V/'proof/evolution.json')
    trials={k:one_study(k) for k in DEV}
    base=read(V/'proof/usage.json')
    references={n:read(V/'proof'/(n+'-rpc.json')) for n in PANEL}
    timeline={n:read(V/'proof'/(n+'-time.json')) for n in PANEL}
    witness={n:read(V/'proof/independent'/n/'checked.json') for n in (*DEV,*PANEL)}
    attribution=compact((*DEV,*PANEL))
    for n in PANEL:
        assert 'Flex-FlexF' in attribution[n]
        for a in data[n]['methods']:
            if a!='W2':assert a+'-W2' in attribution[n]
    p=dict(tag=TAG,primary=champion['primary'],promotion=champion,panels=data,screen=trials,boundaries=overlap,
           checks=witness,public=public,timing=timing,attribution=attribution,
           proposal=digest(context),usage=base,physical=references,timeline=timeline,
           method=DESCRIPTION,labels=LABEL,notes={'scores':'percent','effects':'percentage points',
               'costs':'logical per method, search+reader for online, judge included for tokens',
               'p95':'nearest rank, serial service seconds, not product latency',
               'timing':'single-process offline prepare, requests replayed locally, milliseconds',
               'cluster':'root-history stratified by suite, 10000 draws, seed 20261231',
               'public':'different models, prompt, grader and full population. No controlled SOTA inference.'})
    save(V/'proof/rollup/report.json',p)
    print('report',digest(p))
    return p
if __name__=='__main__':
    for s in sys.argv[1:]:
        if s=='all':collect()
        elif s in ('D189',*PANEL):stage(s)
        else:raise ValueError(s)
