"""Descriptive external references. Never compute a leaderboard rank across protocols."""
from statistics import fmean
from board_view import a,percent
from display import PAPERS
from fsdata import CORE, OUT, read, digest, filehash
from external_meme import MANIFEST


def external_data():
    pub={}
    ids={}
    for part in ('test','all','confirm'):
        file=OUT/'public'/(part+'.json')
        data=read(file)
        ids[part]=filehash(file)
        assert digest(data['rows'])==data['digest']
        pub[part]=data['report']['scores']
        if part=='all':
            pub['official']={k:record['full'] for k,record in data['summary'].items()}
            assert set(CORE)==pub['official'].keys()
            pub['official']['core']=fmean(pub['official'].values())
            pub['n']={k:record['N'] for k,record in data['summary'].items()}
            pub['n']['core']=sum(pub['n'].values())
            assert pub['n']['core']==5032
    z=read(OUT/'analysis'/'external-meme-griff.json')
    assert z['manifest']==MANIFEST and digest(z['rows'])==z['digest']
    g=z['rows']['armB_governed_full']
    assert sum(g['no_prior_pass'].values())==19 and g['after']==694
    ids['griff']=z['digest']
    return dict(source_hashes=ids,public=pub,griff=g)


def reference_card(data):
    if not data:
        return ''
    pub=data['public'];g=data['griff']
    body=''
    for k in (*CORE,'core'):
        cols=''.join(f'<td>{percent(pub[s][k])}</td>' for s in ('official','all','test','confirm'))
        label=PAPERS[k][0] if k!='core' else '五套等权'
        body+=f'<tr><th>{label}</th><td>{pub["n"][k]:,}</td>{cols}</tr>'
    amb=a('https://benchmarks.hindsight.ai/benchmarks','Hindsight AMB')
    src=a('https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs','原始记录')
    trinity=a('https://usetrinity.ai/blog/trinity-on-meme','Trinity')
    griff=a('https://www.griffhq.com/benchmarks','GRIFFai')
    context=a('https://www.contextstream.io/benchmarks','ContextStream')
    mos=a('https://arxiv.org/pdf/2612.04831#page=6','LongMemOS 表 4')
    return f'''<details class="fsBox"><summary>公开成绩能直接比较吗？</summary>
<p>按同一批题过滤 {amb} 的{src}。Gemini 3.1 Pro Preview 作答，模型判分用 Gemini 2.5 Flash-Lite。原模型回答保持不变，换题后均分也会变。原生 Hindsight、Codex 回放和原作者公开成绩分开统计。</p>
<div class="fsX" tabindex="0" role="region" aria-label="Hindsight 公开结果的样本敏感性">
<table><thead><tr><th>公开记录</th><th>全集问题数</th><th>原始全集</th><th>Mini900 同题</th><th>留出同题</th><th>追加同题</th></tr></thead>
<tbody>{body}</tbody></table></div>
<p class="fsSub">等权为本项目复算。上述四列各有 5,032、700、551、200 个核心问题。最后两项扩展没有沿用这个总分。</p>
<div class="fsCards"><div><h3>同一任务，题量不同</h3>
<p>{context} 报 LongMemEval-S 全集 484/500，排除调整题后为 239/249，使用 Claude Opus 5.5 和 GPT-4o。LoCoMo 自报 1,474/1,540。</p>
<p>MEME 的 {trinity} 报六类等权 81.1，694 问合计 554 次通过，按题平均为 79.8。它使用 GPT-6-Luna extra-high 和 GPT-4o。本机 v1.1 全集是 684 道后测，Mini900 中只有 84 道。</p></div>
<div><h3>同一批答案，汇总规则不同</h3>
<p>已逐条校验 {griff} 公开的 7,048 份判分。无填充的 governed_full 有 19 道后测答对、前测答错。沿用原判断，六类等权从 {percent(g['after_macro'])} 变为加前测条件后的 {percent(g['paired_macro'])}。不能将这次敏感性分析视为复现了其服务。</p>
<p>{mos} 对 MemoryAgentBench 的 2,071 题按题平均为 75.92，分任务且按 ReDial@5 汇总为 63.64。后者更接近这里的计法。本地每个来源只抽四问。</p></div></div>
<p class="fsSub">这些参照的模型、题集或判分协议有差异。上表与案例均未参与冻结后的方法选择。</p></details>'''
