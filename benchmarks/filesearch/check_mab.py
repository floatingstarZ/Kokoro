"""Second implementation of MAB scoring. Input consists exclusively of already-sealed answers and judgments."""
import re,sys,string,json,math
from statistics import fmean
from collections import defaultdict,Counter
from benchmarks.expansion.mab.__main__ import offline
from benchmarks.expansion.mab.data import PAPER,DET,REC,SUM,LME,SOURCES,verified,read
from rapidfuzz.distance import Levenshtein
from functools import cache
sys.addaudithook(offline)
@cache
def films():
    catalog=read(verified('dataset','entity2id.json'))
    byid={}
    for url,i in catalog.items():
        title=re.sub(r'[_>\-]', ' ',url.split('/')[-1])
        byid[int(i)]=' '.join(re.sub(r'\([^()]*\)','',title).split())
    assert len(byid)==31161
    return byid,sorted(set(byid.values()))
def recommend(guess,ref):
    movies,options=films()
    predictions=[]
    lines=guess.split('1.',1)[-1] if '1.' in guess else guess.replace(',','\n')
    for entry in lines.split('\n')[:5]:
        title=re.sub(r'\([^()]*\)','',entry.strip())
        title=' '.join(re.sub(r'^\d+[.)、]?\s*[-—–]?\s*','',title).split())
        predictions.append(min(options,key=lambda v:Levenshtein.distance(v.lower(),title.lower())))
    return fmean(movies[int(i)] in predictions for i in ref)
def clean(s):
    txt=''.join(ch for ch in s.lower() if ch not in string.punctuation)
    return ' '.join(re.sub(r'\b(the|a|an)\b','',txt).split())
def check(r):
    s=r['source'];answer=r['answer'];out=r['replies'];gold=r['gold']
    if s==LME:return int(out['correct']['correct'])
    if s==SUM:
        f=out['fluency']['fluency']
        a=out['recall']['recall']/r['points']
        b=out['precision']['precision']/max(1,out['precision']['sentence_count'])
        return 2*f*a*b/(a+b) if a+b else 0
    if s==REC:return recommend(answer,gold)
    line=re.split(r'Answer:',answer,maxsplit=1,flags=re.I)[-1].partition('\n')[0].strip()
    line=re.sub(r'^(?i:Answer:)','',line).strip()
    forms=[line] if s.startswith(('icl_','eventqa_')) else [line,answer]
    match=s==DET or s.startswith('icl_')
    return int(any(clean(h)==clean(v) if match else clean(v) in clean(h) for v in gold for h in forms))
jobs=json.load(sys.stdin);scores=defaultdict(list)
for k,r in jobs.items():
    val=check(r);assert math.isclose(val,r['score'],abs_tol=1e-10),k
    scores[r['source']].append(val)
v={s:fmean(x) for s,x in scores.items()}
parts=defaultdict(list)
for s,z in v.items():
    if not s.startswith('icl_'):parts[SOURCES[s][0]].append(z)
if set(PAPER)==set(v):
    parts['Test_Time_Learning'].append(fmean(x for s,x in v.items() if s.startswith('icl_')))
    macro=fmean(map(fmean,parts.values()));assert len(parts)==4
else:macro=None
print(json.dumps(dict(n=len(jobs),sources=v,macro=macro)))
