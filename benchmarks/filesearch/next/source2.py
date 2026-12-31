"""Reconstruct annotated utterances, exact supplied context, and answer transitions separately."""
from collections import Counter,defaultdict
from contextlib import closing
import re
import sys

from attribution import frame
from evidence import compact
from ledger2 import V,SRC,read,save,entry,digest,ident,filehash
from life_evidence import map_book,source,SHA
from protocol import bindings,rows_for
from retrieve import connect,table
import support

BASES = (('Ask','Index'),('Flex','FlexF'),('Ask','W2'))
ARMS = ('W2','Index','Ask','FlexF','Flex')
SERIES = ('long','locomo','life')


def material(row):
    if row['suite']=='life':
        rows, resolution, checks = map_book(row,row['q']['user'])
        return rows,resolution
    db,meta = connect(row)
    with closing(db):
        rows = table(db)
        assert len(rows)==meta['rows']
    return rows,None


def targets(item,resolve):
    s,q = item['suite'],item['q']
    if s!='life':
        groups,missing = support.labels(s,q['id'],item['bank'],item['view'],item['prefix'],item['n'],q['query'])
        return [[group] for group in groups],len(missing)
    who,idx = q['id'].rsplit('_q',1)
    assert q['user']==who
    truth = source()[who]['qa'][int(idx)]
    assert truth['question'].strip()==q['query'].strip()
    labels = list(dict.fromkeys(truth['evidence'] or []))
    groups = [resolve(k)[1] for k in labels]
    return [v for v in groups if v],sum(not v for v in groups)


def packet(arm,row,records,groups):
    k = ident(row)
    ctx = read(arm['folder']/'evidence'/(k+'.json'))
    info = frame(arm,k)
    assert ctx['prefix']==row['prefix']
    ids = ctx['trace']['ids']
    present = set(ids)
    assert len(ids)==len(present)
    stars = {int(i) for i in re.findall(r'^\*@(\d+) ',ctx['body'],flags=re.MULTILINE)}
    assert compact(records,ids,stars)==ctx['body']
    marked = [[set(group)<=present for group in target] for target in groups]
    score = arm['rows'][k]['score']
    assert score in (0,1)
    return dict(all=all(all(t) for t in marked),relaxed=all(any(t) for t in marked),
                hit=sum(sum(v) for v in marked),target=sum(len(v) for v in marked),
                score=int(score),visible=len(ids),frame=info)


def record(counts,a,b,control):
    if control:
        assert a['frame']['template']==b['frame']['template'] and not b['frame']['calls']
    same = a['frame']['body']==b['frame']['body']
    delta = a['score']-b['score']
    code = ('both' if b['all'] else 'added') if a['all'] else ('lost' if b['all'] else 'neither')
    if same:
        assert a['all']==b['all']
    for group in ('all',code):
        counts[group].update(n=1,win=int(delta>0),tie=int(delta==0),loss=int(delta<0),
                             called=int(a['frame']['calls']>0),body_same=int(same))


def audit(name):
    assert name in ('K100','Y528')
    arms = {a:entry(name,a) for a in ARMS}
    split = arms['W2']['split']
    data = rows_for(split)
    bucket = defaultdict(list)
    summary = {}
    evidence = {}
    changes = defaultdict(lambda:defaultdict(lambda:defaultdict(Counter)))
    for r in data:
        if r['suite'] in SERIES:
            bucket[r['suite'],r['bank'],r['prefix'],r['view']].append(r)
    with bindings(split,data):
        for (suite,*_),subset in sorted(bucket.items()):
            docs,resolve = material(subset[0])
            panel = summary.setdefault(suite,dict(total=Counter(),methods=defaultdict(Counter)))
            for r in subset:
                k = ident(r)
                refs,missing = targets(r,resolve)
                label = 'unresolved' if missing else 'mapped' if refs else 'unannotated'
                panel['total'].update(['n',label])
                each = evidence[k] = dict(status=label,missing=missing,refs=refs,by={})
                if label!='mapped':
                    continue
                for arm,item in arms.items():
                    z = each['by'][arm] = packet(item,r,docs,refs)
                    panel['methods'][arm].update(n=1,all=int(z['all']),relaxed=int(z['relaxed']),
                        full_wrong=int(z['all'] and not z['score']),partial_right=int(not z['all'] and z['score']),
                        absent=int(not z['hit']),correct=z['score'])
                for a,b in BASES:
                    control = b!='W2'
                    for group in (suite,'combined'):
                        record(changes[a+'-'+b][group],each['by'][a],each['by'][b],control)
    n = {'K100':20,'Y528':80}[name]
    assert len(evidence)==n*3 and all(v['total']['n']==n for v in summary.values())
    for a,b in BASES:
        t = changes[a+'-'+b]['combined']
        assert t['all']['n']==sum(z['total']['mapped'] for z in summary.values())
        for s in SERIES:
            v = changes[a+'-'+b][s]
            assert v['all']['n']==summary[s]['total']['mapped']
            assert v['added']['n']-v['lost']['n']==summary[s]['methods'][a]['all']-summary[s]['methods'][b]['all']
    report = dict(summary=summary,transitions=changes,digest=digest(evidence),
                  design=filehash(SRC/'next/SUPPORT.md'),script=filehash(SRC/'next/source2.py'),
                  sources={**{k:filehash(p) for k,p in support.PATHS.items()},'life':SHA})
    save(V/'proof'/('source-'+name+'.json'),dict(rows=evidence,report=report))
    for s,v in sorted(summary.items()):
        print(name,s,dict(v['total']),{a:stats['all'] for a,stats in v['methods'].items()})
    for key,tr in changes.items():
        print(key,{g:(v['win'],v['tie'],v['loss']) for g,v in tr['combined'].items()})


if __name__=='__main__':
    assert __debug__
    audit(sys.argv[1])
