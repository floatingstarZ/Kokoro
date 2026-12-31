"""Plot only the aggregate scores and measured costs already in the site's JSON."""
import json
from html import escape
from display import PAPERS, name

AXES={'total':'含判分 token / 问','inference':'推理 token / 问','p95':'推理 P95 · 秒','window':'最终记忆 token / 问'}
OUTCOMES={'core':'核心五套均分',**{k:x[0] for k,x in PAPERS.items()}}


def point(method,metric):
    c=method['costs']['all' if metric=='core' else metric]
    calls=[c[k].get('calls',0) for k in ('search','reader','judge')]
    assert sum(calls)==c['with_judge_calls']['sum']
    return dict(score=method['scores'][metric]*100,total=c['with_judge_totalTokens']['mean'],
                inference=c['answer_totalTokens']['mean'],p95=c['answer_wall']['p95'],
                window=c['memory']['mean'],calls=calls,n=c['cases'])


def panel(t):
    choices={}
    for k in t['groups']['main']:
        m=t['methods'][k]
        if 'costs' not in m:
            continue
        kind='spec' if k=='Spec' else 'fixed' if k in ('F8','P8','FlexF','W2','GF2','OF8') else 'agent'
        choices[k]=dict(label=name(k),kind=kind,values={key:point(m,key) for key in OUTCOMES})
    if 'F8' not in choices or 'Lite8' not in choices:return ''
    def picker(attr,title,items):
        rows=''.join(f'<option value="{escape(k)}">{escape(label)}</option>' for k,label in items.items())
        return f'<label>{title}<select data-fs-{attr} aria-label="{title}">{rows}</select></label>'
    methods={k:k+' · '+v['label'] for k,v in choices.items()}
    raw=escape(json.dumps(choices,ensure_ascii=False,separators=(',',':'),allow_nan=False),quote=True)
    return f'''<section class="fsBox fsPlot" id="fsPlot-{t['split']}" data-fs-plot="{raw}">
<div class="fsBar"><h2>效果与成本</h2><div class="fsAxes">
{picker('score-axis','得分',OUTCOMES)}{picker('cost-axis','成本',AXES)}</div></div>
<div class="fsPlotGrid"><div class="fsPlotLeft">
<div class="fsLegend"><span>■ 程序检索</span><span>● 模型参与检索</span><span>▲ 逐套特化</span></div>
<svg data-fs-scatter role="group" aria-label="各检索方案的成本与得分，可用方法列表选择重合点"></svg></div>
<div class="fsPlotDetail">{picker('dot-picker','方法',methods)}
<div aria-live="polite" aria-atomic="true" data-fs-dot-detail></div>
</div></div>
<p class="fsSub"><span data-fs-plot-scope></span> 横轴向右成本增加，纵轴向上得分提高，坐标按范围缩放。点重合时可用方法列表。P95 只计检索与作答的串行模型耗时。失败未返回的用量未知，技术缺失按原约定计零。只展示有完整分阶段账本的本地文件方案。</p></section>'''
