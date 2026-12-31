"""Expand a short set of hits into readable episodes, with explicit file and civil-day boundaries."""
from collections import defaultdict
from datetime import timedelta
from citations import date_info
from evidence import Selection, bucket_order, compact, mix, nt
from retrieve import terms
from directio import checked
from fsdata import digest
LIMIT=22000

def neighbors(rows,anchors,question,queries):
    dates={d:date_info(d) if d else None for d in {z['dt'] for z in rows.values()}}
    days=defaultdict(list)
    for i,z in rows.items():
        if dates[z['dt']]:days[dates[z['dt']]].append(i)
    # Match user words first. Expanded query words only break ties and find follow-ups.
    primary=set(terms(question,48))
    secondary=set(t for phrase in queries for t in terms(phrase,24))-primary
    relevance={}
    def best(candidates):
        for i in candidates:
            if i not in relevance:
                words=set(terms(rows[i]['body'],180))
                relevance[i]=3*len(words&primary)+len(words&secondary)
        return sorted(candidates,key=lambda i:(-relevance[i],i))
    chosen=list(dict.fromkeys(dates[rows[i]['dt']] for i in anchors if dates[rows[i]['dt']]))[:8]
    queues=[]
    for d in chosen:
        for delta in (0,-1,1,-2,2):
            block=days.get(d+timedelta(days=delta),[])
            linked=best(block)
            if linked:
                queues.append([i for i in linked if relevance[i]>0][:12])
    related=mix(*queues) if queues else []
    # Adjacent dates can carry preparations, cancellation, confirmation or outcomes
    # without repeating the original names. Read a few around the strongest hits.
    episodes=Selection(rows,LIMIT)
    adjacent=list(episodes.neighbors(anchors,10,True))
    local=list(episodes.neighbors(related[:32],3,True))
    temporal=[]
    for d in chosen[:3]:
        temporal += [best(days.get(d+timedelta(days=offset),[]))[:40] for offset in (0,-1,1)]
    return dict(anchors=anchors,days=[d.isoformat() for d in chosen],adjacent=adjacent,
                related=related,local=local,calendar=mix(*temporal) if temporal else [])

def extend(row,ctx):
    from retrieve import connect,table
    db,m=connect(row)
    try:
        rows=table(db);tr=ctx['trace']
        baseline=tr['ids']
        stars=set(tr['anchors'])
        seeds=list(dict.fromkeys([i for i in tr['selection_rank'] if i in stars]+list(baseline)))[:18]
        terms_used=tr['expand'].get('action',{}).get('queries','').split('|')
        paths=neighbors(rows,seeds,row['q']['retrieval'],terms_used)
        # Keep every original passage, even in densely formatted tiny-message archives.
        supplement=mix(paths['adjacent'],paths['related'],paths['local'],paths['calendar'],tr['selection_rank'])
        pack=Selection(rows,LIMIT)
        pack.ids=set(baseline)
        pack.cost=nt(ctx['body'])
        pack.take(supplement)
        _,ids=pack.render(stars|set(baseline),bucket_order(rows))
        assert set(baseline)<=set(ids)
        src,files=checked(row,m,rows,ids)
        body=compact(src,ids,stars)
        assert body==compact(rows,ids,stars) and 0<nt(body)<=LIMIT
        tr['episode']=dict(prior=baseline,channels=paths,prior_hash=digest(ctx['body']))
        tr.update(ids=ids,file_reads=files,point_sha=digest(files),cap=LIMIT)
        ctx['body']=body
        return ctx
    finally:db.close()
