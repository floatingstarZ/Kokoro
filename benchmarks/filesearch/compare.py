"""Paired analysis. Scores in 0–1 units. Private ledger: no prompts or answers."""
import csv,functools,sys,json,math
import numpy as np
from collections import Counter,defaultdict
from statistics import fmean
from fsdata import *
from grade import outputs,read_answers,summarize,keys_for
from benchmarks.expansion.mab.data import SOURCES,REC,PAPER
@functools.lru_cache(None)
def index(split):
    if split=='confirm':
        from confirm_panel import confirm
        return {ident(r):r for r in confirm()['items']}
    return {ident(r):r for r in cases(split)}
def from_csv(p):
    return list(csv.DictReader(p.open(newline='')))
def sealed(path):
    obj=read(path)
    assert obj['digest']==digest(obj['rows'])
    return obj['rows']
@functools.lru_cache(None)
def historic():
    base=ROOT/'research/memory/Notes/Mini700-five.csv'
    ds=B/'ablation700/qa/ledger.csv'
    sources=from_csv(base)+from_csv(ds)
    out=defaultdict(dict)
    ix=index('all')
    for r in sources:
        k=r['suite']+'__'+r['qid']
        expected=ix[k]
        assert r['user']==expected['q']['user'] and k not in out[r['method']]
        assert r['invalid']=='0'
        out[r['method']][k]=dict(suite=r['suite'],id=r['qid'],bank=expected['bank'],split=expected['split'],score=float(r['score']))
    assert len(out)==6 and all(len(v)==700 for v in out.values())
    return out
@functools.lru_cache(None)
def native(split):
    rows=index(split);out={}
    names=keys_for([r for r in rows.values() if r['suite'] in ('mab','meme')])
    for d in sealed(D/'qa'/'scores.json'):
        s=d['suite'];k=s+'__'+d['id']
        if k not in rows:continue
        assert k not in out and not d.get('invalid')
        more={}
        if s=='meme':more=dict(task=names[k]['task'],phase=names[k]['phase'])
        if s=='mab':more=dict(source=names[k]['source'])
        out[k]=dict(id=d['id'],suite=s,bank=rows[k]['bank'],split=rows[k]['split'],score=d['score'],**more)
    assert out.keys()==rows.keys()
    return out
@functools.lru_cache(None)
def ledger(name,split):
    if name in historic():
        return {k:v for k,v in historic()[name].items() if k in index(split)}
    if name=='native':
        return native(split)
    if split=='all':
        a=ledger(name,'dev');b=ledger(name,'test')
        assert not a.keys()&b.keys()
        dm,tm=[read(outputs(name,sp)/'manifest.json') for sp in ('dev','test')]
        assert dm['source']==tm['source']
        assert {**dm['trial'],'split':'test'}==tm['trial']
        return {**a,**b}
    folder=outputs(name,split)
    data=sealed(folder/'scores.json')
    assert read(folder/'scores.json')['answers']==digest(read_answers(folder)[0])
    wanted=index(split)
    if split=='confirm':assert data.keys()==wanted.keys()
    else:assert set(data)=={ident(r) for r in cases(split,read(folder/'manifest.json')['trial']['only'])}
    for k,v in data.items():
        assert (v['bank'],v['id'],v['suite'],v['split'])==(wanted[k]['bank'],wanted[k]['q']['id'],wanted[k]['suite'],split)
    return data
def boot(groups,rng,n):
    arr=np.array([[sum(x),len(x)] for _,x in sorted(groups.items())],dtype=float)
    ix=rng.integers(0,len(arr),size=(n,len(arr)))
    roll=arr[ix].sum(axis=1)
    return roll[:,0]/roll[:,1]
def ci(x):return [float(z) for z in np.quantile(x,[.025,.975])]
def paired(a,b,n=20000,seed=20261230):
    rng=np.random.default_rng(seed);groups=defaultdict(lambda:defaultdict(list));meme=defaultdict(dict);mab=defaultdict(list)
    data=defaultdict(list)
    for k in sorted(a.keys()&b.keys()):
        x=a[k];y=b[k]
        assert x['bank']==y['bank'] and x['suite']==y['suite'] and (x['score'] is None)==(y['score'] is None)
        if x['score'] is None:continue
        d=float(x['score'])-float(y['score']);s=x['suite']
        data[s].append(d)
        if s in CORE:groups[s][x['bank']].append(d)
        if s=='meme':
            assert x['task']==y['task']
            meme[x['bank']].setdefault(x['task'],[]).append(d)
        if s=='mab':
            assert x['source']==y['source']
            mab[x['source']].append(d)
    out={};samples=[]
    for s in (*CORE,'meme','mab'):
        if s not in data:continue
        dif=data[s]
        r=dict(n=len(dif),win=sum(v>1e-10 for v in dif),loss=sum(v< -1e-10 for v in dif))
        r['tie']=r['n']-r['win']-r['loss']
        if s in CORE:
            draw=boot(groups[s],rng,n);samples.append(draw)
            r.update(delta=fmean(dif),clusters=len(groups[s]),ci=ci(draw))
        if s=='meme':
            tasks=sorted(set(t for v in meme.values() for t in v))
            if len(tasks)==6:
                cell=np.array([[[sum(g.get(t,[])),len(g.get(t,[]))] for t in tasks] for _,g in sorted(meme.items())],dtype=float)
                ids=rng.integers(0,len(cell),size=(n,len(cell)))
                draw=cell[ids].sum(axis=1)
                draw=draw[(draw[:,:,1]>0).all(axis=1)]
                v=cell.sum(axis=0)
                r.update(delta=float((v[:,0]/v[:,1]).mean()),clusters=len(meme),valid=len(draw),ci=ci((draw[:,:,0]/draw[:,:,1]).mean(axis=1)) if len(draw) else None)
        if s=='mab' and set(mab)==set(PAPER):
            # Source-aware macro. Four questions from one history cannot identify a fresh-history interval.
            value=lambda z:fmean(x for t,x in z.items() if t.startswith('icl_'))
            rec=lambda z: .5*(value(z)+z[REC])
            z={t:fmean(x) for t,x in mab.items()}
            macro=fmean([rec(z),*[fmean(x for t,x in z.items() if SOURCES[t][0]==g) for g in sorted({SOURCES[t][0] for t in z}-{'Test_Time_Learning'})]])
            r.update(delta=macro,sources=len(z),ci=None)
        out[s]=r
    if len(samples)==5:
        out['core']=dict(n=sum(len(data[s]) for s in CORE),delta=fmean(out[s]['delta'] for s in CORE),ci=ci(np.mean(samples,axis=0)))
    return out
def table(split,names):
    ledgers={name:ledger(name,split) for name in names}
    results={name:summarize(rows)['scores'] for name,rows in ledgers.items()}
    cols=(*CORE,'core','meme','mab')
    print('method',*cols)
    for name,v in results.items():print(name,*[f'{v[k]*100:.2f}' if k in v else '-' for k in cols])
    if len(names)>=2:
        for i in names[1:]:
            values=paired(ledgers[names[0]],ledgers[i])
            for s,d in values.items():
                if s in ('core','meme','mab') and s in results[names[0]] and s in results[i]:
                    assert math.isclose(d['delta'],results[names[0]][s]-results[i][s],abs_tol=1e-10)
            if 'core' in values:
                r=values['core'];print(names[0],'-',i,'core Δ %.2f [%.2f,%.2f]'%(r['delta']*100,r['ci'][0]*100,r['ci'][1]*100))
if __name__=='__main__':table(sys.argv[1],sys.argv[2:])
