"""Detect exact duplication between a search preview and a later Reader packet. No inference."""
from contextlib import closing
from pathlib import Path
from collections import Counter,defaultdict
import json
import sys

from address_session import render,plain,delta,restore
from attribution import frame
from directio import checked
from evidence import Selection,lookup
from fscall import verify
from ledger2 import entry,V,save,read,ident,stamp,filehash,digest,sha,encode
from neighborhoods import rank_days
from protocol import bindings,control,rows_for
from retrieve import connect,table,nt

BASE = V/'proof/session'


def lock():
    files = ('SESSION.md','address_session.py','test_session.py','session_probe.py')
    sources = {f:filehash(Path(__file__).parent/f) for f in files}
    path = BASE/'plan.json'
    if not path.exists():
        assert not (V/'studies/Y528/done.json').exists()
        save(path,dict(at=stamp(),sources=sources))
    assert read(path)['sources']==sources
    return digest(read(path))


def recover(row,data):
    k = ident(row)
    stored = data['answers'][k]
    query = row['q']['retrieval']
    ctx = read(data['folder']/'evidence'/(k+'.json'))
    tr = ctx['trace']
    key, = stored['calls']
    root = V/'rpc/search'
    spec = read(root/'calls'/(key+'.json'))['spec']
    assert spec['part']=='expand' and spec['prefix']==row['prefix']
    turn = len(verify(root,key,spec))
    original = read(root/'raw'/key/str(turn)/'request.json')['params']['input'][0]['text']
    db,meta = connect(row)
    with closing(db):
        rows = table(db)
        first = lookup(db,meta,row,'fixed','general')
        seq,seed = rank_days(rows,first['ranking'],first['routes'],query)
        assert seed==tr['expand']['seed']
        box = Selection(rows,2850)
        box.take(seq)
        raw,exposed = box.render(set())
        assert sha(raw.encode())==tr['expand']['initial_sha']
        assert original.endswith('\nQuestion: '+query+'\nMatches:\n'+raw+'\nQuestion: '+query)
        assert sha(original.encode())==spec['input']
        shared = list(dict.fromkeys(exposed+tr['ids']))
        fetched,proof = checked(row,meta,rows,shared)
        signature = digest([row['bank'],row['view'],row['prefix'],meta['db'],meta['table']])
        before = render(signature,fetched,exposed)
        after = render(signature,fetched,tr['ids'],tr['stars'])
        assert before.text==raw and nt(raw)==stored['preview']
        assert after.text==ctx['body'] and nt(ctx['body'])==stored['memory']
        assert frame(data,k)['body']==sha(after.text.encode())
    packets = dict(first=plain(before),normal=plain(after),delta=delta(before,after))
    exact = [i for i in packets['delta']['parts'] if type(i)==int]
    assert set(exact)==set(exposed)&set(tr['ids'])
    lengths = {}
    for name,info in packets.items():
        wire = encode(info)
        if name!='first':
            assert restore(before,json.loads(wire))==after.text
        lengths[name] = {'tokens':nt(wire.decode()),'bytes':len(wire)}
    return dict(preview=len(exposed),sent=len(after.order),reused=len(exact),payload=lengths,
                verified=digest([proof,packets,original,stored['key']]))


def totals(items):
    z = dict(n=len(items),preview=sum(v['preview'] for v in items),reused=sum(v['reused'] for v in items),
             sent=sum(v['sent'] for v in items))
    for field in ('bytes','tokens'):
        groups = [[v['payload'][part][field] for part in ('first','normal','delta')] for v in items]
        x,y,h = map(sum,zip(*groups))
        z[field] = dict(first=x,normal=y,delta=h,normal_total=x+y,delta_total=x+h,
                        longer=sum(c>b for _,b,c in groups),adaptive_total=x+sum(min(b,c) for _,b,c in groups))
    return z


def run(name):
    assert name in ('Days189','Y528')
    key = lock()
    data = entry(name,'Ask')
    split = data['split']
    items = rows_for(split)
    records = {}
    suite = defaultdict(list)
    with bindings(split,items),control('packet',False):
        for r in items:
            k = ident(r)
            if not data['answers'][k]['calls']:
                continue
            records[k] = recover(r,data)
            suite[r['suite']].append(records[k])
    assert len(records)==sum(len(r['calls']) for r in data['answers'].values())
    stats = {s:totals(v) for s,v in suite.items()}
    stats['all'] = totals(list(records.values()))
    summary = dict(n=len(items),design=key,digest=digest(records),groups=stats)
    save(BASE/(name+'.json'),dict(summary=summary,records=records))
    print(name,'restored',stats['all'])


if __name__=='__main__':
    assert __debug__
    for n in sys.argv[1:]:
        run(n)
