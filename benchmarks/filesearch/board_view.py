"""Small server-independent HTML fragments. Scores, intervals and sample sizes always come from ledgers."""
from html import escape as h
from statistics import fmean
from display import PAPERS,LINKS,SPLITS,name,desc
from results import CORE,SEVEN,PREVIOUS

def a(url,text):
    return f'<a target="_blank" rel="noopener" href="{h(url,quote=True)}">{h(text)}</a>'

def percent(x):
    return '—' if x is None else f'{100*x:.2f}'

def delta(x):
    if x is None:return '—'
    return f'{x*100:+.2f}'.replace('-','−') if abs(x)>.00005 else '0.00'

def interval(bounds):
    return '未估计' if not bounds else '［'+', '.join(map(delta,bounds))+'］'

def color(x):
    return 'fsPos' if x>0.00005 else 'fsNeg' if x<-.00005 else ''

def combined_head(rows):
    return {s:max((m['submitted'].get(s,0) for m in rows),default=0) for s in SEVEN}

def id_cell(n,v,index):
    if n in LINKS:
        date,url=LINKS[n];stamp=a(url,date+' ↗')
    elif n in PREVIOUS:stamp='Mini700 · 2026.12'
    else:stamp=f'<a href="#fs-method-{h(n)}">{h(n)} · 2026.12</a>'
    if v.get('invalids'):
        stamp+=f' · 无效 {v["invalids"]} 题'
    return f'<th scope="row"><span>{h(name(n))}</span><small>{stamp}</small></th>'

def matrix(t,names,primary,group):
    rows=[t['methods'][k] for k in names if k in t['methods']]
    if not rows:return ''
    count=combined_head(rows)
    columns=[s for s in SEVEN if count[s]]
    out=['<div class="fsX" tabindex="0" role="region" aria-label="'+h(group)+'"><table class="fsMatrix"><thead><tr><th scope="col">方法与来源</th><th scope="col" class="fsCore">五套均分<small>等权 · 0–100</small></th>']
    for s in columns:
        title,date,ref=PAPERS[s]
        descn=title.replace('MemoryAgentBench','MemoryAgent<br>Bench').replace('PersonaMem 32K','PersonaMem<br>32K')
        link=a('https://arxiv.org/abs/'+ref,'20'+date+' ↗')
        out.append(f'<th scope="col" data-fs-suite="{s}">{descn}<small>n={count[s]} · {link}</small></th>')
    out.append('</tr></thead><tbody>')
    for i,v in enumerate(rows):
        key=v['name']
        out.append(f'<tr class="{"fsMark" if key==primary else ""}" data-fs-method="{h(key)}">'+id_cell(key,v,i))
        for s in ('core',*columns):
            score=v['scores'].get(s)
            content=percent(score)
            style='fsCore' if s=='core' else ''
            if score is None:style+=' fsNA'
            title='未运行或不含这项' if score is None else f"{name(key)} · {v['denominators'].get(s, sum(v['denominators'].get(j,0) for j in CORE))} 道计分题 · {score*100:.5f}"
            out.append(f'<td class="{style}" title="{h(title,quote=True)}">{content}</td>')
        out.append('</tr>')
    return ''.join(out)+'</tbody></table></div>'

def match_table(item):
    rr=[]
    ids=['core',*[v for v in SEVEN if v in item]]
    scale=max([.10]+[abs(x) for s in ids for x in (item[s].get('ci') or [item[s]['delta']])])
    for s in ids:
        d=item[s];z=d['delta']
        n=d['n'];txt='五套等权' if s=='core' else PAPERS[s][0]
        start=50+min(0,z/scale*47);width=abs(z)/scale*47
        bar=f'<span class="fsGauge"><i style="left:{start:.3f}%;width:{width:.3f}%"></i></span>'
        counted=f"{d['win']} / {d['tie']} / {d['loss']}"
        if s=='mab':count=f"{d['sources']} 来源"
        else:count=f"{d['clusters']} 份"
        ci=interval(d.get('ci'))
        if s=='meme' and d.get('valid') is not None:ci+=f"<small>{d['valid']:,} 次有效</small>"
        rr.append(f'<tr class="{color(z)}"><th scope="row">{h(txt)}</th><td class="fsChart">{bar}</td><td class="fsD">{delta(z)}</td><td>{ci}</td><td>{counted}</td><td>{n}</td><td>{count}</td></tr>')
    return '<div class="fsX" tabindex="0" role="region" aria-label="配对比较"><table class="fsDelta"><thead><tr><th>指标</th><th>右侧为正</th><th>分差</th><th>95% 配对区间</th><th>胜 / 平 / 负</th><th>计分题</th><th>历史</th></tr></thead><tbody>'+''.join(rr)+'</tbody></table></div>'

def compared(t,specs):
    choices=[];blocks=[]
    for left,right in specs:
        k=left+'~'+right
        if k not in t['pairs'] or 'core' not in t['pairs'][k]:continue
        diff=t['pairs'][k]
        opts=h(name(left)+' 减 '+name(right))
        hidden=' hidden' if choices else ''
        choices.append(f'<option value="{k}">{opts}</option>')
        note=''
        if 'life' in diff['core'].get('drop_one',{}):
            z=diff['core']['drop_one']['life']
            note=f'去掉 LifeBench，其余四项等权差为 {delta(z)} 分。'
        if right=='native' or left=='native':
            note+='原生对照的建库、记忆长度和模型调用量不同。原提示组用于控制作答模板。'
        if right in PREVIOUS:note+='旧 Mini700 有输入截止和证据格式差异。'
        if 'meme' in diff:note+='MEME 仅保留六类任务都有样本的重抽。'
        blocks.append(f'<div data-fs-compare="{k}"{hidden}>'+match_table(diff)+f'<p class="fsSub">{note}</p></div>')
    if not choices:return ''
    return '''<section class="fsBox"><div class="fsBar"><h2>同题分差</h2><label>比较 <select data-fs-compare-picker aria-label="选择配对比较">'''+''.join(choices)+'''</select></label></div>'''+''.join(blocks)+'''<p class="fsSub">每套按历史分组，成对重抽 20,000 次，再等权合并五套。区间描述本样本的变动，不包含重复调用或裁判波动。不同历史数量很少时须谨慎。每道题比较实得分，包括 BEAM 的部分得分。</p></section>'''

def cost_table(t,order):
    lines=[]
    for n in order:
        if n not in t['methods']:continue
        m=t['methods'][n];v=m.get('costs',{}).get('all')
        if not v:continue
        enc=v['memory']['mean'];sr=v['search'].get('calls',0);total=v['answer_totalTokens']['mean']
        duration=v['answer_wall'];judge=v['judge'].get('calls',0)
        lines.append(f'''<tr><th>{h(name(n))}</th><td>{v['cases']}</td><td>{v["answer_calls"]["mean"]:.2f}<small>搜索 {sr:,} · 读 {v["reader"].get("calls",0):,}</small></td><td>{enc:,.0f}</td><td>{total:,.0f}</td><td>{v["with_judge_totalTokens"]["mean"]:,.0f}</td><td>{duration['mean']:.1f}</td><td>{duration['p50']:.1f} / {duration['p95']:.1f}</td><td>{judge:,}</td></tr>''')
    if not lines:return ''
    return f'''<section class="fsBox" id="fsCost-{t['split']}"><div class="fsBar"><h2>检索与作答成本</h2><span>同一方法独立运行的用量</span></div>
<div class="fsX" tabindex="0" role="region" aria-label="各方法的用量"><table><thead><tr><th>方法</th><th>查询</th><th>推理调用 / 问</th><th>最终记忆 / 问</th><th>推理 token / 问</th><th>含裁判 token / 问</th><th>均时 · 秒</th><th>中位 / P95 · 秒</th><th>裁判调用</th></tr></thead><tbody>'''+''.join(lines)+'''</tbody></table></div>
<p class="fsSub">推理调用为搜索与作答合计，灰字为各阶段总次数。最终记忆按 cl100k_base 统计给 Reader 的原文与地址。推理 token 包括搜索、预览和回答的全部已记录输入输出，含缓存输入。耗时为单题串行模型调用秒数之和，含重试，未计队列、文件 I/O 和独立裁判。复用同一报文时仍计入每个方法的独立成本。</p></section>'''

def support_table(t,order):
    lines=[]
    for n in order:
        if n not in t['methods']:continue
        for s,z in t['methods'][n].get('support',{}).items():
            if not z.get('mapped'):continue
            def value(field):
                hits=z.get(field+'_all',0);n=z.get(field+'_n',0)
                return f'{hits} / {n}' if n else '—'
            lines.append(f'''<tr><th>{h(name(n))}</th><td>{PAPERS[s][0]}</td><td>{z['mapped']} / {z['total']}</td><td>{value('rank10')}</td><td>{value('preview')}</td><td>{value('selected')}</td><td>{value('visible')}</td><td>{z.get('visible_all',0)-z.get('visible_all_ok',0)}</td></tr>''')
    if not lines:return ''
    return '''<details class="fsBox"><summary>检索命中、选行与最终展示</summary>
<p class="fsSub">按原作者标记的对话轮检查，分段时须看全该轮。每列显示全部标注命中数 / 该步有记录的题数。选段列是模型建议，不代表各组都采用该建议。前三步都可能缺失某行，随后的相邻回读可以补回它。来源标注在判分后才读取。检索中断导致未送达记作未展示。下方得失诊断另列技术无效。完整标注不保证问题本身清楚，也不保证读者理解正确。</p>
<div class="fsX" tabindex="0" role="region" aria-label="证据覆盖"><table><thead><tr><th>方法</th><th>基准</th><th>有可映射标注</th><th>前 10 段</th><th>模型预览</th><th>主动选全</th><th>最终可见</th><th>可见仍错</th></tr></thead><tbody>'''+''.join(lines)+'''</tbody></table></div></details>'''

def extensions(t,order):
    lines=[]
    for n in order:
        if n not in t['methods']:continue
        v=t['methods'][n];z=v.get('format')
        if not z:continue
        b=z['icl'];groups=v['mab'];m=v['meme']
        lines.append(f'''<tr><th>{h(name(n))}</th><td>{percent(z['original'])}</td><td>{percent(z['adjusted'])}</td><td>{b.get('before',0)} → {b.get('after',0)} / {b['total']}</td>
<td>{percent(groups.get('Accurate_Retrieval'))}</td><td>{percent(groups.get('Test_Time_Learning'))}</td><td>{percent(groups.get('Long_Range_Understanding'))}</td><td>{percent(groups.get('Conflict_Resolution'))}</td></tr>''')
    if not lines:return ''
    return '''<details class="fsBox"><summary>MemoryAgentBench 的格式敏感性与四项能力</summary>
<p class="fsSub">有些题提示模型给出 label 和数字，评分却要求匹配单独的数字。原表保留严格分数。此处对所有方法统一尝试只提取标准 label 前缀后的数字，其他内容不动。数字字段的得分变化不能归到检索头上。四项能力使用原始严格分。</p>
<div class="fsX" tabindex="0" role="region" aria-label="MAB 计算"><table><thead><tr><th>方法</th><th>严格</th><th>格式核对</th><th>分类答对题数</th><th>准确检索</th><th>测试时学习</th><th>长程理解</th><th>冲突处理</th></tr></thead><tbody>'''+''.join(lines)+'''</tbody></table></div></details>'''
