"""Separate counterfactual for the MAB label prefix, never replace a frozen score."""
import re,sys
from fsdata import *
from grade import outputs,read_answers,keys_for,mab_macro
from compare import sealed,ledger
from statistics import fmean
def normalize(x):
    item=x.strip().partition('\n')[0].strip()
    m=re.fullmatch(r'(?:answer\s*:\s*)?label\s*:\s*([0-9]+)\.?',item,re.I)
    return m[1] if m else None
def report(name,split):
    if split=='all':
        pairs=[report(name,p) for p in ('dev','test')]
        data=[r for p in pairs for r in p['diff']]
        basic=ledger(name,split)
    else:
        if split=='confirm':
            from confirm_panel import confirm
            from locked import confirm_keys
            cases0=confirm()['items'];keys=confirm_keys(cases0)
            basic=sealed(outputs(name,split)/'scores.json')
            rows=[r for r in cases0 if r['suite']=='mab']
        else:
            rows=cases(split,'mab');keys=keys_for(rows)
            basic=ledger(name,split)
        if name=='native':
            ans={r['suite']+'__'+r['id']:r['answer'] for r in sealed(D/'qa/answers.json')}
        else:ans={k:r['answer'] for k,r in read_answers(outputs(name,split))[0].items()}
        data=[]
        for r in rows:
            k=ident(r);g=keys[k]
            if not g['source'].startswith('icl_'):continue
            assert all(re.fullmatch('[0-9]+',v) for v in g['gold'])
            value=normalize(ans[k])
            if value is not None:
                new=int(value in g['gold'])
                data.append(dict(id=k,source=g['source'],original=basic[k]['score'],parsed=new))
    fixed={r['id']:r['parsed'] for r in data}
    sources=defaultdict(list);after=defaultdict(list);classification=Counter()
    for k,v in basic.items():
        if v['suite']!='mab':continue
        s=v['source'];sources[s].append(v['score']);after[s].append(fixed.get(k,v['score']))
        if s.startswith('icl_'):
            classification.update(total=1,before=v['score'],after=fixed.get(k,v['score']))
    return dict(original=mab_macro({s:fmean(x) for s,x in sources.items()})[1],adjusted=mab_macro({s:fmean(x) for s,x in after.items()})[1],diff=data,icl=classification)
if __name__=='__main__':
    for name in sys.argv[2:]:
        r=report(name,sys.argv[1]);print(name,r['original'],r['adjusted'],r['icl'])
