"""Side-by-side outcomes for previously declared hypotheses. No mixed-sample estimates."""
from board_view import color,delta,interval


def panel(tabs):
    if not {'test','confirm'} <= tabs.keys():
        return ''
    first,second=tabs['test'],tabs['confirm']
    order=(('Lite8~F8','按需搜索 · 主比较'),('Lite8~FlexF','按需搜索与强程序'),
           ('Flex~FlexF','仅对分散档案改写'),('Q8~P8','同一预览的改写与扩词'),
           ('AM8~RM8','是否采用模型指定的地址'),('Spec~FlexF','逐套特化与强程序'),('Lite8~W2','按需搜索与宽窗口'),
           ('AM8~W2','主动选段与宽窗口 ¹'),('Spec~W2','特化与宽窗口 ¹'),
           ('Flex~W2','分档改写与宽窗口 ¹'),('AM8~FlexF','主动选段与强程序 ¹'),
           ('W2~FlexF','两种固定搜索 ¹'))
    def row(t,k):
        v=t['pairs'][k]['core']
        a,b=k.split('~')
        def cost(n):
            x=t['methods'][n]['costs']['all']
            return x['with_judge_totalTokens']['mean']
        assert v['n']==sum(v[c] for c in ('win','tie','loss'))
        d=v['delta']
        return (f'<td class="{color(d)}"><b>{delta(d)}</b><small>{interval(v["ci"])}</small></td>'
                f'<td>{v["win"]} / {v["tie"]} / {v["loss"]}</td>'
                f'<td>{cost(a)-cost(b):+,.0f}</td>')
    rows=''.join(f'<tr><th scope="row">{title}<small>{k.replace("~"," − ")}</small></th>{row(first,k)}{row(second,k)}</tr>'
                for k,title in order if k in first['pairs'] and k in second['pairs'])
    x,y=(delta(t['pairs']['Spec~FlexF']['core']['delta']) for t in (first,second))
    changed,check=(t['pairs']['Flex~FlexF']['core'] for t in (first,second))
    assert abs(changed['drop_one']['life'])<1e-8 and abs(check['drop_one']['life'])<1e-8
    appendix=('<p class="fsSub">¹ 看到留出结果后增加的五个配对比较。W2 和 FlexF 都是事前冻结的程序。W2 直接给出宽窗口候选，FlexF 按档案结构选不同窗口。开发阶段选定的强程序是 FlexF，未按留出成绩重新指定。</p>'
              if 'AM8~W2' in first['pairs'] and 'AM8~W2' in second['pairs'] else '')
    focus=''
    if appendix:
        def match(t):
            a=t['methods']['AM8']['costs']['all']
            w=t['methods']['W2']['costs']['all']
            return (f"<b>{delta(t['pairs']['AM8~RM8']['core']['delta'])} 分</b>",
                    f"{delta(t['pairs']['AM8~W2']['core']['delta'])} 分",
                    f"{a['with_judge_totalTokens']['mean']-w['with_judge_totalTokens']['mean']:,.0f}",
                    f"{a['answer_wall']['p95']-w['answer_wall']['p95']:.2f}")
        u,v=match(first),match(second)
        focus=(f'<h3>直接阅读与模型选段的成本差异</h3>'
               f'<p>AM8 与 RM8 共用检索模型的决策，只有 AM8 采用它指定的原文地址。留出与追加分别提高 {u[0]} 和 {v[0]}。'
               '但两边都支付了检索模型的成本。W2 只用程序找出候选，直接送进最多 47,000 token 的窗口，省去模型选段。'
               f'AM8 对 W2 的分差分别为 {u[1]} 和 {v[1]}，区间均跨零。AM8 每题平均多用 {u[2]} 和 {v[2]} token，推理 P95 分别多 {u[3]} 和 {v[3]} 秒。'
               'W2 使用更宽的最终阅读窗口，不能代替同为 8,192 上限的主比较。<a href="#fsAddressReview">检查选段是否补齐作者标注的原文</a></p>')
    return f'''<details class="fsBox" id="fsReplication">
<summary>两批题的对照 · 特化组相对强固定检索的核心分差从 {x} 变为 {y}</summary>
<p>留出 711 问做主检验，另取 300 个公开问题看趋势能否复现。这里只比五套核心均分，排除开发题。每格的胜 / 平 / 负按题数计算，BEAM 允许部分分值，净胜题数与均分方向可能不同。</p>
<div class="fsX" tabindex="0" role="region" aria-label="留出和追加的配对分差与成本"><table>
<thead><tr><th rowspan="2">左边减右边</th><th colspan="3" scope="colgroup">留出 · 551 道核心题</th><th colspan="3" scope="colgroup">追加 · 200 道核心题</th></tr>
<tr><th>分差与 95% 区间</th><th>胜 / 平 / 负</th><th>Δ token</th><th>分差与 95% 区间</th><th>胜 / 平 / 负</th><th>Δ token</th></tr></thead>
<tbody>{rows}</tbody></table></div>{appendix}{focus}
<p class="fsSub">Δ token 为本批全部七套每题已知用量之差，含检索、作答、缓存输入和判分。没有返回用量的失败不估算。分差按相同问题配对、按历史重抽。追加题目不同，公开历史和干扰对话有重合。仅第一行是主假设。</p>
<div class="fsCards"><div><h3>强对照改变了判断</h3>
<p>Lite8 对 F8 两批均为正，对开发时最强的固定程序 FlexF，两批区间都跨零。Flex 对 FlexF 的核心均分收益全部来自 LifeBench。两批删去该套后分差均为零。Q8 对比程序扩词 P8 的优势在追加组消失。</p></div>
<div><h3>特化能做什么</h3><p>Spec 在两个扩展套件上两批都高于 FlexF，代价是更多模型查询和更长等待。五套核心均分的优势没有在追加批次复现。它同时调整了检索、上下文和提示，不能把差距全部算到主动搜索上。</p></div></div>
<p>一次改写对应同一份实际调用。Flex 和 Q8 在分散档案上的变化不能算两次独立证据。<a href="#fsLifeTrace">核对 LifeBench 每条记录</a>　<a href="#fsBridge">查看零模型的多跳补查</a></p></details>'''
