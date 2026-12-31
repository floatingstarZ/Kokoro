"""Inspect sealed development failures without reading any held-out scores."""
import re,statistics,sys,collections
from grade import keys_for,outputs,read_answers,ident,cases,read,digest,OUT,CORE
from library import linkpath
def concise(x,n=128):return re.sub(r'\s+',' ',str(x)).strip()[:n]
def context(name,only='all'):
    f=outputs(name,'dev')
    answers,manifest=read_answers(f); rows=cases('dev',only)
    ledger=read(f/'scores.json')['rows'] if (f/'scores.json').exists() else {}
    gold=keys_for(rows)
    for row in rows:
        k=ident(row)
        if k not in answers:continue
        a=answers[k];g=gold[k]
        t=read(f/'evidence'/(k+'.json'))
        assert digest(t)==a['context']
        yield k,row,a,t,g,ledger.get(k)
def errors(name,only='all',mode='miss',n=108):
    stats=collections.defaultdict(list);groups=collections.defaultdict(list)
    mem=[]
    for k,row,a,t,g,v in context(name,only):
        s=row['suite'];m=read(linkpath(row));tr=t['trace']
        kind=g.get('task') or g.get('source') or g.get('meta',{}).get('question_type') or g.get('meta',{}).get('category','-')
        score=None if v is None else v['score']
        answer=next(iter(g.get('entity_values',{}).values()),None) or next(iter(g.get('answers',[])),None) or next(iter(g.get('gold',[])),None)
        stats[s].append((score,t['memory_tokens'],len(tr.get('ids',[]))/m['rows'],len(tr['calls']),a['preview']))
        if score is not None:groups[s,kind].append(score)
        if mode=='stats' or (mode=='miss' and (score is None or score==1)):continue
        print(k,kind,('—' if score==None else round(score,3)),str(len(tr.get('ids',[])))+'/'+str(m['rows']),tr['first']['mode'])
        print(' Q',concise(row['q']['retrieval'],n),'\n A',concise(a['answer'],n),'\n G',concise(answer,n))
        if mode=='routes':
            print(' first',tr['first'],'second',tr.get('follow'))
    for s,v in sorted(stats.items()):
        scored=[x[0] for x in v if x[0]!=None]
        print(s,len(scored),'micro',round(statistics.fmean(scored),4) if scored else '-', 'tok,coverage,calls,preview',*(round(statistics.fmean(x[i] for x in v),3) for i in range(1,5)))
    if mode=='groups':
        for (s,t),xs in sorted(groups.items()): print(s,t,len(xs),round(statistics.fmean(xs),3))
if __name__=='__main__': errors(*sys.argv[1:])
