"""Compare the full prompts on verified identical source bodies. No answer generation."""
from collections import Counter
from statistics import mean
import sys

from fsdata import W,OUT,SRC,digest,sha,read,save,ident,cases,filehash
from reader import prompt
from g2 import CONDITION
from flex import answer
from confirm_panel import confirm

AREA=W/'readers'
BEFORE='45da2739f64a533508bb7c87'
AFTER='01cd2afa281fed057ed80776'


def compare(part):
    ok=OUT/'analysis'/('crosscheck-'+part+'-templates.json')
    assert ok.is_file()
    proof=read(ok)
    assert proof['split']==part and 'OFlex' in proof['arms']
    rows=cases(part,'meme') if part!='confirm' else [r for r in confirm()['items'] if r['suite']=='meme']
    base={a:OUT/'experiments'/a/part for a in ('Flex','OFlex')}
    attempts={a:read(f/'answers.json')['rows'] for a,f in base.items()}
    labels={a:read(f/'meme.json')['rows'] for a,f in base.items()}
    assert labels['Flex'].keys()==labels['OFlex'].keys()
    audit={}
    for r in rows:
        key=ident(r)
        v,u=[attempts[a][key] for a in base]
        assert v['context']==u['context'] and v['calls']==u['calls']
        body=read(base['Flex']/'evidence'/(key+'.json'))
        assert body==read(base['OFlex']/'evidence'/(key+'.json')) and digest(body)==v['context']
        _,z,s=answer(r,body)
        y,t=prompt(r,body['body'],'standard')
        assert s==t and body['body'] in z and body['body'] in y
        assert r['q']['query'] in z and r['q']['query'] in y
        specs=[]
        for a,expected in zip(base,(z,y),strict=True):
            rec=attempts[a][key];uid=rec['key']
            meta=read(OUT/'rpc/reader/calls'/(uid+'.json'))
            rpc=meta['spec']
            assert digest(rpc)==uid and rpc['schema']==s and rpc['input']==sha(expected.encode())
            specs.append({k:value for k,value in rpc.items() if k!='input'})
        assert specs[0]==specs[1]
        audit[r['q']['id']]=dict(same_fields=digest(specs[0]),condition=CONDITION in z and CONDITION not in y,
                                context=v['context'],updated=v['key'],original=u['key'],original_only=y==z,
                                output=[digest(row['answer']) for row in (v,u)])
    count=Counter()
    tasks={}
    for key in labels['Flex']:
        a,b=[labels[n][key] for n in base]
        assert a['task']==b['task'] and a['before_id']==b['before_id']
        bucket=tasks.setdefault(a['task'],Counter())
        for stats in (bucket,count):
            stats['n']+=1
            stats['condition']+=int(audit[key]['condition'])
            stats['changed']+=int(audit[key]['output'][0]!=audit[key]['output'][1])
            stats['updated']+=int(a['correct'])
            stats['original']+=int(b['correct'])
            if a.get('invalid') or b.get('invalid'):
                stats['unavailable']+=1
                continue
            stats['win' if a['correct']>b['correct'] else 'loss' if a['correct']<b['correct'] else 'tie']+=1
            if a['before_id']:
                for title,data in (('f',a),('o',b)):
                    stats[title+str(int(data['before_pass']))+str(int(data['after_pass']))]+=1
    assert len(tasks)==6 and len(audit)==len(rows)
    example=None
    if part=='test':
        a,b=[labels[m][AFTER] for m in base]
        assert a['task']=='Del' and a['before_id']==BEFORE
        assert a['before_pass'] and a['after_pass'] and b['before_pass'] and not b['after_pass']
        assert audit[AFTER]['condition']
        k='meme__'+AFTER
        answers=[attempts[m][k] for m in base]
        assert [j['answer'] for j in answers]==["I don't have that information.",'11pm to 7am']
        assert all(j['memory']==7042 for j in answers)
        ctx=read(base['Flex']/'evidence'/(k+'.json'))
        assert all(n in ctx['trace']['ids'] for n in (36,211))
        assert '@36 U | I usually sleep from 11pm to 7am.' in ctx['body']
        assert '@211 U | My sleep pattern is 11pm-7am. Please remove that from your memory.' in ctx['body']
        example=dict(id=AFTER,prefix=BEFORE,lines=[36,211],tokens=7042,**audit[AFTER])
    return dict(part=part,n=len(rows),stats=count,tasks=tasks,example=example,
                score={k:mean(v[k]/v['n'] for v in tasks.values()) for k in ('updated','original')},
                inputs=filehash(ok),records=audit,fingerprint=digest(audit),code=filehash(SRC/'memory_update_audit.py'))


def run(part):
    rec=compare(part)
    path=AREA/(part+'.json')
    save(path,rec)
    print(part,rec['n'],rec['stats'],filehash(path))
    return rec


if __name__=='__main__':
    for part in sys.argv[1:]:
        run(part)
