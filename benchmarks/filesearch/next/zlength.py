"""Descriptive check of token-length confounding on matched Reader inputs. No pooled score."""
from collections import defaultdict
from statistics import fmean

from ledger2 import CORE, V, digest, entry, read, save
from library import nt


def describe(items):
    n=len(items)
    win=sum(a>b for a,b,*_ in items)
    loss=sum(a<b for a,b,*_ in items)
    out=dict(n=n,win=win,tie=n-win-loss,loss=loss)
    if n:
        out.update(pp=100*fmean(a-b for a,b,*_ in items),file=fmean(z[2] for z in items),
                    public=fmean(z[3] for z in items),histories=len(set(z[-1] for z in items)))
    return out


def main():
    a,b=entry('ZFiles','W2std'),entry('ZArchive','HReplay')
    result=read(V/'proof/rollup/Z200.json')
    assert result['closed']==read(V/'proof/z-complete.json') and result['prompts']['empty']==0
    values=defaultdict(list)
    for key,x in b['rows'].items():
        y=a['rows'][key]
        assert all(x[k]==y[k] for k in ('bank','suite','id'))
        s=x['suite']
        assert s!='replay'
        counts=[]
        for arm in (a,b):
            delivered=read(arm['folder']/'evidence'/(key+'.json'))
            assert digest(delivered)==arm['answers'][key]['context']
            counts.append(nt(delivered['body']))
            assert counts[-1]==arm['answers'][key]['memory']
        values[s].append((y['score'],x['score'],*counts,x['bank']))
    groups={}
    for s in CORE:
        if s=='replay':
            continue
        items=values[s]
        info=result['suites'][s]
        full=describe(items)
        assert full['n']==info['n']==40
        assert abs(full['pp']-info['pair']['pp'])<1e-8
        for k,p in [('file','file'),('archive','public')]:
            assert abs(full[p]-info['reader'][k]['memory'])<1e-8
        groups[s]=dict(overall=full,shorter=describe([x for x in items if x[2]<=x[3]]),
                       longer=describe([x for x in items if x[2]>x[3]]))
        print('paired, file no longer / longer',s,[(x['n'],round(x.get('pp',0),3))
             for x in [groups[s]['shorter'],groups[s]['longer']]])
    save(V/'proof/rollup/z-length.json',dict(source=digest(result),groups=groups))


if __name__=='__main__':
    assert __debug__
    main()
