"""Post-score paired diagnostic on existing LongMemEval and LoCoMo receipts. Read-only.

Adding or dropping all annotator references is a proxy for exposure, not a causal test
of understanding. Do not use these rows to select models or edit the frozen run.
"""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import argparse

from fsdata import read, digest
from compare import sealed
from grade import read_answers
from trial import outputs

PAIRS=(('AM8','RM8'),('W2','AM8'),('Lite8','F8'))
CATEGORIES=('both','gained','lost','neither','unknown')
TITLES=('两边都齐','前者补齐','前者缺失','两边都缺','标签不足')


@lru_cache(maxsize=None)
def method(arm,split):
    root=outputs(arm,split)
    q=read(root/'support.json')
    assert q['digest']==digest(q['rows'])
    grades=sealed(root/'scores.json')
    answers,_=read_answers(root)
    assert read(root/'scores.json')['answers']==digest(answers)
    records={}
    for k,m in q['rows'].items():
        assert k.startswith(('long__','locomo__'))
        answer=answers[k]
        score=int(grades[k]['score'])
        assert score in (0,1) and score==grades[k]['score']
        raw=read(root/'evidence'/(k+'.json'))
        assert answer['context']==digest(raw)
        tr=raw['trace']
        ids=tr['ids']
        assert len(ids)==len(set(ids)) and tr['calls']==answer['calls']
        record=dict(score=score,annotations=m['kind'],prefix=answer['prefix'],calls=tr['calls'],
                    direct=tr.get('open',{}).get('selected',[]),reader=answer['key'],
                    visible=ids,body=digest(raw['body']),all=None)
        if m['kind']=='mapped':
            marked={i for g in m['refs'] for i in g}
            assert marked and len(marked)==m['visible']['total']
            hit=marked.intersection(ids)
            assert len(hit)==m['visible']['seen'] and score==m['score']
            complete=hit==marked
            assert complete==(m['visible']['kind']=='all')
            record.update(refs=sorted(marked),all=complete,hits=sorted(hit))
        else:assert m['kind'] in ('unannotated','unresolved')
        records[k]=record
    assert len(records)=={'test':222,'confirm':80}[split]
    return records


def compare(sp,a,b):
    left,right=method(a,sp),method(b,sp)
    assert set(left)==set(right)
    rows={}
    for k,x in left.items():
        y=right[k]
        for field in ('annotations','prefix','refs'):
            assert x.get(field)==y.get(field),k
        if (a,b)==('AM8','RM8'):
            assert x['calls']==y['calls'] and x['direct']==y['direct']
        if x['body']==y['body'] and (a,b)!=('W2','AM8'):
            assert x['reader']==y['reader'] and x['score']==y['score']
        cat=('unknown' if x['all'] is None else 'both' if x['all'] and y['all']
             else 'gained' if x['all'] else 'lost' if y['all'] else 'neither')
        inc=set(x.get('hits',[]))-set(y.get('hits',[]))
        rows[k]=dict(group=cat,change=x['score']-y['score'],added=sorted(inc),
                     directly_selected=sorted(set(x['direct'])&inc),
                     same_text=x['body']==y['body'],same_request=x['reader']==y['reader'])
    return rows


def tabulate():
    sections=['<!-- begin address review -->','',
              '|样本与比较|'+'|'.join(TITLES)+'|合计|',
              '|---|'+'---:|'*(len(TITLES)+1)]
    traces={}
    for sp,label in (('test','留出'),('confirm','追加')):
        for a,b in PAIRS:
            rows=compare(sp,a,b)
            traces['/'.join((sp,a,b))]=rows
            fields=[]
            for cat in (*CATEGORIES,None):
                c=Counter(v['change'] for v in rows.values() if not cat or v['group']==cat)
                fields.append(f'{sum(c.values())} ({c[1]}/{c[-1]})')
            sections.append('|'+label+' '+a+' − '+b+'|'+'|'.join(fields)+'|')
    return '\n'.join([*sections,'','逐题配对摘要为 `'+digest(traces)+'`。','<!-- end address review -->']),traces


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--show-changes',action='store_true',help='Print IDs only in the local console.')
    opt=parser.parse_args()
    text,rows=tabulate()
    if opt.check:
        assert text in Path(__file__).with_name('REPORT.md').read_text()
        print('Verified paired evidence',digest(rows))
    else:print(text)
    if opt.show_changes:
        for group,records in rows.items():
            for k,r in records.items():
                if r['change'] and r['group'] in ('gained','lost'):
                    print(group,k,r['group'],r['change'],r['added'],r['directly_selected'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run without optimization')
    main()
