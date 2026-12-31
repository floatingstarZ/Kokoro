"""Independent, answer-blind PersonaMem prefix audit. No evidence text is included in output."""
from ledger2 import *
from bad_cases import T,HASHES,REV
from pathlib import Path
from reserve import N,load
from codex_amb import blob,SHA
import csv,re,functools
SPAN=32
def words(s):return tuple(re.findall(r'\w+',s.casefold()))
def book():
    for name,h in HASHES.items():assert filehash(T/name)==h
    maps={}
    with (T/'shared_contexts_32k.jsonl').open() as f:
        for line in f:
            for key,rows in json.loads(line).items():
                assert key not in maps
                maps[key]=[words(x['content']) for x in rows]
    with (T/'questions_32k.csv').open(newline='') as f:
        rows={r['question_id']:(r['shared_context_id'],int(r['end_index_in_shared_context'])) for r in csv.DictReader(f)}
    return maps,rows
def phrase(t):return ' '+' '.join(t)+' '
def targets(prefix,question,unseen):
    # A spanning phrase must be inside a single actual future message.
    visible=phrase([w for turn in prefix for w in turn])
    q=phrase(words(question))
    @functools.lru_cache(maxsize=90000)
    def never(tt):return phrase(tt) not in visible and phrase(tt) not in q
    def find(context):
        actual=words(context)
        index=defaultdict(list)
        for p in range(len(actual)-SPAN+1):
            index[actual[p:p+SPAN]].append(p)
        best=None;first=None
        for i,msg in enumerate(unseen):
            for j in range(len(msg)-SPAN+1):
                tile=msg[j:j+SPAN]
                if tile not in index or not never(tile):continue
                for p in index[tile]:
                    if first is None:first=[i,j,p]
                    if best and best['length']>=min(len(msg)-j,len(actual)-p):continue
                    n=SPAN
                    while j+n<len(msg) and p+n<len(actual) and msg[j+n]==actual[p+n]:n+=1
                    if best is None or best['length']<n:
                        best=dict(turn=i,start=j,at=p,length=n,fragment=digest(msg[j:j+n]))
        return dict(hit=bool(best),first=first,longest=best)
    return find

def reference():
    # No upstream answer, reference answer, rubric or judgment field is projected.
    spec=read(HERE/'mini700.lock.json')['panels']['replay']['refs'][2]
    raw,x=blob(spec['path'])
    assert x==spec and not raw['oracle'] and raw['total_queries']==589
    reserve={r['query_id']:(r['query'],r['context']) for r in raw['results']}
    assert len(reserve)==589
    return reserve,x
def controls(full):
    groups={'D189':[r['q']['id'] for r in cases('dev','replay')]}
    data={'D189':{'W2':entry('VerifyW','W2'),'Ask':entry('Days189','Ask')}}
    if full:
        for name,sp in [('K100','k'),('Y528','y')]:
            groups[name]=[r['q']['id'] for r in load(sp)['items'] if r['suite']=='replay']
            data[name]={k:entry(name,k) for k in ('W2','Ask')}
        from zpanel import frozen
        groups['Z200']=[r['q']['id'] for r in frozen()['items'] if r['suite']=='replay']
    check={}
    for g,keys in groups.items():
        for k in keys:
            assert k not in check
            controls={}
            for name,arm in data.get(g,{}).items():
                key='replay__'+k
                e=read(arm['folder']/'evidence'/(key+'.json'))
                assert digest(e)==arm['answers'][key]['context']
                controls[name]=e['body']
            check[k]=(g,controls)
    return check
def devset(keys):
    records=read(B/'mini700/replay/blind.json')
    return {k:(records[k]['query'],records[k]['upstream']) for k in keys}
def verify(full=False):
    if full:assert (V/'studies/Y528/done.json').is_file()
    signatures={f:filehash(N/f) for f in ('CUTOFF.md','cutoff.py','test_cutoff.py')}
    if full:
        seal=read(V/'proof/cutoff-design.json')
        assert seal['code']==signatures and seal['at']<read(V/'studies/Y528/done.json')['at']
    elif not (V/'proof/cutoff-design.json').exists():
        assert not (V/'studies/Y528/done.json').exists()
        save(V/'proof/cutoff-design.json',dict(at=stamp(),code=signatures))
    maps,edges=book()
    trials=controls(full)
    dev=devset([k for k,(s,_) in trials.items() if s=='D189'])
    rows,ref=reference() if full else (dev,None)
    assert all(rows[k]==v for k,v in dev.items())
    audit={};groups=defaultdict(Counter)
    for k,(question,body) in sorted(rows.items()):
        u,end=edges[k];hist=maps[u]
        assert 0<end<=len(hist)
        g,local=trials.get(k,('other',{}))
        mark=targets(hist[:end],question,hist[end:])
        record={a:mark(text) for a,text in dict(upstream=body,**local).items()}
        for tag in ['all',g]:
            seen=groups[tag]
            for a,m in record.items():
                seen[a+'_n']+=1;seen[a+'_hit']+=int(m['hit'])
        audit[digest(k)]=dict(group=g,cutoff=end,rows=len(hist),question=digest(question),
                              upstream=digest(body),matched=record)
    if full:assert set(trials)<=set(rows)
    proof=dict(sha=SHA,refs=ref,persona_revision=REV,original=HASHES,code=signatures,
               width=SPAN,groups=groups,keys=digest(audit))
    save(V/'proof'/('cutoff-all.json' if full else 'cutoff-dev.json'),dict(summary=proof,items=audit))
    print(dict(groups),digest(proof))
    return proof
if __name__=='__main__':
    assert sys.argv[1:] in (['dev'],['all'])
    verify(sys.argv[1]=='all')
