"""Recheck LifeBench coverage directly from the file store, without the SQL mapping or evaluator."""
import json
import re
from collections import Counter, defaultdict
from functools import cache
import sys

from fsdata import SRC, OUT, W, filehash, digest, read, save

HOME=W/'life'
ARM=('F8','P8','Q8')


@cache
def raw():
    path=HOME/'our_en.json'
    assert filehash(path)=='9f10d933a313e9c7af9a9882888c055915dcc63968d4fc642bcc50fccaf49330'
    return {v['sample_id']:v for v in read(path)}


def file_ids(name, bank, stats):
    directory=OUT/'index'/filehash(SRC/'library.py')[:12]/bank/'files'
    entries=sorted(directory.glob('S*.json'))
    conv=raw()[name]['conversation']
    indices=sorted(int(z.split('_')[1]) for z,t in conv.items() if re.fullmatch(r'session_\d+',z) and t)
    assert len(entries)==len(indices)
    ranges=defaultdict(list)
    lines={}
    for doc,key in zip(entries,indices,strict=True):
        rec=read(doc)
        original=conv['session_'+str(key)]
        assert json.loads(rec['source'])==original
        by_turn=defaultdict(list)
        for row in rec['lines']:
            by_turn[row[2]].append(row)
            assert row[0] not in lines
            lines[row[0]]=row
        assert len(by_turn)==len(original)
        for no,v in enumerate(original,1):
            rows=by_turn[no]
            name=v['dia_id']
            assert all(x[7]==name and x[5]==v['speaker'] for x in rows)
            assert ''.join(x[8] for x in rows)==v['text']
            assert re.fullmatch(r'\d{4}-\d{2}-\d{2}_.*',name)
            label=re.sub(r'^(agent_chat\d+)_\d+$',r'\1',name[11:])
            ranges[label].append([x[0] for x in rows])
    assert len(lines)==stats['lines']
    assert sum(map(len,ranges.values()))==stats['matched']==stats['original']==stats['records']
    return ranges,lines


def review(part):
    data=read(HOME/(part+'.json'))
    sums=read(HOME/(part+'-summary.json'))
    assert digest(data['rows'])==data['digest']==sums['question_hash']
    assert data['design']==filehash(SRC/'LIFE_AUDIT.md') and data['code']==filehash(SRC/'life_evidence.py')
    p={a:OUT/'experiments'/a/part for a in ARM}
    ledgers={a:read(directory/'scores.json')['rows'] for a,directory in p.items()}
    query_counts=Counter()
    n_records,n_mapped=0,0
    delivered=defaultdict(Counter)
    lost=Counter()
    pair=defaultdict(Counter)
    misses=Counter()
    changes=[]
    for b,v in data['banks'].items():
        subset=[(k,x) for k,x in data['rows'].items() if x['bank']==b]
        user=subset[0][0].rsplit('__',1)[1].rsplit('_q',1)[0]
        refs,lines=file_ids(user,b,v)
        for k,x in subset:
            prefix,idx=k.rsplit('_q',1)
            assert prefix=='life__'+user
            label=raw()[user]['qa'][int(idx)]
            keys=set(label['evidence'])
            assert keys==set(x['targets'])
            mapped=bool(keys) and all(z in refs for z in keys)
            assert x['mapped']==mapped
            for name in keys:
                target=x['targets'][name]
                assert target['turns']==refs.get(name,[]),name
                if name not in refs:
                    misses[re.sub(r'\d+$','',name)]+=1
            if mapped:
                n_mapped+=1
                n_records+=len(keys)
            successes={}
            observed={}
            for a in ARM:
                trace=x['arms'][a]
                record=read(p[a]/'evidence'/(k+'.json'))
                assert digest(record)==trace['archive']
                assert trace['routes']==record['trace']['routes']
                body=record['body']
                sent=[int(i) for i in re.findall(r'^\*?@(\d+) [^\n]*? \| ',body,re.M)]
                assert trace['sent']==sent
                assert len(sent)==len(set(sent))
                for i in sent:
                    assert ' | '+lines[i][8].strip() in body
                successes[a]=trace['score']
                assert trace['score']==ledgers[a][k]['score']
                if not mapped:
                    continue
                def complete(available,mode=all):
                    return {key for key in keys if mode(all(i in available for i in t) for t in refs[key])}
                in_body=complete(set(sent))
                observed[a]=in_body
                assert in_body==set(trace['present'])
                routes=[set(t[2]) for t in trace['routes']]
                found=complete(set.union(*routes))
                counter=delivered[a]
                counter['sent']+=len(in_body)
                counter['sent_full']+=int(keys==in_body)
                counter['sent_any']+=int(keys==complete(set(sent),any))
                counter['first']+=len(complete(routes[0]))
                counter['pool']+=len(found)
                counter['candidate_only']+=len(found-in_body)
                counter['full_fail']+=int(keys==in_body and not trace['score'])
                counter['pass']+=int(trace['score'])
                counter['targets']+=len(keys)
            for base in ('F8','P8'):
                d=successes['Q8']-successes[base]
                state='win' if d>0 else 'loss' if d<0 else 'tie'
                full=(''.join(str(int(observed[a]==keys)) for a in (base,'Q8')) if mapped else 'unmapped')
                query_counts[base]+=d
                pair[base,'all'][state]+=1
                pair[base,full][state]+=1
                if d and base=='F8':
                    added=observed['Q8']-observed[base] if mapped else set()
                    lost_ids=observed[base]-observed['Q8'] if mapped else set()
                    for key in added:
                        status=set(i for t in refs[key] for i in t)
                        pool=set(i for r in x['arms']['Q8']['routes'][1:] for i in r[2])
                        lost['new_in_follow']+=int(status<=pool)
                        lost['new']+=1
                    changes.append(dict(key=k,state=state,mapped=mapped,code=full,
                                        added=sorted(added), removed=sorted(lost_ids)))
    assert n_mapped==sums['counts']['mapped']
    for a in ARM:
        for k,v in delivered[a].items():
            assert v==sums['sides'][a][k],(a,k,v,sums['sides'][a][k])
    for (a,g),counts in pair.items():
        for z in ('win','tie','loss'):
            assert counts[z]==sums['changes'][a][g].get(z,0)
    assert sum(misses.values())==sums['refs'].get('missing',0)
    return dict(material=filehash(HOME/(part+'.json')),report=filehash(HOME/(part+'-summary.json')),
                review=filehash(SRC/'life_review.py'), n=n_mapped, refs=n_records, net=query_counts,
                missing=misses, added=lost, changes=sorted(changes,key=lambda v:v['key']))


if __name__=='__main__':
    for part in sys.argv[1:]:
        result=review(part)
        save(HOME/(part+'-review.json'),result)
        print(part, digest(result), {k:result[k] for k in ('n','refs','net','missing','added')})
