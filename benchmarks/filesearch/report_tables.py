"""Generate the Markdown tables from the same signed-off aggregate as the local dashboard."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
HOME=ROOT/'.kokoro/shared/workspace/memory-research/fs900/reports'
ORDER=('Lite8','F8','P8','Q8','AM8','RM8','Gate8','Scout8','W2','GF2','FlexF','Flex','Spec','OLite8','OF8','OFlex')
DEV=('A8','R8','F8','P8','Q8','AM8','RM8','Lite8','FlexF','Flex','W2','Spec','Archive')
PAIRS=('Lite8~F8','Lite8~FlexF','Q8~P8','Flex~FlexF','Spec~FlexF','AM8~RM8',
       'Gate8~Lite8','Scout8~Lite8','Lite8~OLite8','Flex~OFlex','AM8~W2','W2~FlexF')
HEAD='<!-- begin aggregate tables -->'
TAIL='<!-- end aggregate tables -->'


def table(columns,rows):
    def cells(row):
        assert len(columns)==len(row)
        return '|'+'|'.join(row)+'|'
    return '\n'.join([cells(columns),cells(['---']+['---:']*(len(columns)-1)),*map(cells,rows)])


def score_table(book,sp):
    names=DEV if sp=='dev' else ORDER
    raw=book[sp]['methods']
    assert set(names)<=set(raw),set(names)-set(raw)
    cols=['方案','核心','Long','LoCoMo','Persona','BEAM','Life','MEME','MAB','总 token/问','P95 秒','搜 / 答 / 判']
    rows=[]
    for name in names:
        obj=raw[name]
        c=obj['costs']['all']
        stages=[c[x].get('calls',0) for x in ('search','reader','judge')]
        assert sum(stages)==c['with_judge_calls']['sum']
        scores=[f"{100*obj['scores'][x]:.2f}" for x in ('core','long','locomo','replay','beam','life','meme','mab')]
        rows.append([name,*scores,f"{c['with_judge_totalTokens']['mean']:,.0f}",f"{c['answer_wall']['p95']:.3f}",' / '.join(map(str,stages))])
    return table(cols,rows)


def pairs(book):
    def details(sp,pair):
        row=book[sp]['pairs'][pair]['core']
        lo,hi=row['ci']
        assert row['win']+row['tie']+row['loss']==row['n']
        return [f"{100*row['delta']:+.2f} [{100*lo:+.2f}, {100*hi:+.2f}]",f"{row['win']} / {row['tie']} / {row['loss']}"]
    return table(['前者减后者','留出差及 95% 区间','胜 / 平 / 负','追加差及 95% 区间','胜 / 平 / 负'],
        [[k.replace('~',' − '),*details('test',k),*details('confirm',k)] for k in PAIRS])


def generate(doc):
    d=doc['tables']
    assert sha256(json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()==doc['hash']
    assert doc['inputs']['usage']['complete'] and not doc['recipe'].get('preview')
    return '\n\n'.join((HEAD,'### 同题配对',
        '单位是核心五套等权分差的百分点。胜平负按问题数统计，BEAM 的部分得分也按高低计一题。最后两行是看过留出 W2 后增列的探索比较。',
        pairs(d),'### 留出 711 问',score_table(d,'test'),'### 追加 300 问',score_table(d,'confirm'),
        '### Mini900 全部题目，含已调试的 189 问',score_table(d,'all'),
        '### 开发 189 问，仅列决策相关变体',score_table(d,'dev'),
        '表格数据摘要为 `'+doc['hash']+'`。',TAIL))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    parser.add_argument('--check',action='store_true')
    a=parser.parse_args()
    doc=json.loads((HOME/a.tag/'Notes'/('FileSearch-'+a.tag+'.json')).read_bytes())
    assert doc['recipe']['tag']==a.tag
    text=generate(doc)
    if a.check:
        s=(HERE/'REPORT.md').read_text()
        assert s.count(HEAD)==s.count(TAIL)==1 and text in s
        print('Verified Markdown tables',a.tag,doc['hash'])
    else:print(text)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run without optimization')
    main()
