"""After scoring only: compare exposed quotations against original LongMemEval and LoCoMo annotations."""
from fsdata import *
from grade import read_answers,outputs
from compare import sealed
from retrieve import connect,table
from statistics import fmean
from functools import cache
PATHS={'long':B/'data/2026-12/longmemeval-s/longmemeval_s_cleaned.json','locomo':B/'data/2026-12/locomo/data/locomo10.json'}
@cache
def material(s):
    return {x['question_id' if s=='long' else 'sample_id']:x for x in read(PATHS[s])}
@cache
def labels(s,k,bank,view,prefix,n,question):
    r=dict(bank=bank,view=view,prefix=prefix,n=n)
    db,m=connect(r);groups=defaultdict(list)
    try:
        for x in table(db).values():
            key=(x['f'],x['t']) if s=='long' else x['ref']
            groups[key].append(x)
    finally:db.close()
    data=material(s)
    if s=='long':
        x=data[k]
        assert x['question'].strip()==question.strip() and len(x['haystack_sessions'])==n
        keys=[]
        for i,session in enumerate(x['haystack_sessions'],1):
            for j,turn in enumerate(session,1):
                lines=groups[i,j]
                assert turn['content'].strip()==''.join(y['body'] for y in lines).strip() and all(y['role']==turn['role'] for y in lines)
                if turn.get('has_answer'):keys.append((i,j))
        assert bool(keys)==(not k.endswith('_abs'))
    else:
        uid,no=k.split('_q')
        x=data[uid]['qa'][int(no)]
        assert x['question'].strip()==question.strip()
        keys=list(dict.fromkeys(x['evidence']))
    missing=[v for v in keys if not groups.get(v)]
    refs=[[p['line'] for p in groups[z]] for z in keys if groups.get(z)]
    return refs,missing

def inspect(name,split):
    from confirm_panel import confirm
    f=outputs(name,split)
    ledger=sealed(f/'scores.json');ans,man=read_answers(f)
    assert read(f/'scores.json')['answers']==digest(ans)
    rows=confirm()['items'] if split=='confirm' else cases(split,man['trial']['only'])
    assert digest(rows)==man['rows']
    data={};stat=defaultdict(Counter)
    for r in rows:
        s=r['suite']
        if s not in PATHS:continue
        k=ident(r);query=r['q']
        refs,missing=labels(s,query['id'],r['bank'],r['view'],r['prefix'],r['n'],query['query'])
        sc=stat[s];sc['total']+=1
        if missing or not refs:
            kind='unresolved' if missing else 'unannotated'
            sc[kind]+=1;data[k]=dict(kind=kind,missing=missing);continue
        a=ans[k];score=int(ledger[k]['score'])
        ev=read(f/'evidence'/(k+'.json'));assert digest(ev)==a['context']
        tr=ev['trace'];targets={j for group in refs for j in group}
        item=dict(kind='mapped',refs=refs,score=score);sc.update(mapped=1,correct=score)
        stages={'visible':tr['ids']}
        if 'ranking' in tr:
            stages.update(rank10=tr['ranking'][:10],rank40=tr['ranking'][:40])
        if 'open' in tr:
            stages.update(preview=tr['open']['preview_ids'],selected=tr['open']['selected'])
        for step,ids in stages.items():
            hits=set(ids)&targets
            whole=len(hits)==len(targets)
            category='all' if whole else 'some' if hits else 'none'
            sc[step+'_n']+=1;sc[step+'_'+category]+=1;sc[step+'_'+category+'_ok']+=score
            item[step]=dict(kind=category,seen=len(hits),total=len(targets))
        if 'preview' in stages and item['preview']['kind']=='all' and item['visible']['kind']!='all':
            sc['dropped']+=1;sc['dropped_wrong']+=1-score
        data[k]=item
    result=dict(rows=data,digest=digest(data),stats=stat,docs={s:filehash(path) for s,path in PATHS.items()})
    save(f/'support.json',result)
    for s,c in stat.items():print(name,split,s,'n/mapped/unresolved/all/all-wrong/none/none-correct/rank10-all/preview-all/selected-all/dropped',c['total'],c['mapped'],c['unresolved'],c['visible_all'],c['visible_all']-c['visible_all_ok'],c['visible_none'],c['visible_none_ok'],c['rank10_all'],c['preview_all'],c['selected_all'],c['dropped'])
    return result
if __name__=='__main__':
    for name in sys.argv[2:]: inspect(name,sys.argv[1])
