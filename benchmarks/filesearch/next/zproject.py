"""One-way input projection from pinned, public AMB contexts. No reading of upstream grades."""
from ledger2 import *
from zpanel import DEST,frozen,N
from codex_amb import blob,SHA
from matrix_chat import clean_context
import re,paircheck
AVAILABLE=('long','locomo','beam','life')
BOX=DEST/'archive'
def sanitize(s,q,raw):
    if not isinstance(raw,str):raise ValueError('missing retrieval')
    if not raw.strip():return '',0
    if s=='long':
        text,counters=clean_context(raw,q['id'])
        return text,counters['removed']
    if s=='beam':
        # Exact metadata suffix only. Store offsets transiently to check invertibility.
        uid=re.escape(q['user'])
        pat=re.compile(r' · chunk: beam-100k-u'+uid+'_'+uid+r'_s\d+_\d+_\d+(?=_$)',re.MULTILINE)
        dropped=[]
        def remove(m):
            line=raw[raw.rfind('\n',0,m.start())+1:m.start()]
            if not line.startswith(('_mentioned:','_occurred:')) or 'mentioned:' not in line:raise ValueError('unknown metadata')
            dropped.append((m.start(),m[0]))
            return ''
        new=pat.sub(remove,raw);copy=new
        for pos,part in dropped:copy=copy[:pos]+part+copy[pos:]
        if copy!=raw:raise ValueError('lossy removal')
        return new,len(dropped)
    if s not in ('life','locomo'):raise ValueError('unsupported suite')
    return raw,0

def project(s,rows):
    lookup={r['q']['id']:r for r in rows}
    assert s in AVAILABLE and len(rows)==len(lookup)==40
    spec=read(HERE/'mini700.lock.json')['panels'][s]['refs'][2]
    pub,ref=blob(spec['path'])
    assert ref==spec and 'hindsight' in ref['path'] and not pub['oracle']
    assert pub['answer_llm']=='gemini:gemini-3.1-pro-preview'
    pool={p['query_id']:(p['query'],p.get('context')) for p in pub['results'] if p['query_id'] in lookup}
    assert len(pool)==sum(p['query_id'] in lookup for p in pub['results'])
    info=dict(ref=ref,mode=pub['mode'],count=len(rows),kept=0,units=0,empty=0)
    del pub
    accepted={};removed={}
    for qid,row in sorted(lookup.items()):
        k=ident(row);q=row['q']
        if qid not in pool:removed[k]='absent';continue
        question,raw=pool[qid]
        if not question or question!=q['query']:removed[k]='question';continue
        question_sha=sha(question.encode())
        try:
            text,count=sanitize(s,q,raw)
            use=dict(query_id=qid,query_sha=question_sha,context=text)
            text_sha=sha(text.encode())
            paircheck.check_projection(use,qid=qid,query_sha=sha(q['query'].encode()),clean_sha=text_sha)
        except (AssertionError,ValueError):
            removed[k]='unrecognized field or ID';continue
        f=BOX/'input'/(k+'.json')
        save(f,use)
        accepted[k]=dict(sealed=filehash(f),body=text_sha,question=question_sha,original=sha(raw.encode()),removed=count)
        info['kept']+=1;info['units']+=count;info['empty']+=int(not text)
    return info,accepted,removed
def prepare():
    if not __debug__:raise RuntimeError('checks required')
    final=read(V/'studies/Y528/done.json')
    assert final['lock']==read(V/'proof/y-once.json')['digest']
    assert SHA==paircheck.AMB
    p=frozen();records={};recorded={};reject={}
    for s in AVAILABLE:
        info,accepted,removed=project(s,[r for r in p['items'] if r['suite']==s])
        records.update(accepted);reject.update(removed)
        recorded[s]=info
        print(s,'kept',info['kept'],'metadata',info['units'],'empty',info['empty'],'held out',Counter(removed.values()),flush=True)
    assert len(records)+len(reject)==160 and not records.keys()&reject.keys()
    assert {f.stem for f in (BOX/'input').glob('*.json')}==set(records)
    seal=dict(pin=SHA,panel=p['id'],after=digest(final),source={f:filehash(N/f) for f in ('zproject.py','paircheck.py','CUTOFF.md','ZPLAN.md')},
              summary=recorded,records=records,excluded=reject,policy={'replay':'not run, cutoff gap'})
    save(BOX/'seal.json',seal)
    print('projected',len(records),digest(seal))
    return seal
if __name__=='__main__':prepare()
