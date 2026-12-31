"""Trace-validated action, cost and timing details for the static local comparison."""
from html import escape as h
from display import PAPERS,name
from board_view import color,delta,interval
from results import parts,CORE,SEVEN
from route_stats import describe
from statistics import fmean
from check_times import summarize
from fsdata import read,digest,filehash,OUT
from grade import outputs,read_answers

def fresh_pairs(split):
    """Compare only questions with a real, completely uncached inference on each side."""
    if split not in ('test','confirm'):
        return {}
    folders=[outputs(n,split) for n in ('Lite8','F8')]
    if not all((f/'timing.json').exists() for f in folders):
        return {}
    times=[]
    for f in folders:
        z=read(f/'timing.json')
        assert z['digest']==digest(z['rows'])
        times.append(z['rows'])
    paths=read(folders[0]/'gate.json')
    assert paths['digest']==digest(paths['rows'])
    assert times[0].keys()==times[1].keys()==paths['rows'].keys()
    matched={}
    for k,r in paths['rows'].items():
        if not r['calls']:
            continue
        for group in ('all',r['choice']):
            v=matched.setdefault(group,dict(eligible=0,rows=[]))
            v['eligible']+=1
            if all(t[k]['kind']=='fresh' for t in times):
                v['rows'].append([t[k]['record']['duration_ns']/1e9 for t in times])
    result={}
    for name,part in matched.items():
        pairs=part['rows']
        if pairs:
            result[name]=dict(eligible=part['eligible'],fresh=len(pairs),
                              active=summarize([a for a,b in pairs]),
                              fixed=summarize([b for a,b in pairs]),
                              added=summarize([a-b for a,b in pairs]))
    return result


def latency_text(observed):
    if not observed:
        return ''
    items=[]
    for label,title in (('all','触发检索的题'),('Q8','短改写'),('AM8','补查与选段')):
        if label not in observed:
            continue
        x=observed[label]
        items.append(f"""<tr><th>{title}</th><td>{x['fresh']} / {x['eligible']}</td>
<td>{x['active']['p95']:.2f}</td><td>{x['fixed']['p95']:.2f}</td>
<td>{x['added']['median']:+.2f}</td><td>{x['added']['p95']:+.2f}</td></tr>""")
    return '''<h3>同一道题，两边都实际调用的用时</h3>
<div class="fsX" tabindex="0" role="region" aria-label="端到端实测配对限于双方全新请求">
<table><thead><tr><th>路径</th><th>实测 / 触发</th><th>Lite8 P95</th><th>F8 P95</th>
<th>逐题差中位数</th><th>逐题差 P95</th></tr></thead><tbody>'''+''.join(items)+'''</tbody></table></div>
<p class="fsSub">单位为秒。只比较从本地读取到答案写完两组都没有复用推理的题。逐题差先在各题上减去固定程序时间，再取分位数。两批先后运行，服务负载可能不同，不能推算全部问题的端到端差异。</p>'''

def extra(names,split):
    d={};timing={};receipts={}
    for left,right in [('Lite8','F8'),('Flex','FlexF'),('Scout8','Lite8'),('Gate8','F8')]:
        if left not in names or right not in names:continue
        row=describe(split,left,right)
        d[left]=row
    for n in names:
        files=[outputs(n,p)/'timing.json' for p in parts(split)]
        if not all(f.is_file() for f in files):continue
        by={};keys=[]
        for f in files:
            rec=read(f);keys.append(filehash(f))
            assert rec['answers']==digest(read_answers(f.parent)[0])
            assert digest(rec['rows'])==rec['digest']
            for item in rec['rows'].values():
                by.setdefault(item['kind'],[]).append(item['record']['duration_ns']/1e9)
        timing[n]={g:summarize(vals) for g,vals in by.items()}
        receipts[n]=keys
    result=dict(routes=d,timing=timing,files=receipts)
    if split in ('test','confirm') and {'Lite8','F8'}<=set(names):
        result['fresh_pairs']=fresh_pairs(split)
    return result

def route_table(t):
    records=t['audit_summary']['routes']
    if not records:return ''
    outputs=[]
    for method in ('Lite8','Flex'):
        if method not in records:continue
        v=records[method];other=v['right']
        costs=v['groups']['any'];l=costs['left_cost'];r=costs['right_cost']
        fields=[]
        for branch in ('F8','Q8','AM8','GF2','W2'):
            if branch not in v['groups']:continue
            g=v['groups'][branch];c=g['core'];s=g['left_cost']
            suites=' · '.join(PAPERS[s][0]+' '+str(g['by_suite'][s]) for s in SEVEN if s in g['by_suite'])
            z=g['contributing']
            label=dict(F8='首搜直读',Q8='短预览改写',AM8='补查与选段',GF2='相邻原文',W2='宽读')[branch]
            fields.append(f"""<tr><th>{label}<small>{branch}</small></th><td>{g['n']}</td><td>{g['histories']}</td><td>{s['search_calls']}</td><td>{c.get('win',0)} / {c.get('tie',0)} / {c.get('loss',0)}</td>
<td class="{color(z)}">{delta(z)}</td><td><small class="fsDistribution">{h(suites)}</small></td></tr>""")
        if not fields:continue
        diff=l['inference_totalTokens_mean']-r['inference_totalTokens_mean']
        call=v['groups'].get('called',{})
        proportion=100*call.get('n',0)/max(1,costs['n'])
        verb='增加' if diff>=0 else '节省'
        fact=f"""<p class="fsSub"><b>{name(method)} 对 {name(other)}</b>　{call.get('n',0)} / {costs['n']} 问调用检索模型，占 {proportion:.1f}%。平均每问{verb} {abs(diff):,.0f} 个推理 token。两者推理 P95 分别为 {l['inference_wall_p95']:.2f} 和 {r['inference_wall_p95']:.2f} 秒。</p>"""
        outputs.append(fact+'''<div class="fsX" role="region" tabindex="0" aria-label="各路径的净得失"><table><thead><tr>
<th>程序选用的路径</th><th>全部问题</th><th>历史</th><th>检索模型调用</th><th>核心胜 / 平 / 负</th><th>均分贡献</th><th>实际触发分布</th>
</tr></thead><tbody>'''+''.join(fields)+'</tbody></table></div>')
    if not outputs:return ''
    return '''<details class="fsBox" open><summary>哪些问题值得多调模型？</summary>'''+''.join(outputs)+'''
<p class="fsSub">分布按七套的所有输入统计。胜负及均分贡献仅看前五套。各路径按该套全部题数作分母，再做五套等权，贡献相加等于整体分差。程序依据档案容量、角色、问题、词面覆盖和命中文件数决策。选路时看不到套件名称、评分或尚未公开的选项。材料形态仍可能与套件高度相关。</p></details>'''

def timing_table(t,order):
    timings=t['audit_summary']['timing']
    rows=[]
    for n in order:
        if n not in timings:continue
        record=timings[n];fresh=record.get('fresh',{})
        def f(v):return f'{v:.2f}' if v is not None else '—'
        rows.append(f'''<tr><th>{name(n)}</th><td>{fresh.get('n',0)}</td><td>{f(fresh.get('mean'))}</td><td>{f(fresh.get('p95'))}</td><td>{record.get('part_replay',{}).get('n',0)}</td><td>{record.get('all_replay',{}).get('n',0)}</td></tr>''')
    if not rows:return ''
    return '''<details class="fsBox"><summary>实测端到端时间与精确复用</summary>
<div class="fsX" role="region" tabindex="0" aria-label="实际计时"><table><thead><tr><th>方法</th><th>全部新发的问题</th><th>均时 · 秒</th><th>P95 · 秒</th><th>部分复用的问题</th><th>完全复用的问题</th></tr></thead>
<tbody>'''+''.join(rows)+'''</tbody></table></div><p class="fsSub">这里对每题从程序开始检索到作答落盘使用单调时钟计时，包括本地文件读写和运行中的模型调用，排除排队等待工作线程及事后评测。计时列只列所有推理阶段都实际新发的问题。各方法命中新旧请求的比例和问题难度不同，不据这列排名。上表的串行模型耗时覆盖每道题。</p>'''+latency_text(t['audit_summary'].get('fresh_pairs'))+'</details>'

def policy_guide():
    return '''<details class="fsBox"><summary>实际实现 · 一次查询怎么决定再找、回读或停下？</summary>
<div class="fsCards"><div><h3>统一 8k 上限 · Lite8</h3><pre>问题 ──► 程序做全文与日期检索
            │
       记录分散且过长？
      是    │       否
       ▼    │        ▼
 Agent 看短预览    证据是否薄弱？
  最多 2,850        │        │
       │        是并需补查    否
       ▼            ▼        │
  补查一次      Agent 选原文  │
       └─────┬──────┴────────┘
             ▼
   原文、日期和邻段 ≤ 8,192
             ▼
       Codex Reader</pre>
<p>先判断长时间流、多人记录和用户发言量。分散长档案走短预览。其他档案只有链接文档、建议类证据薄弱或时间问题的命中过于分散时才让 Agent 再找。能读完的短例表、整书取样和编号关系由程序处理。</p></div>
<div><h3>宽窗口对照 · Flex 与 FlexF</h3><pre>       估算档案容量
             │
   ┌─────────┼─────────┐
   ▼         ▼         ▼
分散长记录  可容纳档案   其他档案
   │         │         │
短改写或    同文件     首搜的
直接读取    邻段拼接    宽预览
   │         │         │
  8k        至多 47k   至多 47k
   └─────────┼─────────┘
             ▼
       Codex Reader</pre>
<p>相同的日期融合与文件窗口。只有分散的大档案可选择让 Agent 看一次短预览。FlexF 始终由程序完成搜索。两组的回答模板逐题对齐。Flex 对 FlexF 与 Q8 对 F8 重用同一批改写，不能算作两次独立支持。</p></div></div></details>'''

def robust_table(t):
    rows=[]
    for key,result in t['influence'].items():
        u,v=key.split('~');r=result['flipped'];point=result['core']
        no_suite=result['omit_one_suite']
        limits=(min(no_suite.values()),max(no_suite.values()))
        banks=result['omit_one_history']
        rows.append(f'''<tr><th>{u} − {v}</th><td>{delta(point)}</td><td>{r['n_histories']}</td>
<td>{interval(banks)}</td><td>{interval(limits)}</td><td>{r['absolute_tail']:.4f}</td></tr>''')
    if not rows:return ''
    return '''<details class="fsBox"><summary>收益是否集中在少数历史？</summary>
<p class="fsSub">每次去掉一份历史，或每次去掉一个核心套件，重新计算五套或剩余四套的等权差。下面是所有剔除情形的最小值和最大值，不能当成 95% 区间。</p>
<div class="fsX" tabindex="0" role="region" aria-label="收益集中度"><table><thead><tr><th>配对</th><th>五套差</th><th>净变化的历史数</th><th>剔除单份历史</th><th>剔除一个套件</th><th>换向尾部比例</th></tr></thead>
<tbody>'''+''.join(rows)+'''</tbody></table></div>
<p class="fsSub">换向时把同一历史的两个方法整体交换，再看绝对分差至少同样大的比例。变化的历史不超过 19 份时枚举所有组合，否则抽 100,000 次。这是基于每份历史正负方向可交换假设的敏感性检查。方法未随机分配，开发阶段又做过选型，不据此下因果结论。仅有两份历史时重抽范围可能非常窄。</p></details>'''
