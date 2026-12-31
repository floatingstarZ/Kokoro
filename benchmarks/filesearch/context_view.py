"""Scope and cost context outside the frozen scoring and routing implementation."""
from html import escape
from board_view import delta,interval,percent,color
from display import PAPERS,name
from fsdata import CORE,OUT,read,filehash
from results import SEVEN


def scope_evidence():
    f=OUT/'analysis/native-index-shared.json'
    c=read(f)
    base=read(OUT/'index-audit.json')
    extra=read(OUT/'confirmation/index-audit.json')
    assert filehash(OUT/'index-audit.json')==c['references']['index']
    assert all(c['file_index'][k]==v for k,v in base['totals'].items())
    return dict(index=c,index_receipt=filehash(f),overlap=base['overlap'],
                confirmation=extra['overlap'],extra_summary=extra['totals'])


def scope_table(z):
    if not z:
        return ''
    rows=''
    for s in SEVEN:
        d=z['overlap'][s+'→'+s]
        x,y=[z['confirmation'][s+'/'+part] for part in ('dev','test')]
        rows+=f'''<tr><th>{escape(PAPERS[s][0])}</th><td>{d['banks']}</td>
<td>{d['normalized_questions']}</td><td>{d['test_banks_with_any_shared_document']}</td>
<td>{x['normalized_questions']}</td><td>{y['normalized_questions']}</td>
<td>{x['exact_histories']}</td><td>{y['exact_histories']}</td></tr>'''
    return '''<details class="fsBox"><summary>留出题和追加题有多独立？</summary>
<p>189 道开发题用于选型，711 道留出题用于主检验。两部分合成 Mini900。追加 300 道是另一批公开题，没有和主检验合并。</p>
<div class="fsX" tabindex="0" role="region" aria-label="样本间的问题、文档和历史重合"><table>
<thead><tr><th>同套件核对</th><th>开发与留出<small>共用历史库</small></th>
<th>开发与留出<small>重合问句</small></th><th>留出有共用文档<small>涉及历史数</small></th>
<th>追加与开发<small>重合问句</small></th><th>追加与留出<small>重合问句</small></th>
<th>追加与开发<small>完全相同历史</small></th><th>追加与留出<small>完全相同历史</small></th></tr></thead>
<tbody>'''+rows+'''</tbody></table></div>
<p class="fsSub">问句经标准化后按不同文本计数。相同问句在不同时点可能有不同答案。共用文档也包含背景和干扰文本。追加组核心五套避开了开发用户，但多套沿用留出对话。MemoryAgentBench 的部分来源只有一份长历史。以上重合使多个样本的结果相关，不能把它们视为三次独立复现。原题、模板和其他方法的结果也可能在过去公开过。</p></details>'''


def build_table(z):
    if not z:
        return ''
    shared=z['index'];data=shared['by_suite']
    file=shared['file_index'];native=shared['native_retain'];rec=shared['recall_seconds']
    rows=''
    for k in SEVEN:
        x=data[k];c=x['native_retain']
        rows+=f'''<tr><th>{escape(PAPERS[k][0])}</th><td>{x['banks']}</td><td>{x['n']}</td>
<td>{x['file_seconds']:.2f}</td><td>{c['attempts']:,}</td><td>{c['tokens']:,}</td>
<td>{x['recall_seconds']['p95']:.2f}</td><td>{x['empty']}</td><td>{x['truncated']}</td></tr>'''
    return f'''<details class="fsBox"><summary>同一批历史建库一次，要花多少钱和时间？</summary>
<p>Mini900 共 {file['banks']} 份历史、{file['files']:,} 份材料。逐题核实了两侧使用的历史、可见前缀和截止位置。以下仅覆盖 Mini900，不含追加题。</p>
<div class="fsCards"><div><h3>文件与 SQLite FTS5</h3><p>本机按库累计 {file['cumulative_seconds']:.2f} 秒，未用模型写入。索引记录 {file['lines']:,} 段原文、{file['snapshots']} 个可见前缀。单库计时从读入已备好的历史后开始，含切段、文件和索引操作，未计原始材料准备。</p></div>
<div><h3>原生 Hindsight</h3><p>Retain 共 {native['attempts']:,} 次尝试，已知输入输出 {native['tokens']:,} token。{native['missing']} 次失败没有用量记录，另计服务初始化。这 {shared['queries']} 道查询的原生召回均时 {rec['mean']:.2f} 秒，P95 为 {rec['p95']:.2f} 秒，不含 Reader。</p></div></div>
<div class="fsX" tabindex="0" role="region" aria-label="建库与原生召回的分项成本"><table>
<thead><tr><th>套件</th><th>历史</th><th>问题</th><th>文件建库<small>累计秒</small></th>
<th>Retain<small>尝试数</small></th><th>Retain<small>已知 token</small></th><th>Recall<small>P95 秒</small></th>
<th>未返回事实</th><th>查询截断</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="fsSub">建库成本随历史变化而发生，不能给每个问题都重复加一遍。两套系统的本地工作量、事实结构与检索预算不同。Retain 记录包含缓存输入，未计本地向量化和重排的计算成本。这里不把 token 换算为货币价格。</p></details>'''


def native_card(t):
    h=t.get('native_match')
    if not h:
        return ''
    n=h['n']
    assert h['template_matches']==n and n==t['methods']['native']['rows']
    slots=[]
    for arm in ('native','OF8','OLite8','OFlex'):
        method=t['methods'][arm]
        if arm=='native':
            calls=h['infer']['calls'];judge=h['judge']['calls']
            tokens=h['infer']['average_tokens'];total=h['with_judge_tokens']
            time=h['infer']['seconds']['p95'];mem=h['memory']
        else:
            c=method['costs']['all'];mem=c['memory']['mean']
            calls=c['answer_calls']['sum'];judge=c['judge'].get('calls',0)
            tokens=c['answer_totalTokens']['mean'];total=c['with_judge_totalTokens']['mean']
            time=c['answer_wall']['p95']
        diff=t['pairs'].get(arm+'~native',{}).get('core')
        label='基线' if not diff else f'''<span class="{color(diff['delta'])}">{delta(diff['delta'])}</span><small>{interval(diff['ci'])}</small>'''
        slots.append(f'''<tr><th>{escape(name(arm))}</th><td>{percent(method['scores']['core'])}</td><td>{label}</td>
<td>{mem:,.0f}</td><td>{tokens:,.0f}</td><td>{total:,.0f}</td><td>{time:.2f}</td>
<td>{calls:,} / {judge:,}</td></tr>''')
    return f'''<details class="fsBox" open><summary>保持原答题模板，与原生 Hindsight 逐题比较</summary>
<p>核对 {n} 题。三组文件搜索与 Hindsight 使用相同历史前缀、Reader、输出结构、答题模板与裁判配置。逐字检查了替换记忆正文后的请求。召回的内容和长度由各方法决定。</p>
<div class="fsX" tabindex="0" role="region" aria-label="原生 Hindsight 控制组">
<table><thead><tr><th>方法</th><th>五套均分</th><th>相对原生<small>95% 配对区间</small></th>
<th>最终记忆<small>token / 问</small></th><th>推理<small>token / 问</small></th>
<th>含判分<small>token / 问</small></th><th>推理模型<small>P95 秒</small></th><th>模型调用总数<small>推理 / 裁判</small></th></tr></thead>
<tbody>{''.join(slots)}</tbody></table></div>
<p class="fsSub">分差只看五套。成本统计该样本全部七套。推理 P95 为串行模型耗时，不含文件读写和独立向量服务。Hindsight 还需单独召回，此处实测 P95 为 {h['recall']['p95']:.2f} 秒。两个 P95 不可直接相加。一次性建库另列，不把更长证据带来的分差归为同预算改进。</p></details>'''


def source_stages(z):
    if not z:
        return ''
    rows=''
    for scope,part in (('Mini900','all'),('留出','test'),('开发','dev')):
        for suite in ('locomo','long'):
            v=z['stages'][part][suite]
            cells=''.join(f'<td>{v[k]}</td>' for k in ('inputs','mapped','retained','retrieved','shortlist',
                                                       'delivered','file_sessions','file_lines'))
            rows+=f'<tr><th>{escape(PAPERS[suite][0])}<small>{scope}</small></th>{cells}</tr>'
    groups=''
    for suite in ('locomo','long'):
        for channel,short in (('semantic','语义'),('bm25','BM25'),('graph','图'),('temporal','时间')):
            x=z['lanes']['all'][suite].get(channel)
            if not x:
                continue
            names=('seen','lost','target','lost_source','source_miss')
            groups+=f'<tr><th>{escape(PAPERS[suite][0])} · {short}</th>'+''.join(f'<td>{x[k]}</td>' for k in names)+'</tr>'
    loc=z['stages']['all']['locomo']
    sem=z['lanes']['all']['locomo']['semantic']
    case=z['case']
    diag=z['dev_intervention']
    simulation=''
    for suite in ('locomo','long'):
        counts=diag['stats'][suite]
        cells=''.join(f'<td>{counts[key]}</td>' for key in ('mapped','triggered','base_all','guard_all',
                       'guard_win','guard_loss','border_all','border_win','border_loss'))
        simulation+=f'<tr><th>{escape(PAPERS[suite][0])}</th>{cells}</tr>'
    def line(k):
        a=case[k]
        xs=a['source_ranks']
        return ''.join(f'<td>{xs.get(c+"_rank","—")}</td>' for c in ('semantic','bm25','graph'))+(
            f'<td>{a["rrf_score"]:.5f}</td><td>{a["final_rrf_rank"]}</td>')
    return f'''<details class="fsBox" id="fsNativeFlow"><summary>原生 Hindsight · 语义搜索第 1 名，为什么没进重排？</summary>
<p>Mini900 的事后复核。LoCoMo 有 {loc['mapped']} 题能把上游标注完整映射到会话。原生召回候选在这 {loc['retrieved']} 题都触及了全部标注会话，进入重排后仍覆盖全部会话的只有 {loc['shortlist']} 题。丢掉至少一个标注会话的 {loc['gap_shortlist']} 题中，{loc['missed_shortlist']} 题答错。</p>
<p class="fsSub">这里的原生组是本地 Hindsight 1.4.1。Retain 用 GPT-6-Luna low、concise 和 BGE-M3。Recall 使用 MID、最多 4,096 token，ONNX 重排最多接收 16 条，未附带整段原文。没有采用公开回放的证据。这次结果只适用于这组配置。</p>
<div class="fsX" tabindex="0" role="region" aria-label="同一批标注会话与原文段的分阶段覆盖数">
<table><thead><tr><th>套件</th><th>题数</th><th>可定位</th><th>有入库事实</th><th>进入候选</th><th>送入重排</th><th>最终返回</th>
<th>F8 触及会话</th><th>F8 显示标注原文</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="fsSub">各列数的是题数。标注某次会话时，该会话有一条事实或一个原文段就算触及。一题要求的所有会话都触及才记一题。最后一列要求全部标注原文逐段出现。会话中可能有许多不相关的事实。这张表无法保证答案所需的限定语已被保留，也没有控制两种方法的记忆长度。</p>
<div class="fsCards"><div><span class="fsKey">LoCoMo · {escape(case['key'].split('__')[1])}</span>
<h3>问的是“计划哪月去参会”</h3><pre>7 月 3 日  S00005 · @89
   │  原话说“这个月”去参会
   ▼
Retain  事实写下 2023 年 7 月
   │
   ├── 语义第 1　BM25 第 28　图未命中
   ▼
RRF 融合第 51　→　仅前 16 条送入重排</pre>
<p>这条事实用西班牙语记录，包含“julio de 2023”。语义路找到了它。Reader 最后说记忆里没写何时去。固定程序 F8 回读原话，答计划在 7 月去，并提醒后来参加的活动未必是同一场。这里能确认丢失发生在融合筛选时，不能确认改写语言是原因。</p>
<p class="fsNote">从标注会话在重排前丢失、原生组答错而 F8 看到全部标注且答对的 LoCoMo 题中，按题号排序取首题。召回凭据 <code>{case['query'][:14]}</code>。</p></div>
<div><h3>多路同时命中的结果可能更靠前</h3>
<div class="fsX" tabindex="0" role="region" aria-label="两条真实候选的各路排名与融合得分"><table><thead><tr><th>事实</th><th>语义</th><th>BM25</th><th>图</th><th>RRF</th><th>融合排名</th></tr></thead>
<tbody><tr><th>参会月份</th>{line('target')}</tr><tr><th>画展</th>{line('cut')}</tr></tbody></table></div>
<p>每条路按 1 / (60 + 名次) 计分，再相加。参会事实在两路命中。画展事实排进了三路，加起来刚好排第 16。重排器看不到第 51 名，调高最后的展示上限无法单独救回这一条。</p>
<p>在 {sem['target']} 道语义首位来自标注会话的 LoCoMo 题中，有 {sem['lost_source']} 题连该会话的一条事实都没进入重排，其中 {sem['source_miss']} 题答错。保留语义路首位的同时挤走另一条候选，可能伤及原来答对的题。应在新的样本上固定 16 条预算，成对检查救回和挤掉的证据。</p></div></div>
<details><summary>四路首位的去向 · Mini900</summary>
<div class="fsX" tabindex="0" role="region" aria-label="单路首位在前十六条截断时的去向"><table><thead><tr>
<th>套件与路线</th><th>有首位</th><th>首位没进重排</th><th>首位来自标注会话</th><th>其中该会话也没进重排</th><th>其中答错</th>
</tr></thead><tbody>{groups}</tbody></table></div>
<p class="fsSub">限有完整标注的题。各路重叠，不能相加。同一会话可能有多条事实，未入选首位仍可能入选同会话的其他事实。原生结果核对摘要 <code>{z['files'][0][:14]}</code> · <code>{z['files'][1][:14]}</code>。</p></details>
<details open><summary>只换第 16 条候选 · 开发题离线复盘</summary>
<p>在同一批触发题互换一条候选。语义首位没进前 16 时，一组把第 16 名换成语义首位，另一组换成第 17 名。程序只读节点编号和名次。先冻结每题选择，再关联标注。下表只数重排前能触及全部标注会话的题。</p>
<div class="fsX" tabindex="0" role="region" aria-label="替换一条候选对开发题标注会话覆盖的影响"><table><thead>
<tr><th>开发题</th><th>可定位</th><th>触发</th><th>原先齐全</th><th>语义首位</th><th>补齐</th><th>丢失</th>
<th>改用第 17</th><th>补齐</th><th>丢失</th></tr></thead><tbody>{simulation}</tbody></table></div>
<p class="fsSub">这是看过原生结果后的机制检查。没有重新运行重排、作答和裁判，不能据此给问答成绩加分。留出和追加题均未运行此替换。选择与查验凭据 <code>{diag['choices'][:14]}</code> · <code>{diag['review'][:14]}</code>。</p></details></details>'''
