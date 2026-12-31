"""Same official AMB task prompt and output schema for all arms. No method or corpus-specific guidance."""
from fsdata import *
from reader import prompt
from retrieve import nt
from zpanel import DEST
from paircheck import check_projection,MARKER,FLAGS
import wide2
MODES=('wide','archive')
def archived(r):
    folder=DEST/'archive';k=ident(r)
    seal=read(folder/'seal.json');ex=seal['records'][k]
    f=folder/'input'/(k+'.json')
    assert filehash(f)==ex['sealed']
    q=r['q'];text=check_projection(read(f),qid=q['id'],query_sha=sha(q['query'].encode()),clean_sha=ex['body'])
    trace=dict(origin='public AMB retrieval only',scope='upstream timeline not independently certified',
               reference=digest(seal),input=ex['sealed'],calls=[],preview=0,ids=[])
    return dict(body=text,trace=trace)
def render(r,view):
    template,schema=prompt(r,MARKER,'standard')
    text=view['body']
    msg,schema2=prompt(r,text,'standard')
    assert MARKER not in text and template.count(MARKER)==1
    assert msg==template.replace(MARKER,text) and schema2==schema
    assert not FLAGS.search(msg),'review before delivery'
    assert not text or msg.count(text)==1
    view['trace']['outside']=digest([template,schema])
    return view,msg,schema
def prepare(row,mode,live):
    assert mode in MODES
    info=archived(row) if mode=='archive' else wide2.select_view(row,'fixed',False)
    return render(row,info)
