"""Independent, offline arithmetic audit of FileSearch-*.json and CSV. Only ledger files and NumPy."""
import argparse
from collections import Counter,defaultdict
from functools import lru_cache
from pathlib import Path
import csv
import hashlib
import json
import math
from statistics import fmean
import numpy as np


ROOT=Path(__file__).resolve().parents[2]
B=ROOT/'.kokoro/benchmarks'
HOME=B/'fs-search'
NATIVE=B/'hs-native900'
CORE=('long','locomo','replay','beam','life')
HIST={'workspace','rawrag','none','dense15','mem0','upstream'}
N=20_000
TASKS={'Del','Cas','Abs','ER','Agg','Tr'}
SOURCES=(
    ('ruler_qa1_197K','ruler_qa2_421K','longmemeval_s*','eventqa_full'),
    ('detective_qa','infbench_sum_eng_shots2'),
    ('factconsolidation_mh_262k','factconsolidation_sh_262k'),
    ('recsys_redial_full',),
    tuple('icl_'+v+'shot_balance' for v in
          ('banking77_5900','clinic150_7050','nlu_8296','trec_coarse_6600','trec_fine_6400')),
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_object(z):
    return hashlib.sha256(json.dumps(z,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()).hexdigest()


def get(p):
    return json.loads(p.read_bytes())


def read_csv(path):
    with path.open(newline='',encoding='utf-8') as f:
        return list(csv.DictReader(f))


def sealed(p):
    data=get(p)
    assert data['digest']==hash_object(data['rows']),p
    return data['rows']


def compare(x,y,tol=1e-10):
    if x is None or y is None or x=='' or y=='':
        assert x in (None,'') and y in (None,''),(x,y)
    else:
        assert math.isclose(float(x),float(y),rel_tol=1e-12,abs_tol=tol),(x,y)


def scaled(x,y):
    compare(x,None if y is None else 100*y,5.001e-7)


@lru_cache(None)
def sample(sp):
    src=HOME/'confirmation/panel.json' if sp=='confirm' else HOME/'panel.json'
    items=get(src)['items']
    z={x['suite']+'__'+x['q']['id']:x for x in items if sp=='all' or x['split']==sp}
    assert len(z)==dict(all=900,confirm=300,dev=189,test=711)[sp]
    return z


@lru_cache(None)
def prior():
    rows=read_csv(ROOT/'research/memory/Notes/Mini700-five.csv')+read_csv(B/'ablation700/qa/ledger.csv')
    native=read_csv(NATIVE/'result/ledger.csv')
    sources={r['qid']:r['source'] for r in read_csv(NATIVE/'result/mab-items.csv')}
    out=defaultdict(dict)
    for v in rows+native:
        n=v.get('method','native')
        k=v['suite']+'__'+v['qid']
        s=sample('all')[k]
        assert k not in out[n]
        if n=='native':
            assert v['prefix']==s['prefix'] and v['bank']==s['bank']
        else:
            assert v['user']==s['q']['user'] and v['invalid']=='0'
        raw=v['score']
        grade=(raw=='True') if raw in ('True','False') else (float(raw) if raw else None)
        z=dict(suite=v['suite'],id=v['qid'],bank=s['bank'],split=s['split'],score=grade)
        if v['suite']=='meme':
            z.update(task=v['task'],phase=v['phase'])
        if v['suite']=='mab':
            z.update(source=sources[v['qid']])
        out[n][k]=z
    assert set(out)==HIST|{'native'}
    return out


def load_one(n,sp,meta,proofs):
    keys=sample(sp)
    costs={}
    if n=='public':
        data=sealed(HOME/'public'/(sp+'.json'))
    elif n in HIST|{'native'}:
        data={k:v for k,v in prior()[n].items() if k in keys}
    else:
        data={}
        for part in (('dev','test') if sp=='all' else [sp]):
            d=HOME/'experiments'/n/part
            actual=proofs.pop((sp,n,part))
            inputs=meta['receipts'][part]
            receipts=inputs['hashes']
            for key,file,ref in [('manifest','manifest','manifest.json'),('scores','scores','scores.json'),
                                 ('answers','answers','answers.json'),('audit','audit','audit'),
                                 ('costs','costs','costs'),('boundary','boundary','blinding'),
                                 ('templates','official-templates','templates')]:
                if key in ('manifest','scores','answers','audit') or ref in receipts:
                    assert sha(d/(file+'.json'))==receipts[ref]==actual[key],(sp,n,part,key)
                else:
                    assert not actual[key]
            for label in ('start','end'):
                assert get(d/(label+'.json'))['at']==actual[label]==inputs[label]
            method=get(d/'manifest.json')['trial']
            assert method==inputs['method']
            assert actual['config']==method['style']+' / '+method.get('mode',method.get('reader',''))
            s=sealed(d/'scores.json')
            assert len(s)==int(actual['questions'])
            assert sum(bool(z.get('invalid')) for z in s.values())==int(actual['invalid'])
            assert not (s.keys()&data.keys())
            data.update(s)
            if 'costs' in meta:
                cost=sealed(d/'costs.json')
                assert cost.keys()==s.keys()
                costs.update(cost)
    assert len(data)==meta['rows'] and data.keys()<=keys.keys(),(sp,n,len(data))
    for k,v in data.items():
        assert (v['suite'],v['id'],v['bank'])==(keys[k]['suite'],keys[k]['q']['id'],keys[k]['bank'])
        if v['suite']=='meme':
            assert v['task'] in TASKS
            assert (v['score'] is None)==(v['phase']=='before')
        if v['score'] is not None:
            assert 0<=v['score']<=1
    if n!='native':
        assert hash_object(data)==meta['ledger'],(sp,n)
    else:
        raw={r['suite']+'__'+r['id']:r['score'] for r in sealed(NATIVE/'qa/scores.json')}
        for k,v in data.items():
            compare(v['score'],raw[k])
            v['score']=raw[k]
        assert hash_object(data)==meta['ledger']
    return data,costs


def calculate(rows):
    cells=defaultdict(list)
    meme=defaultdict(list)
    mab=defaultdict(list)
    for v in rows.values():
        if v['score'] is None:
            continue
        s=v['suite']
        cells[s].append(v['score'])
        if s=='meme':
            meme[v['task']].append(v['score'])
        if s=='mab':
            mab[v['source']].append(v['score'])
    scores={s:fmean(cells[s]) for s in CORE if s in cells}
    if len(scores)==5:
        scores['core']=fmean(scores.values())
    if meme:
        assert meme.keys()==TASKS
        scores['meme']=fmean(fmean(v) for v in meme.values())
    if mab:
        assert set(mab)=={k for block in SOURCES for k in block}
        # First three blocks get 1/4 each. Recommendation and the five ICL sources share the last 1/4.
        scores['mab']=sum(fmean(mab[k])*weight/len(block) for weight,block in
                          zip((.25,.25,.25,.125,.125),SOURCES,strict=True) for k in block)
    return scores,{k:len(v) for k,v in cells.items()}


def verify_disruption(t,arm,rows,costs):
    """Reconstruct missing work and re-score at the best jointly attainable outcome."""
    if t['split']=='dev' or arm not in t['groups']['main'] or arm=='native':
        return 0
    entry=t.get('technical',{})
    missing={k:v for k,v in rows.items() if v.get('invalid')}
    failed=sum(v[s].get('failures',0) for v in costs.values() for s in ('search','reader','judge'))
    report=entry.get('groups',{}).get(arm)
    if not missing and not failed:
        assert report is None
        return 0
    assert report['n']==len(rows) and report['invalid']==len(missing)
    assert report['attempts_failed']==failed
    proof=HOME/'proof'
    path=proof/'technical-v1.json'
    doc=get(path)
    assert entry['supplement']==sha(path) and entry['at']==doc['at']
    assert entry['digest']==doc['digest']==hash_object(doc['details'])
    checkpoint=get(proof/'pause-afd7a64f6e493320/checkpoint.json')
    assert entry['checkpoint']==doc['details']['pause']==hash_object(checkpoint)
    if not missing:
        assert not report['keys'] and report['core_max']==report['meme_max']==0
        return 0
    assert t['split'] in ('test','all')
    d=HOME/'experiments'/arm/'test'
    extra={}
    if arm=='Spec':
        x=entry['transport']
        prop=proof/'transport-v2.json'
        chain=get(prop)
        assert x['supplement']==sha(prop) and x['at']==chain['at']
        assert x['digest']==chain['digest']==hash_object(chain['details'])
        extra=get(proof/'pause-spec-000758/checkpoint.json')
        assert x['checkpoint']==chain['details']['checkpoint']==hash_object(extra)
        control=d/'spec-transport.json'
        snap=get(control)
        assert snap['checkpoint']==x['checkpoint'] and snap['code']==x['supplement']
        assert snap['unanswered']=={k:v for k,v in extra['pending'].items() if v['attempts']==2}
        assert snap['missing_judgments']=={k:v['failed_judge'] for k,v in missing.items() if v.get('failed_judge')}
    else:
        control=d/'technical.json'
        snap=get(control)
        assert snap['checkpoint']==entry['checkpoint'] and snap['code']==entry['supplement']
        assert snap['exhausted']=={k:v['failed_judge'] for k,v in missing.items()}
    assert get(d/'audit.json')['technical']==sha(control)
    best=dict(rows)
    ids=[]
    stages=Counter()
    for uid,v in missing.items():
        assert v['score']==0 or (v['score'] is None and v['phase']=='before')
        j=get(d/'judgments'/(uid+'.json'))
        if 'failed_inference' in v:
            state=extra['pending'][uid]
            key=state['key']
            a=get(d/'inference'/(uid+'.json'))
            assert state['attempts']==2 and v['failed_inference']==j['unanswered']==key
            assert not j['out'] and not j['calls'] and a['answer'] is None
            assert a['calls']==state['search'] and a['key']==v['reader']
            assert (a['key'] is None)==(state['stage']=='search')
            assert costs[uid][state['stage']]['failures']>=2
            ids.append(key)
            stages[state['stage']]+=1
        else:
            assert j['failed']==v['failed_judge'] and j['calls']==v['judge']
            assert set(j['out']).isdisjoint(j['failed'])
            assert set(j['out'])|set(j['failed'])==set(j['calls'])
            for part,key in j['failed'].items():
                state=checkpoint['pending'][key]
                assert (state['uid'],state['part'],state['status'])==(uid,part,'exhausted')
                assert len(state['attempts'])==2
                assert all(x['status']=='failed' and not x.get('usage') for x in state['attempts'])
                ids.append(key)
            stages['judge']+=1
        if v['suite'] in CORE:
            score=1.0
            if v['suite']=='beam' and j['calls']:
                score=fmean(j['out'][r]['score'] if r in j['out'] else 1.0 for r in j['calls'])
            best[uid]={**v,'score':score}
        else:
            assert v['suite']=='meme'
    assert sorted(ids)==report['keys'] and stages==report['stages']
    updated=0
    for q,pair in get(d/'meme.json')['rows'].items():
        key='meme__'+q
        damaged_before=pair['before_id'] is not None and 'meme__'+pair['before_id'] in missing
        damaged_after=key in missing
        assert bool(pair.get('invalid'))==(damaged_before or damaged_after)
        if not pair.get('invalid'):
            continue
        updated+=1
        assert not pair['correct'] and rows[key]['score']==0
        ok_before=not pair['before_id'] or damaged_before or pair['before_pass']
        ok_after=damaged_after or pair['after_pass']
        best[key]={**rows[key],'score':int(ok_before and ok_after)}
    assert updated==report['meme_affected']
    raw=calculate(rows)[0]; alternate=calculate(best)[0]
    compare(alternate['core']-raw['core'],report['core_max'])
    compare(alternate['meme']-raw['meme'],report['meme_max'])
    return len(missing)


def check_cost(rows,meta,line):
    if not rows:
        assert not line['answer_tokens'] and not line['response_p95_seconds']
        return
    assert len(rows)==int(line['questions'])
    def totals(field,which):
        return [sum(r[s].get(field,0) for s in which) for r in rows.values()]
    publish=meta['costs']['all']
    for stage in ('search','reader','judge'):
        count=sum(totals('calls',[stage]))
        assert count==int(line[stage+'_calls'])==publish[stage].get('calls',0)
    parts=['search','reader']
    for key,field in (('tokens','totalTokens'),('calls','calls'),('seconds','wall')):
        seq=totals(field,parts)
        compare(line['mean_answer_'+key],fmean(seq),.000501)
    wall=sorted(totals('wall',parts))
    compare(line['response_p95_seconds'],wall[(95*len(wall)-1)//100],.000501)
    assert int(line['answer_tokens'])==sum(totals('totalTokens',parts))
    compare(line['mean_visible_tokens'],fmean(v['memory'] for v in rows.values()),.000501)
    for head,key in (('mean_total_with_judge_tokens','totalTokens'),('mean_calls_with_judge','calls')):
        values=totals(key,parts+['judge'])
        compare(line[head],fmean(values),.0000501)
        assert sum(values)==publish['with_judge_'+key]['sum']


def draw_weights(rng,n):
    # Convert draws into per-history multiplicities. The report instead samples per-history records directly.
    picks=rng.integers(n,size=(N,n))
    return np.bincount((picks+np.arange(N)[:,None]*n).ravel(),minlength=N*n).reshape(N,n).astype(float)


@lru_cache(maxsize=12)
def schedule(shapes):
    rng=np.random.default_rng(20261230)
    return [draw_weights(rng,n) for n in shapes]


def verify_pair(a,b,pair,lines):
    common=sorted(a.keys()&b.keys())
    diffs={}
    groups=defaultdict(lambda:defaultdict(list))
    tasks=defaultdict(lambda:defaultdict(list))
    for k in common:
        left,right=a[k],b[k]
        s=left['suite']
        assert s==right['suite'] and left['bank']==right['bank']
        assert (left['score'] is None)==(right['score'] is None)
        if left['score'] is None:
            continue
        d=left['score']-right['score']
        diffs[k]=dict(left,score=d)
        bank=left['bank']
        groups[s][bank].append(d)
        if s=='meme':
            assert left['task']==right['task']
            tasks[left['task']][bank].append(d)
        if s=='mab':
            assert left['source']==right['source']
    estimates,_=calculate(diffs)
    assert estimates.keys()==pair.keys()==lines.keys()
    keys=[s for s in (*CORE,'meme') if s in estimates]
    draws=schedule(tuple(len(groups[s]) for s in keys))
    core=[];distributions={}
    for s,w in zip(keys,draws,strict=True):
        bank=sorted(groups[s])
        assert len(bank)==pair[s]['clusters']
        if s in CORE:
            z=w@np.array([[math.fsum(groups[s][k]),len(groups[s][k])] for k in bank])
            v=z[:,0]/z[:,1]
            core.append(v)
        else:
            cells=np.array([[p for t in sorted(TASKS) for p in
                             (math.fsum(tasks[t][k]),len(tasks[t][k]))] for k in bank])
            z=w@cells
            z=z[np.min(z[:,1::2],axis=1)>0]
            v=(z[:,::2]/z[:,1::2]).mean(axis=1)
            assert len(v)==pair[s]['valid']
        distributions[s]=v
    if len(core)==5:
        distributions['core']=sum(core)/5
    for s,q in pair.items():
        line=lines[s]
        compare(q['delta'],estimates[s])
        scaled(line['delta_points'],estimates[s])
        vals=[r['score'] for r in diffs.values() if (r['suite'] in CORE if s=='core' else r['suite']==s)]
        for k,h,actual in [('win','wins',sum(x>1e-10 for x in vals)),('loss','losses',sum(x< -1e-10 for x in vals)),
                            ('tie','ties',sum(abs(x)<=1e-10 for x in vals)),('n','n',len(vals))]:
            assert q[k]==int(line[h])==actual
        if s=='mab':
            assert q['ci'] is None and not line['low_95'] and not line['high_95']
            continue
        draws=distributions[s]
        assert len(draws)==int(line['valid_resamples'])
        assert q['clusters']==int(line['histories'])
        for x,y,col in zip(q['ci'],np.percentile(draws,[2.5,97.5]),('low_95','high_95'),strict=True):
            compare(x,y)
            scaled(line[col],y)


def verify_usage(obj):
    usage=obj['inputs'].get('usage')
    if not usage:
        return 0
    p=HOME/'proof'/obj['recipe']['usage']
    assert sha(p)==usage['proof']
    raw=get(p)
    assert raw['freeze']['key']==obj['inputs']['lock'] and raw['final']==usage['complete']
    assert raw['freeze']['at']==usage['frozen'] and p.stem=='weekly-'+hash_object(raw)[:16]
    totals=Counter()
    earlier=set()
    pending={(sp,name) for sp,t in obj['tables'].items() if sp in ('test','confirm')
             for name in t['groups']['main'] if name!='native'}
    for trial,row in zip(raw['trials'],usage['trials'],strict=True):
        n,sp=row['arm'],row['split']
        assert n==trial['arm'] and sp==trial['split']
        pending.remove((sp,n))
        d=HOME/'experiments'/n/sp
        s=sealed(d/'scores.json')
        ids=set()
        for k,a in sealed(d/'answers.json').items():
            if s[k]['reader'] is not None:
                ids.add(('reader',s[k]['reader']))
            else:
                assert n=='Spec' and sp=='test' and a['invalid'] and a['answer'] is None
                assert a['calls'][-1]==s[k]['failed_inference'] and not s[k]['judge']
            ids.update(('judge',c) for c in s[k]['judge'].values())
            ids.update(('search',c) for c in a['calls'])
        assert hash_object(sorted(ids))==trial['receipts']
        assert row['unique_dependencies']==len(ids)
        assert row['unseen_dependencies']==len(ids-earlier)
        earlier.update(ids)
        assert row['checks']==len(trial['polls'])
        for k,v in row.items():
            if k in ('arm','split'):continue
            if k not in ('checks','unique_dependencies','unseen_dependencies'):
                assert v==trial['actual'].get(k,0)
            totals[k]+=v
    assert not pending and dict(totals)==usage['totals']
    assert totals['attempts']==totals['success']+totals['fail']==sum(raw['attempts_by_slot'].values())
    assert totals['unseen_dependencies']==len(earlier)
    return len(earlier)


def verify_choices(t,ledgers):
    z=t.get('option_audit')
    if not z:
        return 0
    responses={}
    for n,item in z['methods'].items():
        q={k:v for k,v in ledgers[n].items() if v['suite']=='replay'}
        assert item['counts']['n']==len(q)==z['n']
        assert sum(v['score'] for v in q.values())==item['counts']['correct']
        records={}
        for part in z['sources']:
            data=sealed(HOME/'experiments'/n/part/'answers.json')
            records.update({k:v for k,v in data.items() if k in q})
        assert records.keys()==q.keys()
        responses[n]=records
        assert Counter(v['answer'].strip().lower() for v in records.values() if v['answer'] is not None)==item['picks']
        assert sum(v['answer'] is None for v in records.values())==item['counts'].get('unavailable',0)
    for n,pair in z['templates'].items():
        left=responses[n]
        right=responses['O'+n]
        assert all(left[k]['context']==right[k]['context'] and left[k]['calls']==right[k]['calls'] for k in left)
        assert sum(left[k]['answer'].strip().lower()!=right[k]['answer'].strip().lower() for k in left)==pair['changed']
        outcomes=Counter((ledgers[n][k]['score'],ledgers['O'+n][k]['score']) for k in left)
        for bits,key in [((1,0),'main_only'),((0,1),'original_only'),((0,0),'neither'),((1,1),'both')]:
            assert outcomes[bits]==pair[key]
    return len(responses)*z['n']


def audit(book):
    obj=get(book)
    assert obj['hash']==hash_object(obj['tables'])
    static=book.with_suffix('.sha256')
    hashes={}
    for row in static.read_text().splitlines():
        proof,name=row.split('  ')
        assert Path(name).name==name and sha(book.with_name(name))==proof
        hashes[name]=proof
    assert len(hashes)==4 and hashes[book.name]==sha(book)
    summary=read_csv(book.with_suffix('.csv'))
    rows={(x['sample'],x['method']):x for x in summary}
    assert len(rows)==len(summary)
    paired=read_csv(book.with_name(book.stem+'-paired.csv'))
    ids=defaultdict(dict)
    for x in paired:
        k=(x['sample'],x['left']+'~'+x['right'])
        assert x['metric'] not in ids[k]
        ids[k][x['metric']]=x
    receipts=read_csv(book.with_name(book.stem+'-checks.csv'))
    proofs={(x['sample'],x['arm'],x['split']):x for x in receipts}
    assert len(proofs)==len(receipts)
    stats=Counter(evidence_rows=len(proofs))
    if obj['inputs'].get('usage'):
        stats.update(usage_keys=verify_usage(obj))
    for sp,t in obj['tables'].items():
        ledgers={}
        for arm,meta in t['methods'].items():
            line=rows.pop((sp,arm))
            values,costs=load_one(arm,sp,meta,proofs)
            if arm in t['groups']['main']:
                assert values.keys()==sample(sp).keys()
            scores,den=calculate(values)
            assert scores.keys()==meta['scores'].keys()
            assert den==meta['denominators'] and line['ledger_sha256']==meta['ledger']
            assert int(line['questions'])==len(values)
            for s in (*CORE,'meme','mab','core'):
                compare(scores.get(s),meta['scores'].get(s))
                scaled(line['core_index' if s=='core' else s],scores.get(s))
            check_cost(costs,meta,line)
            affected=verify_disruption(t,arm,values,costs)
            if affected:
                stats.update(technical_bounds=affected)
            stats.update(methods=1,metrics=len(scores),recounted_cost_rows=len(costs))
            ledgers[arm]=values
        if t.get('option_audit'):
            stats.update(choices=verify_choices(t,ledgers))
        for k,detail in t['pairs'].items():
            left,right=k.split('~')
            verify_pair(ledgers[left],ledgers[right],detail,ids.pop((sp,k)))
            stats.update(pairs=1,pair_metrics=len(detail),intervals=sum(r['ci'] is not None for r in detail.values()))
        schedule.cache_clear()
    assert not ids and not rows and not proofs
    return dict(book=book.name,manifest=sha(static),audit_code=sha(Path(__file__)),samples=obj['recipe']['order'],
                checks=dict(stats),resamples=N)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('book',type=Path)
    p.add_argument('--seal',action='store_true')
    args=p.parse_args()
    assert __debug__
    result=audit(args.book)
    print(json.dumps(result,indent=2))
    if args.seal:
        dst=args.book.parent.parent/'independent-recount.json'
        if dst.exists():
            assert get(dst)==result
        else:
            with dst.open('x') as fd:
                json.dump(result,fd,indent=2,sort_keys=True)
                fd.write('\n')
