"""Aggregate-only B1 evidence card. Never supplies a value to the QA table."""
from bridge_review import HOME, checksum, read, compute

REVIEW='5fa79867961a72ca76364ab820267380b5319d18c384be4f413da9ca72d8bdb1'


def evidence():
    a=compute()
    assert checksum(HOME/'recount.json')==REVIEW and read(HOME/'recount.json')==a
    raw=read(HOME/'blind/inference.json')['rows']
    cases=read(HOME/'blind/assessment.json')['questions']
    for code, key, target, ranks in [(61,8885,15538,[9,3]),(49,16885,9989,[11,5])]:
        (i,)=[i for i,v in cases.items() if v['official']==f'factconsolidation_mh_262k_no{code}']
        assert cases[i]['chain']==[key,target] and cases[i]['status']=='match'
        arms=raw[i]['arms']
        for m,rank in zip(('rare','bridge'),ranks,strict=True):
            assert arms[m]['groups'][1].index(target)+1==rank
            assert (target in arms[m]['output'])==(rank<=4)
    assert a['outcomes']['mh']['misses']==dict(missing_edge=4,different=4,not_packed=6,absent_from_candidates=5)
    return dict(a,report=REVIEW)


def card(z):
    if not z:return ''
    q=z['outcomes']
    p=q['mh']['paired']
    assert (p['won'],p['tied'],p['lost'])==(4,28,0)
    rows=''
    for code, name in [('lexical','词法排名'),('latest','保留较新陈述'),('rare','稀有词补查'),('bridge','实体补查')]:
        m=q['mh']['arms'][code]
        s=q['sh']['arms'][code]
        u=q['all']['arms'][code]
        rows+=f"""<tr><th scope="row">{name}</th><td>{m['covered']} / 32</td><td>{m['matched']} / 24</td><td>{s['covered']} / 32</td>
<td>{u['mean_queries']:.2f}</td><td>{u['mean_tokens']:.1f}</td><td>{u['mean_ms']:.2f}</td><td>{u['p95_ms']:.2f}</td></tr>"""
    return f'''<details id="fsBridge" class="fsBox"><summary>多跳补查小试验 · 同样展示 12 条原文，沿实体找全了 4 条额外证据链</summary>
<p>从上一组漏检出发，取另外 24 个短档案问题开发程序，冻结后在同一份 262K 合成档案上验算 64 个新问题。只测 12 条原文能否覆盖所需的最新事实，零模型调用，未计入问答榜。</p>
<div class="fsX" role="region" tabindex="0" aria-label="多跳补查证据覆盖与本地耗时"><table>
<thead><tr><th>程序</th><th>多跳全体</th><th>与标签一致的多跳</th><th>单跳对照</th><th>次查询 / 题</th><th>原文 token / 题</th><th>平均 ms</th><th>P95 ms</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="fsSub">64 题共用一次本地建索引，耗时 {z['build_ms']:.1f} ms，未计入单题时间。每题最多 512 token，原文只计行号与正文。检索耗时含本地排序、组装与计数。两种补查各最多两次，每轮优先留 4 个位置，首轮及版本规则相同。</p>
<div class="fsCards"><div><h3>找到 · 第 9 名变成第 3 名</h3>
<pre>《Ivanhoe》的作者出生在哪里？
             │
   8885　作者 Walter Scott
             │
     ┌───────┴────────┐
  用 Walter     用 Walter Scott
    第 9 名          第 3 名
    未展示          展示 15538</pre>
<p>两组都检索到出生地。按完整人名查，才使 15538 进入这一轮的四个位置。这里沿用题内虚构事实，不能当作人物资料。</p></div>
<div><h3>漏掉 · 人名找对了，关系排在第 5</h3>
<p>问题问 Indiana Jones 创作者的出生地。第 16885 条指向 A. A. Milne。程序补查了全名，但第 9989 条出生地排在第 5，四个位置优先给了子女、语言、大学所在地和国籍。下一轮沿着干扰实体继续，出生地没有送出。</p>
<p>在审计路径与标签一致的 24 道多跳题里，实体补查漏掉 11 条链。按首条缺失记录追踪，6 条进入了候选但未展示，另 5 条从未进入候选。下一步值得先测如何把问题中的关系带到第二次排序。</p></div></div>
<p>相对稀有词补查，多跳 4 胜 28 平 0 负，差 {100*p['change']:+.1f} 个百分点。按同一档案内的问题重抽，95% 配对区间为 {100*p['interval'][0]:+.2f} 至 {100*p['interval'][1]:+.2f}。只有四个不一致对，双侧精确符号检验 p = {q['mh']['exact_pair_p']:.3f}。达到预设探索门槛，仍缺跨档案复验。</p>
<p class="fsSub">使用 <a href="https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/tree/7ea066982b140a19337e17e60d45d4076e042faf">MemoryAgentBench 数据</a> 和 <a href="https://github.com/HUST-AI-HYZ/MemoryAgentBench/blob/477003a471ba343a0ca54058c5dff2545656aae0/utils/audit_factconsolidation.py">作者的关系审计</a>。四道缺边题保留分母并记未覆盖，另四道按最新记录推得的答案与标签不同。题目与主榜、复验和本机旧试样按规范化文字去重，档案有重合。真实对话未必含有规整的关系句。程序冻结 <code>{z['lock'][:12]}</code>，独立复算 <code>{z['report'][:12]}</code>。</p></details>'''
