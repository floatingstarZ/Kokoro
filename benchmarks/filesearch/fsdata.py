"""Blind snapshots and deterministic future-proof split. Never expose key files to the caller."""
from collections import Counter, defaultdict
import os, sys, json, hashlib, time
from pathlib import Path
from hs900_common import (read,save,encode,digest,sha,filehash,ROOT,B,HERE,LOCK,D,CORE,TOTAL,stamp,load_inputs)
SRC=Path(__file__).resolve().parent
OUT=B/"fs-search"
W=ROOT/".kokoro/shared/workspace/memory-research/fs900"
PANEL=OUT/"panel.json"
def ranked(s):return sha(("fs900/v1/"+s).encode())
def history(b):
    path=D/'inputs'/(b['bank']+'.json')
    assert filehash(path)==b['sha']
    h=read(path)
    assert (h['bank'],h['suite'])==(b['bank'],b['suite'])
    return h
def prepare():
    manifest=load_inputs()
    lock=read(LOCK)
    assert filehash(HERE/'mini700.lock.json')==lock['core']
    private=B/'expansion/mab/pilots/mini900-v1/private/key.json'
    assert filehash(private)==lock['mab']['gold']
    sources=defaultdict(list)
    for k,z in read(private).items():sources[z["source"]].append(k)
    assert len(sources)==14 and all(len(v)==4 for v in sources.values())
    devm={min(v,key=ranked) for v in sources.values()}
    dev=set()
    for s,n in zip([*CORE,'meme'],[28,2,7,4,2,2],strict=True):
        banks=[r['bank'] for r in manifest['banks'] if r['suite']==s]
        dev.update(sorted(banks,key=ranked)[:n])
    counts=Counter()
    out=[]
    for b in manifest["banks"]:
        h=history(b);s=h['suite']
        end=0
        for no,v in enumerate(h["snapshots"]):
            assert end<v['n']<=len(h["docs"])
            assert digest(h['docs'][:v['n']])==v['prefix']
            end=v['n']
            for q in v['queries']:
                assert (q["user"]==h["user"]) == (s!="meme" or no==0)
                assert q["user"]==v["queries"][0]["user"] and set(q)<=set(("query","retrieval","id","user","meta"))
                assert set(q['meta'])<={'query_timestamp','speaker_a','speaker_b'}
                assert q['retrieval'].strip()
                if s=='replay': assert q['retrieval'] in q['query'] and q['retrieval']!=q['query']
                split='dev' if h['bank'] in dev or (s=='mab' and q['id'] in devm) else 'test'
                counts[s,split]+=1
                out.append(dict(bank=h['bank'],suite=s,view=no,n=end,prefix=v['prefix'],split=split,q=q))
        assert end==len(h['docs'])
    assert len(out)==len({(r['suite'],r['q']['id']) for r in out})==900
    assert Counter(r['suite'] for r in out)==TOTAL
    panel=dict(items=out,id=digest(out),lock=filehash(LOCK),inputs=manifest['summary'],banks=manifest['banks'])
    save(PANEL,panel)
    print('locked',panel['id'],counts,flush=True)
def panel():
    p=read(PANEL)
    assert digest(p['items'])==p['id'] and digest(p['banks'])==p['inputs'] and filehash(LOCK)==p['lock']
    return p
def ident(r):return r['suite']+'__'+r['q']['id']
def cases(split='dev',only='all'):
    rows=[r for r in panel()['items'] if (split=='all' or split==r['split']) and (only=='all' or r['suite'] in only.split(','))]
    assert rows
    return sorted(rows,key=lambda r:ranked(ident(r)))
if __name__=='__main__':prepare()
