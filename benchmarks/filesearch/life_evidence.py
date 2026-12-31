"""Post-score LifeBench source tracing. No model, no generated answer, no search-code changes."""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import cache
import re
from statistics import mean
import sys

from fsdata import SRC, W, OUT, filehash, digest, read, save, cases, ident
from retrieve import connect, table
from evidence import compact

HOME=W/'life'
ORIGINAL=HOME/'our_en.json'
SHA='9f10d933a313e9c7af9a9882888c055915dcc63968d4fc642bcc50fccaf49330'
ARMS=('F8','P8','Q8')
CHAT=re.compile(r'^(agent_chat\d+)_(\d+)$')


def block_network(event, args):
    if event.startswith('socket.'):
        raise RuntimeError('offline audit')


@cache
def source():
    assert filehash(ORIGINAL)==SHA
    material=read(ORIGINAL)
    assert len(material)==10 and sum(len(x['qa']) for x in material)==2003
    return {x['sample_id']:x for x in material}


def refcode(raw):
    date=re.fullmatch(r'(\d{4}-\d{2}-\d{2})_(.+)',raw)
    return date.groups() if date else ('',raw)


def map_book(row, name):
    db, manifest=connect(row)
    try:
        lines=table(db)
    finally:
        db.close()
    raw=source()[name]['conversation']
    # Serial ID, turn position, speaker and text must agree. Ignore no
    # mismatched record even if the same short ID occurs elsewhere.
    original={}
    nonempty=sorted(int(k[8:]) for k,x in raw.items() if re.fullmatch(r'session_\d+',k) and x)
    assert len(nonempty)==row['n']
    for pos,index in enumerate(nonempty,1):
        for n, turn in enumerate(raw['session_'+str(index)],1):
            original[pos,n]=turn
    buckets=defaultdict(list)
    for i,x in lines.items():
        buckets[x['f'],x['t']].append(i)
    full=defaultdict(list)
    short=defaultdict(list)
    chats=defaultdict(list)
    for slot, turn in original.items():
        raw_id=turn['dia_id']
        date,suffix=refcode(raw_id)
        ids=buckets[slot]
        content=turn['text']+(' [Image: '+turn['blip_caption']+']' if turn.get('blip_caption') else '')
        valid=(bool(ids) and all(lines[i]['who']==turn['speaker'] and lines[i]['ref']==raw_id for i in ids)
               and ''.join(lines[i]['body'] for i in ids)==content)
        record=dict(ids=ids,ref=raw_id,valid=valid,date=date,slot=list(slot))
        full[raw_id].append(record)
        short[suffix].append(record)
        if match:=CHAT.fullmatch(suffix):
            chats[match[1]].append((int(match[2]),record))

    def resolve(k):
        if k in full or k in short:
            group=full.get(k,short.get(k))
            if len(group)!=1:
                return 'duplicate', []
            status='exact' if k in full else 'short'
        elif k in chats:
            entries=chats[k]
            values=[n for n,rec in entries]
            group=[rec for n,rec in sorted(entries,key=lambda e:e[0])]
            if len(set(values))!=len(entries) or len({r['date'] for r in group})!=1:
                return 'duplicate', []
            if sorted(values)!=list(range(len(values))):
                return 'broken', []
            status='chat'
        else:
            return 'missing', []
        if not all(r['valid'] for r in group):
            return 'mismatch', []
        return status,[r['ids'] for r in group]
    stats=dict(archive=manifest['db'],original=len(original),matched=sum(v['valid'] for g in full.values() for v in g),
               records=len(buckets),lines=len(lines),prefix=row['prefix'])
    assert stats['matched']==stats['original']==stats['records'], stats
    return lines,resolve,stats


def verdict(targets, available):
    # Strict per-annotation completeness plus sensitivity using any
    # complete turn in a referenced conversation. A partial turn never counts.
    hits=Counter()
    for item in targets.values():
        threads=item['turns']
        assert threads
        values=[set(ids)<=available for ids in threads]
        hits['all']+=int(all(values))
        hits['any']+=int(any(values))
        hits['turns']+=sum(values)
    return dict(hits)


def collect(part):
    assert part in ('dev','test','confirm')
    # Do not even load the archived external labels until all relevant QA arms are sealed.
    paths={n:OUT/'experiments'/n/part for n in ARMS}
    proof=OUT/'analysis'/('onehop-'+part+'.json')
    assert proof.exists() and all((p/'audit.json').exists() for p in paths.values())
    ledger=read(proof)
    template=read(OUT/'analysis'/('template-'+part+'-Q8-P8-F8.json'))
    assert template['digest']==ledger['templates'] and not template['diff']
    assert digest(template['rows'])==template['digest']
    answers={}
    scores={}
    for n,p in paths.items():
        ans=read(p/'answers.json')
        assert ans['digest']==digest(ans['rows'])==ledger['answers'][n]
        answers[n]=ans['rows']
        score=read(p/'scores.json')
        assert digest(score['rows'])==score['digest']
        scores[n]=score['rows']
    if part=='confirm':
        from confirm_panel import confirm
        rows=[x for x in confirm()['items'] if x['suite']=='life']
    else:
        rows=cases(part,'life')
    assert len(rows)=={'dev':30,'test':110,'confirm':40}[part]
    records={}
    banks={}
    params=Counter()
    for bank in sorted(set(r['bank'] for r in rows)):
        group=[r for r in rows if r['bank']==bank]
        user=group[0]['q']['user']
        assert all(r['q']['user']==user and r['prefix']==group[0]['prefix'] for r in group)
        lines,resolve,banks[bank]=map_book(group[0],user)
        for r in group:
            uid=ident(r)
            assert len(set(template['rows'][uid].values()))==1
            name,qid=r['q']['id'].rsplit('_q',1)
            assert name==user
            label=source()[name]['qa'][int(qid)]
            assert label['question'].strip()==r['q']['query'].strip()
            targets={}
            evidence=list(dict.fromkeys(label['evidence'] or []))
            for ref in evidence:
                status,ids=resolve(ref)
                targets[ref]=dict(status=status,turns=ids)
                params[status]+=1
            aligned=bool(targets) and all(v['turns'] for v in targets.values())
            a={}
            for n,p in paths.items():
                ans=answers[n][uid]
                score=scores[n][uid]
                assert not score.get('invalid') and score['score'] in (1,0)
                ctx=read(p/'evidence'/(uid+'.json'))
                assert digest(ctx)==ans['context'] and ctx['prefix']==r['prefix']
                tr=ctx['trace']
                assert compact(lines,tr['ids'],set(tr['anchors']))==ctx['body']
                queries=tr['routes']
                assert queries[0][0]==r['q']['retrieval']
                pool=set(i for v in queries for i in v[2])
                a[n]=dict(call=ans['key'],score=score['score'],body=digest(ctx['body']),memory=ans['memory'],
                          routes=queries, sent=tr['ids'], archive=ans['context'], searches=ans['calls'])
                if aligned:
                    sent=set(tr['ids'])
                    a[n]['stats']=dict(
                        first=verdict(targets,set(queries[0][2])), pool=verdict(targets,pool),
                        sent=verdict(targets,sent), union=verdict(targets,pool|sent))
                    a[n]['present']=[key for key,v in targets.items() if all(set(g)<=sent for g in v['turns'])]
            assert a['F8']['routes'][0]==a['Q8']['routes'][0]==a['P8']['routes'][0]
            records[uid]=dict(group=str(label['category']), targets=targets, mapped=aligned, bank=bank, arms=a)
    return dict(part=part,official=SHA,design=filehash(SRC/'LIFE_AUDIT.md'),code=filehash(SRC/'life_evidence.py'),
                templates=filehash(proof), banks=banks,counts=params, rows=records, digest=digest(records))


def recount(rec):
    mapped=[v for v in rec['rows'].values() if v['mapped']]
    counts=Counter('mapped' if v['mapped'] else 'unmapped' if v['targets'] else 'empty' for v in rec['rows'].values())
    sides={}
    for arm in ARMS:
        totals=Counter()
        for v in mapped:
            a=v['arms'][arm]
            n=len(v['targets'])
            t=a['stats']
            totals['targets']+=n
            totals['pass']+=int(a['score'])
            for stage in ('first','pool','sent','union'):
                totals[stage]+=t[stage]['all']
                totals[stage+'_full']+=int(t[stage]['all']==n)
                totals[stage+'_any']+=int(t[stage]['any']==n)
            totals['not_in_pool_or_shown']+=n-t['union']['all']
            totals['candidate_only']+=t['pool']['all']-len([key for key,vv in v['targets'].items()
                if key in a['present'] and all(set(g)<={j for z in a['routes'] for j in z[2]} for g in vv['turns'])])
            totals['full_fail']+=int(t['sent']['all']==n and not a['score'])
        totals['mean_coverage']=mean(v['arms'][arm]['stats']['sent']['all']/len(v['targets']) for v in mapped)
        assert totals['first']==sum(v['arms']['F8']['stats']['first']['all'] for v in mapped)
        sides[arm]=dict(totals)
    diffs={}
    for base in ('F8','P8'):
        tally=defaultdict(Counter)
        for v in rec['rows'].values():
            left,right=v['arms']['Q8'],v['arms'][base]
            diff=left['score']-right['score']
            z='win' if diff>0 else 'loss' if diff<0 else 'tie'
            tally['all'][z]+=1
            if not v['mapped']:
                tally['unmapped'][z]+=1
                continue
            n=len(v['targets'])
            l,r=(set(x['present']) for x in (left,right))
            code=str(int(len(r)==n))+str(int(len(l)==n))
            for k in (code,'mapped', 'gain' if r<l else 'loss' if l<r else 'equal' if l==r else 'mix'):
                t=tally[k]
                t[z]+=1
                t['base_total']+=len(r)/n
                t['new_total']+=len(l)/n
        diffs[base]=dict(tally)
    return dict(part=rec['part'], n=len(rec['rows']),counts=counts, refs=rec['counts'],
                sides=sides, changes=diffs,question_hash=rec['digest'])


def main():
    sys.addaudithook(block_network)
    for part in sys.argv[1:]:
        rec=collect(part)
        summary=recount(rec)
        save(HOME/(part+'.json'),rec)
        save(HOME/(part+'-summary.json'),summary)
        print(part,rec['digest'],summary['counts'],rec['counts'])
        print('mapped turns',sum(v['matched'] for v in rec['banks'].values()),sum(v['original'] for v in rec['banks'].values()))
        for n,z in summary['sides'].items():print(n,z)
        print('Q8/F8',summary['changes']['F8'])


if __name__=='__main__':
    main()
