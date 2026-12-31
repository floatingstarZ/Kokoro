"""Offline PersonaMem source coverage and within-context answer disagreements.

No model access. Reads only already audited outputs and the publicly released choice table.
"""
import argparse
import ast
from collections import Counter, defaultdict
import re
from bad_cases import persona,HASHES
from compare import index,sealed
from fsdata import OUT,SRC,filehash,read,save,digest
from grade import outputs,read_answers
from library import area,linkpath

PLAN=SRC/'OPTION_AUDIT.md'
ARMS=('F8','Lite8','Flex','Spec')
MATCHES=tuple('O'+n for n in ARMS if n!='Spec')
EXPECTED={'dev':29,'test':111,'confirm':40}
ROLES=('user','system','assistant')


def phrases(text):
    terms=re.findall(r'[a-z0-9]+',text.lower())
    return {x for x in zip(terms,terms[1:],terms[2:]) if any(len(t)>=6 for t in x)}


def hints(retrieval,options,parts):
    # Each phrase gets at most one vote per choice. No use of correctness or cross-segment phrases.
    votes=Counter(x for opt in options for x in phrases(re.sub(r'^\([a-d]\)\s*','',opt)))
    common={x for x,n in votes.items() if n>=2}-phrases(retrieval)
    return {i:hit for i,(who,text) in parts.items() if who=='user' and (hit:=phrases(text)&common)}


def pieces(r,original):
    marker=read(linkpath(r))
    assert marker['prefix']==r['prefix'] and marker['n']==r['n']==len(marker['source_files'])
    result={}
    raw=[]
    for j,expected in enumerate(marker['source_files'],1):
        src=area(r)/'files'/f'S{j:05d}.json'
        assert filehash(src)==expected
        unit=read(src)
        raw.append(unit['source'])
        rebuilt=defaultdict(str)
        for i,f,t,_p,_dt,who,role,_,text,_ in unit['lines']:
            assert i==len(result)+1 and f==j and role==who and role in ROLES
            result[i]=role,text.strip()
            rebuilt[t,who]+=text
        assert '\n\n'.join(f'[{role.upper()}] {text}' for (_t,role),text in rebuilt.items())==unit['source']
    assert '\n\n'.join(original)=='\n\n'.join(raw)
    assert len(result)==marker['rows']
    return result


def trial(name,sp):
    d=outputs(name,sp)
    audit=read(d/'audit.json')
    for k,h in audit['sha'].items():
        assert filehash(d/k)==h
    if name in MATCHES:
        assert read(d/'official-templates.json')['n']==len(index(sp))
    scores=sealed(d/'scores.json')
    ans,_=read_answers(d)
    assert read(d/'scores.json')['answers']==digest(ans)
    return d,ans,scores


def selected(uid,target,parts,labels,row,arm):
    d,ans,scores=arm
    a=ans[uid];z=scores[uid]
    assert z['reader']==a['key'] and not z['judge']
    doc=read(d/'evidence'/(uid+'.json'))
    assert a['context']==digest(doc) and doc['prefix']==row['prefix']
    ids=doc['trace']['ids']
    assert set(ids)<=parts.keys() and len(set(ids))==len(ids)
    seen=Counter()
    matched=set()
    for i in ids:
        who,text=parts[i]
        assert text and text in doc['body'],(uid,d.parent.name,i)
        seen[who]+=1
        matched.update(labels.get(i,()))
    if z.get('invalid'):
        assert d==outputs('Spec','test') and z['failed_stage']=='search'
        assert a['answer'] is None and not ids and a['key'] is None
        assert a['calls'][-1]==z['failed_inference']==doc['trace']['unavailable']
        option=None
    else:
        option=a['answer'].strip().lower()
        assert option in ('a','b','c','d')
    assert z['score']==(option==target)
    return dict(seen=seen,shared=len(matched),answer=option,correct=option==target,context=a['context'],
                calls=digest(a['calls']),reader=a['key'],segments=digest(ids),body=digest(doc['body']))


def summarize(rows,names):
    result={}
    for n in names:
        totals=Counter()
        picks=Counter()
        wrong=Counter()
        types=Counter()
        distribution=Counter()
        for q in rows.values():
            v=q['methods'][n]
            types[q['task']]+=1
            if v['answer'] is None:
                totals.update(n=1,unavailable=1)
                continue
            complete={role:v['seen'].get(role,0)==q['available'][role] for role in ROLES}
            cue=bool(q['shared']);hit=bool(v['shared'])
            assert v['shared']<=q['shared'] and (not complete['user'] or not cue or hit)
            totals.update(n=1,correct=v['correct'],full_user=complete['user'],
                          full_user_wrong=complete['user'] and not v['correct'],
                          full_all=all(complete.values()),full_all_wrong=all(complete.values()) and not v['correct'],
                          marked=cue,shown=hit,unseen_correct=cue and not hit and v['correct'],
                          seen_correct=hit and v['correct'])
            picks[v['answer']]+=1
            if not v['correct']:
                wrong[q['task']]+=1
                distribution[q['person']]+=1
        result[n]=dict(counts=totals,picks=picks,wrong=wrong,types=types,users_with_errors=len(distribution),
                       max_errors_one_user=max(distribution.values(),default=0))
    contrasts={}
    for n in ARMS[:3]:
        if 'O'+n not in names:
            continue
        dist=Counter()
        changes=Counter()
        for q in rows.values():
            x,y=q['methods'][n],q['methods']['O'+n]
            assert all(x[k]==y[k] for k in ('context','calls','segments','body','seen','shared'))
            diff=x['answer']!=y['answer']
            if diff:changes[q['person']]+=1
            dist.update(n=1,changed=diff,same_request=x['reader']==y['reader'],
                        main_only=x['correct'] and not y['correct'],original_only=y['correct'] and not x['correct'],
                        both=x['correct'] and y['correct'],neither=not x['correct'] and not y['correct'],
                        changed_both_wrong=diff and not x['correct'] and not y['correct'])
        assert dist['changed']==sum(dist[k] for k in ('main_only','original_only','changed_both_wrong'))
        dist.update(changed_users=len(changes),max_changes_one_user=max(changes.values(),default=0))
        contrasts[n]=dist
    return dict(methods=result,templates=contrasts,gold=Counter(v['target'] for v in rows.values()),
                n=len(rows),persons=len({v['person'] for v in rows.values()}))


def locate(sp,templates):
    return OUT/'analysis'/('option-audit-v2-'+sp+('-paired' if templates else '-early')+'.json')


def audit(sp,templates):
    names=ARMS+MATCHES if templates else ARMS
    bank,questions=persona()
    arms={n:trial(n,sp) for n in names}
    rows={}
    for uid,r in sorted(index(sp).items()):
        if r['suite']!='replay':
            continue
        q=r['q'];x=questions[q['id']]
        user=q['user'];end=int(x['end_index_in_shared_context'])
        assert x['shared_context_id']==user and 0<end<=len(bank[user])
        options=ast.literal_eval(x['all_options'])
        assert [z[:3] for z in options]==['(a)','(b)','(c)','(d)']
        assert q['query']==q['retrieval']+'\n\n'+'\n'.join(options)
        parts=pieces(r,bank[user][:end])
        labels=hints(q['retrieval'],options,parts)
        target=x['correct_answer'].strip('() ')
        assert target in ('a','b','c','d')
        methods={n:selected(uid,target,parts,labels,r,data) for n,data in arms.items()}
        rows[uid]=dict(target=target,person=digest(user),task=x['question_type'],end=end,
                       shared=len(set().union(*labels.values())),available=Counter(w for w,_ in parts.values()),
                       methods=methods)
    assert len(rows)==EXPECTED[sp]
    src={n:{f:filehash(d/f) for f in ('scores.json','audit.json','answers.json')} for n,(d,_,_) in arms.items()}
    summary=summarize(rows,names)
    if templates and locate(sp,False).exists():
        early=read(locate(sp,False))
        assert digest(early['rows'])==early['digest'] and early['plan']==filehash(PLAN)
        for k,z in rows.items():
            assert early['rows'][k]=={**z,'methods':{n:z['methods'][n] for n in ARMS}}
    rec=dict(split=sp,code=filehash(SRC/'option_audit.py'),plan=filehash(PLAN),
             original=HASHES,inputs=src,stats=summary,digest=digest(rows),rows=rows)
    save(locate(sp,templates),rec)
    print(sp,templates,len(rows),digest(rows))
    for n,v in summary['methods'].items():
        print(n,*[v['counts'][k] for k in ('correct','full_user','full_user_wrong','full_all','marked','shown','unseen_correct')])
    for k,v in summary['templates'].items():
        print(k,*[v[i] for i in ('changed','main_only','original_only','neither','changed_users')])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('split',nargs='+',choices=list(EXPECTED))
    p.add_argument('--templates',action='store_true')
    args=p.parse_args()
    assert __debug__
    for part in args.split:audit(part,args.templates)
