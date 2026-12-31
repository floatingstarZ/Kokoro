"""Rebuild public quantitative reports from sealed data only, including paired consequences and actual usage."""
from __future__ import annotations
from collections import Counter,defaultdict
from functools import cache
from statistics import fmean
from datetime import datetime
import csv,io,math
from fsdata import *
from grade import outputs,read_answers,summarize
from compare import ledger,paired,sealed,ci,boot
from sensitivity import report as format_check
from cost import summarize as summarize_cost
from confirm_panel import CX,confirm
import numpy as np

SEVEN=(*CORE,'meme','mab')
COLUMNS=(*CORE,'core','meme','mab')
PREVIOUS=('upstream','mem0','rawrag','dense15','workspace','none')
TIMES=('search','reader','judge')
def parts(split):return ('dev','test') if split=='all' else (split,)

def suite_stats(values):
    stats=summarize(values)
    stats.update(rows=len(values),submitted=dict(Counter(x['suite'] for x in values.values())))
    stats['histories']={s:len({x['bank'] for x in values.values() if x['suite']==s}) for s in stats['submitted']}
    stats['invalids']=sum(bool(x.get('invalid')) for x in values.values())
    return stats

@cache
def profile(name,split):
    if name=='public':
        pkg=read(OUT/'public'/(split+'.json'))
        assert pkg['digest']==digest(pkg['rows'])
        return pkg['rows']
    return ledger(name,split)

def rollup_cost(items):
    rows={}
    for k,record in items.items():
        rows[k]={**record,**{stage:Counter(record[stage]) for stage in TIMES}}
    def pack(x):
        z=summarize_cost(x)
        z['cases']=len(x)
        for metric in ('wall','calls','totalTokens'):
            values=sorted(sum(v[stage].get(metric,0) for stage in TIMES) for v in x.values())
            z['with_judge_'+metric]={'sum':round(sum(values),3),'mean':round(fmean(values),4),
                                 'p95':round(values[math.ceil(len(values)*.95)-1],4)}
        return z
    return {s:pack({k:v for k,v in rows.items() if s=='all' or v['suite']==s})
            for s in ('all',*sorted({v['suite'] for v in rows.values()}))}

@cache
def detail(name,split,strict=True):
    vals=profile(name,split);info=suite_stats(vals)
    info.update(name=name,split=split,ledger=digest(vals))
    if name in PREVIOUS or name in ('public','native'):
        if name=='native':
            own=read(OUT/'peer'/'native.json')
            assert own['files']['scores.json']==filehash(D/'qa/scores.json')
            assert own['files']['answers.json']==filehash(D/'qa/answers.json')
            info['match']=own['lookup']
            adj=format_check(name,split)
            info['format']={k:v for k,v in adj.items() if k!='diff'}
        return info
    provenance={};usage={};support=defaultdict(Counter)
    quality=Counter();bill=Counter();boundary=Counter()
    for p in parts(split):
        f=outputs(name,p)
        ans,m=read_answers(f)
        assert read(f/'scores.json')['answers']==digest(ans)
        audit=f/'audit.json';hashes={}
        if strict or audit.is_file():
            checks=read(audit)
            assert checks['trial']==m['trial']
            for target,expected in checks['sha'].items():assert filehash(f/target)==expected
            quality.update(checks['quality']);bill.update(checks['builds'])
            hashes['audit']=filehash(audit)
        for fn in ('scores.json','answers.json','manifest.json','end.json'):
            hashes[fn]=filehash(f/fn)
        if (f/'costs.json').exists():
            stats=sealed(f/'costs.json')
            assert stats.keys()==ans.keys()
            assert not set(usage)&stats.keys()
            usage.update(stats);hashes['costs']=filehash(f/'costs.json')
        elif strict:assert name=='S4state'
        if (f/'support.json').exists():
            su=read(f/'support.json')
            assert su['digest']==digest(su['rows'])
            for s,vals in su['stats'].items():support[s].update(vals)
            hashes['support']=filehash(f/'support.json')
        if (f/'boundary.json').exists():
            q=read(f/'boundary.json')
            assert q['answers']==digest(ans)
            boundary.update(q['counts']);hashes['blinding']=filehash(f/'boundary.json')
        if (f/'official-templates.json').exists():
            assert read(f/'official-templates.json')['n']==len(ans)
            hashes['templates']=filehash(f/'official-templates.json')
        provenance[p]=dict(hashes=hashes,method=m['trial'],panel=m['panel'],
            start=read(f/'start.json')['at'],end=read(f/'end.json')['at'])
    info['receipts']=provenance
    if usage:
        info['costs']=rollup_cost(usage)
        assert len(usage)==info['rows']
    if set(support):info['support']=dict(support)
    if quality:info['audit']=dict(quality)
    if bill:info['build']=dict(bill)
    if boundary:info['masking']=dict(boundary)
    if 'mab' in info['scores']:
        adjust=format_check(name,split)
        info['format']={k:v for k,v in adjust.items() if k!='diff'}
    return info

def compare_names(left,right,split):
    x=profile(left,split);y=profile(right,split)
    z=paired(x,y)
    sx,sy=summarize(x)['scores'],summarize(y)['scores']
    for s,q in z.items():
        if s in sx and s in sy and 'delta' in q:
            assert math.isclose(q['delta'],sx[s]-sy[s],abs_tol=1e-9),s
    if 'core' in z:
        for k in ['win','loss','tie','clusters']:z['core'][k]=sum(z[s][k] for s in CORE)
        z['core']['drop_one']={s:fmean(z[t]['delta'] for t in CORE if t!=s) for s in CORE}
    return z

def head_to_head(names,split):
    data={name:detail(name,split) for name in names}
    pair={}
    for i,n in enumerate(names):
        for m in names[i+1:]:
            if n in PREVIOUS or n=='public':continue
            pair[n+'~'+m]=compare_names(n,m,split)
    return dict(split=split,methods=data,pairs=pair)

def emit_csv(columns,rows):
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=columns,lineterminator='\n')
    writer.writeheader()
    for item in rows:
        assert set(item)<=set(columns)
        writer.writerow(item)
    return out.getvalue()
def scaled(x):return round(100*x,6) if x is not None else None
def summary_csv(tables):
    keys=['sample','method','questions','core_index',*SEVEN,'search_calls','reader_calls','judge_calls',
          'answer_tokens','mean_answer_tokens','mean_answer_calls','mean_total_with_judge_tokens','mean_calls_with_judge','mean_answer_seconds','response_p95_seconds','mean_visible_tokens','mab_label_check','ledger_sha256']
    def rows():
        for split,t in tables.items():
            for name,v in t['methods'].items():
                r=v['scores'];usage=v.get('costs',{}).get('all',{})
                item=dict(sample=split,method=name,questions=v['rows'],core_index=scaled(r.get('core')),
                          **{s:scaled(r.get(s)) for s in SEVEN},ledger_sha256=v['ledger'],
                          mab_label_check=scaled(v.get('format',{}).get('adjusted')))
                if usage:
                    item.update(**{s+'_calls':usage[s].get('calls',0) for s in TIMES},
                                mean_answer_seconds=usage['answer_wall']['mean'],response_p95_seconds=usage['answer_wall']['p95'],
                                mean_visible_tokens=usage['memory']['mean'],answer_tokens=usage['answer_totalTokens']['sum'],
                                mean_answer_tokens=usage['answer_totalTokens']['mean'],mean_answer_calls=usage['answer_calls']['mean'],
                                mean_total_with_judge_tokens=usage['with_judge_totalTokens']['mean'],
                                mean_calls_with_judge=usage['with_judge_calls']['mean'])
                yield item
    return emit_csv(keys,rows())
def pair_csv(tables):
    keys=['sample','left','right','metric','n','histories','delta_points','low_95','high_95','wins','losses','ties','valid_resamples']
    def rows():
        for split,t in tables.items():
            for pair,diff in t['pairs'].items():
                left,right=pair.split('~')
                for metric,v in diff.items():
                    interval=v.get('ci') or [None,None]
                    yield dict(sample=split,left=left,right=right,metric=metric,n=v['n'],histories=v.get('clusters'),
                        delta_points=scaled(v.get('delta')),low_95=scaled(interval[0]),high_95=scaled(interval[1]),
                        wins=v.get('win'),losses=v.get('loss'),ties=v.get('tie'),valid_resamples=v.get('valid',20000 if interval[0]!=None else None))
    return emit_csv(keys,rows())
def brief(split,names):
    for name in names:
        d=detail(name,split)
        costs=d.get('costs',{}).get('all',{})
        print(name,' '.join(f"{100*d['scores'][s]:.2f}" if s in d['scores'] else '·' for s in COLUMNS),
              costs.get('answer_wall',{}).get('mean','-'),costs.get('answer_totalTokens',{}).get('mean','-'))
if __name__=='__main__':brief(sys.argv[1],sys.argv[2:])
