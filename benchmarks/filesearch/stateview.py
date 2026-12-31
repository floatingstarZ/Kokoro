"""Evidence lens for histories with explicit dependencies and changes."""
from stategraph import graph,graph_view,exact_quote,VERBATIM,RULE,IF,REMOVE
from openfiles import contiguous
from evidence import *
MULTI=re.compile(r'\b(list|all|everything|history|earliest|latest|over time|previous|old|before)\b',re.I)
def applies(rows):
    root=0;changes=0
    for r in rows.values():
        if r['role']!='user':continue
        x=r['body'];root+=bool(RULE.search(x));changes+=bool(re.search(r'\bif\b.*\b(change[sd]?|switch|move[sd]?|replace|updates?|stop|start|no longer|new|will|would)\b',x,re.I))
    return root>=2 and changes>=2 and any(re.search(r'(?im)^(?:if|when|once|upon) .{2,124}(?:,|then).{1,140}\b(?:will|would|must|should|shall|instead|become|switch|use)\b', r['body']) for r in rows.values() if r['role']=='user')
def lens(row,rows,tr,live,enabled=True):
    keys,state,manifest=graph(row,rows,live) if enabled else ([],{}, {})
    tr['build']=keys
    if manifest:tr['revision']=digest(manifest)
    q=row['q']['retrieval'];quote=exact_quote(rows,q,tr['ranking'])
    multi=bool(MULTI.search(q))
    p=Selection(rows,13800)
    users=[i for i,x in rows.items() if x['role']=='user']
    mark=set(tr['ranking'][:8])
    if quote:
        p.take(contiguous(rows,quote[:3]));mark=set(quote[:3])
    else:
        p.take([i for i in users if rows[i]['nt']<=210 and rows[i]['p']==0])
        p.take([i for i in tr['ranking'] if i in users][:20])
    raw,ids=p.render(mark,bucket_order(rows))
    if state and not quote:
        annotated,source=graph_view(rows,state,q)
        # Suppress directly revoked records and earlier explicit values in the view provided to the answering model.
        suppress={line for x in manifest['edges'].values() if x['removed'] for line in (x['original'],x['promise'],x['removed'],x['changed']) if line}
        if suppress:
            ids=[i for i in ids if i not in suppress];tr['suppressed']=sorted(suppress)
            raw=compact(rows,ids,mark)
        # Preserve separate historical observations for an explicit chronology; current fields take priority for state queries.
        raw='Quoted historical observations (older values can be obsolete):\n'+raw+'\n\n'+annotated
        ids=sorted(set(ids)|source)
    tr['ids']=ids
    tr['lens']='literal' if quote else 'conditional' if state else 'user'
    tr['cap']=20000
    assert ids and nt(raw)<=tr['cap']
    return raw
