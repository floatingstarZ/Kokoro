"""Compile deterministic, versioned file addresses and an FTS5 side index for each visible prefix."""
import sqlite3, re, itertools, time, os, json, functools
from fsdata import *
import tiktoken
TOK=tiktoken.get_encoding('cl100k_base')
def nt(text):return len(TOK.encode_ordinary(text))
def split(text,limit=450):
    ids=TOK.encode_ordinary(text)
    if not ids:return
    start=0
    while start < len(ids):
        end=min(start+limit,len(ids))
        while end>start:
            try:
                s=TOK.decode_bytes(ids[start:end]).decode('utf-8')
                break
            except UnicodeDecodeError:end-=1
        assert end>start
        yield s
        start=end

BEAM=re.compile(r'(?m)^\[(?:(?P<date>[^]\n]+?)\s*\|\s*)?Turn (?P<turn>\d+)\] (?P<who>User|Assistant):\s*',re.I)
def format_doc(s,doc,state):
    raw=doc['content'];d=(doc['event_date'] or '')[:10]
    if s in ('long','meme','locomo','life') or (s=='mab' and doc['event_date'] and raw.startswith('[{')):
        for t in json.loads(raw):
            if 'role' in t:
                yield d,t['role'],t['content'],''
            else:
                caption=t.get('blip_caption')
                yield d,t['speaker'],t['text']+(' [Image: '+caption+']' if caption else ''),t.get('dia_id','')
    elif s=='replay':
        for t in re.split(r'\n\n(?=\[(?:USER|ASSISTANT|SYSTEM)\] )',raw):
            who,body=t.split('] ',1)
            yield d,who[1:].lower(),body,''
    elif s=='beam':
        matches=list(BEAM.finditer(raw))
        if not matches:yield state['date'],'document',raw,''
        elif raw[:matches[0].start()].strip():yield state['date'],'document',raw[:matches[0].start()],''
        for i,m in enumerate(matches):
            if m['date']:state['date']=m['date']
            end=matches[i+1].start() if i+1<len(matches) else len(raw)
            yield state['date'],m['who'].lower(),raw[m.end():end],m['turn']
    else:
        if state['shape']=='examples':
            parts=re.split(r'(?i)(?<=\d)\s*\n\s*\n+',raw)
        elif state['shape']=='relations':
            parts=re.split(r'(?<!\S)(?=\d{1,7}\. The )',raw)
        elif 'Document ' in raw[:150]:
            parts=re.split(r'(?=\bDocument \d+:)',raw)
        elif state['shape']=='dialogues':
            parts=re.split(r'(?=\bDialogue \d+:)',raw)
        else:parts=[raw]
        for part in parts:
            if part.strip():yield d,'document',part,''
def shape(raw):
    if raw.lstrip().startswith('Here is a list of facts:'):return 'relations'
    if len(re.findall(r'\blabel:\s*\d+',raw[:5000],re.I))>3:return 'examples'
    if re.match(r'\s*Dialogue \d+:',raw):return 'dialogues'
    if re.match(r'\s*Document \d+:',raw):return 'articles'
    return 'plain'
def clean_role(who):
    low=who.lower()
    if low.endswith('assistant'):return 'assistant'
    if low in ('user','system','document'):return low
    return 'speaker'
def area(r):return OUT/'index'/filehash(SRC/'library.py')[:12]/r['bank']
def linkpath(r):return area(r)/('v%03d.json'%r['view'])
def build(b):
    h=history(b);s=b['suite']; t0=time.monotonic()
    state={'date':'','shape':shape(h['docs'][0]['content'])}
    rows=[];chunks=[];n=0
    folder=area(b);folder.mkdir(parents=True,exist_ok=True)
    for v,snap in enumerate(h['snapshots']):
        r=dict(bank=b['bank'],view=v)
        assert snap['prefix']==digest(h['docs'][:snap['n']])
        for j in range(n,snap['n']):
            doc=h['docs'][j];block=[]
            assert doc['document_id']=='S%05d'%(j+1)
            for t,(date,who,body,orig) in enumerate(format_doc(s,doc,state),1):
                if not body.strip():continue
                pieces=list(split(body))
                assert ''.join(pieces)==body
                for p,x in enumerate(pieces):
                    line=len(rows)+1
                    parts=(line,j+1,t,p,date,who,clean_role(who),orig,x,nt(x))
                    rows.append(parts);block.append(parts)
            unit=folder/'files'/(doc['document_id']+'.json')
            save(unit,dict(date=doc['event_date'],source=doc['content'],lines=block))
            chunks.append(filehash(unit))
        n=snap['n']
        path=folder/('v%03d.sqlite'%v)
        if not path.exists():
            temp=path.with_suffix('.tmp-'+str(os.getpid()))
            db=sqlite3.connect(temp)
            db.executescript("""
            pragma journal_mode=off;
            create table passage(line integer primary key,f integer,t integer,p integer,dt text,who text,role text,ref text,body text,nt integer);
            create index ft on passage(f,t);
            create virtual table k using fts5(body,who,dt,ref,tokenize='porter unicode61 remove_diacritics 2');
            """)
            db.executemany('insert into passage values(?,?,?,?,?,?,?,?,?,?)',rows)
            db.execute('insert into k(rowid,body,who,dt,ref) select line,body,who,dt,ref from passage order by line')
            db.commit()
            assert db.execute("pragma quick_check").fetchone()[0]=='ok'
            db.close()
            os.chmod(temp,0o400)
            temp.replace(path)
        meta=dict(bank=b['bank'],n=n,view=v,prefix=snap['prefix'],source_files=chunks.copy(),rows=len(rows),
                  total=sum(z[-1] for z in rows),shape=state['shape'],table=digest(rows),db=filehash(path))
        save(linkpath(r),meta)
    return dict(bank=b['bank'],suite=s,secs=round(time.monotonic()-t0,3),rows=len(rows),n=n,tokens=meta['total'],views=len(h['snapshots']))
if __name__=='__main__':
    p=panel();log=[]
    dev={x['bank'] for x in p['items'] if x['split']=='dev'}
    for i,b in enumerate(sorted(p['banks'],key=lambda b:b['bank'] not in dev)):
        log.append(build(b))
        if (i+1)%20==0:print(stamp(),i+1,'built',sum(z['rows'] for z in log),'rows',flush=True)
    save(OUT/'index'/filehash(SRC/'library.py')[:12]/('perf-'+str(time.time_ns())+'.json'),log)
    print(len(log),sum(x['views'] for x in log),'prefixes',sum(x['rows'] for x in log),'rows',sum(x['tokens'] for x in log),'body tokens')
