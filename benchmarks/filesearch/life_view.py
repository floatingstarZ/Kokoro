"""Aggregate-only supplemental LifeBench check. Used after all three Q8 comparisons close."""
from fsdata import OUT, digest, filehash, read
import re
from life_review import HOME, ARM, review



def disputed():
    # One supplementary score disagreement. Keep evaluation records local.
    key='life__陆明强_q86'
    record=read(HOME/'confirm.json')['rows'][key]
    targets=record['targets']
    assert set(targets)=={'calendar112','note136','sms321'}
    ids=sorted(i for x in targets.values() for u in x['turns'] for i in u)
    assert ids==[1069,1070,1099]
    user=next(z for z in read(HOME/'our_en.json') if z['sample_id']=='陆明强')
    reference=user['qa'][86]['answer'].lower()
    turns=[t['text'].casefold() for k,b in user['conversation'].items() if re.fullmatch('session_[0-9]+',k) for t in b]
    for phrase in ('too late to learn','diligent in your work','having a plan'):
        assert phrase in reference and all(phrase not in s for s in turns)
    receipts={}
    outcome=[]
    for n in ARM:
        d=OUT/'experiments'/n/'confirm'
        r=record['arms'][n]
        a=read(d/'answers.json')['rows'][key]
        jpath=d/'judgments'/(key+'.json')
        j=read(jpath)['out']['0']
        assert j['correct']==r['score'] and a['key']==r['call']
        assert set(r['present'])==set(targets)
        assert all(w in a['answer'].lower() for w in ('wang xiuying','exam','exact words'))
        outcome.append(int(j['correct']))
        receipts[n]=dict(answer=digest(a['answer']),judgment=filehash(jpath))
    assert outcome==[1,1,0]
    return dict(lines=ids,scores=outcome,verified_turns=len(turns),receipts=receipts)


def evidence(tables):
    data={}
    for part in ('dev','test','confirm'):
        a=read(HOME/(part+'-summary.json'))
        r=read(HOME/(part+'-review.json'))
        assert review(part)==r and r['report']==filehash(HOME/(part+'-summary.json'))
        assert r['n']==a['counts']['mapped']
        for name in ('F8','P8'):
            m=tables[part]['methods']
            net=(m['Q8']['scores']['life']-m[name]['scores']['life'])*a['n']
            assert abs(net-r['net'][name])<1e-7
        data[part]=dict(a,review=filehash(HOME/(part+'-review.json')),raw=r['material'],
                        missing=r['missing'],extra=r['added'])
    c=data['test']['changes']['F8']
    assert c['all']['win']==7 and c['all']['loss']==1 and c['01']['win']==3
    assert c['11']['win']==1 and c['unmapped']['win']==3 and c['00']['loss']==1
    assert data['test']['extra']=={'new':3,'new_in_follow':3}
    data['example']=disputed()
    assert data['confirm']['sides']['F8']['pass']==data['confirm']['sides']['P8']['pass']==data['confirm']['sides']['Q8']['pass']==16
    return data


def markup(data):
    if not data:
        return ''
    rows=[]
    details=[]
    for sp,label in (('test','留出'),('confirm','追加'),('dev','开发')):
        z=data[sp]
        n=z['counts']['mapped']
        for a in ARM:
            q=z['sides'][a]
            rows.append(f"""<tr><th>{label} · {a}</th><td>{n} / {z['n']}</td><td>{q['pool']} / {q['targets']}</td>
<td>{q['sent']} / {q['targets']}</td><td>{100*q['mean_coverage']:.1f}%</td>
<td>{q['sent_full']} / {n}</td><td>{q['sent_any']} / {n}</td><td>{q['pass']} / {n}</td></tr>""")
        def outcome(k):
            group=z['changes']['F8'].get(k,{})
            return ' / '.join(str(group.get(t,0)) for t in ('win','tie','loss'))
        details.append('<tr><th>'+label+'</th>'+''.join('<td>'+outcome(k)+'</td>' for k in
                             ['all','01','10','11','00','unmapped'])+'</tr>')
    return f'''<details class="fsBox" id="fsLifeTrace"><summary>LifeBench · 改写多答对的 7 题，有几题真的补齐了原文？</summary>
<p>留出 110 题里，Q8 相对 F8 有 7 胜 1 负。7 胜中，3 题补齐了短信或推送的标注，1 题原本就齐，另 3 题的来源编号无法完整定位。那 3 条新增标注都来自补查的检索结果。唯一退化的题两组都没找全，改写后还丢掉了一条备忘录。</p>
<div class="fsX" tabindex="0" role="region" aria-label="生活记录的候选、展示和得分"><table>
<thead><tr><th>样本与方法</th><th>可定位题</th><th>候选记录</th><th>展示记录</th><th>题均覆盖</th><th>全部展示</th><th>聊天至少一轮¹</th><th>答对</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="fsSub">表内仅统计所有标注可定位的题。候选数合并各路返回同一条记录的命中。展示还可通过相邻原文补齐，也可能因容量或排序丢失记录。¹ 对聊天标注按完整对话核对，宽松列只要求显示该次聊天的一条完整发言。其他记录仍须全部显示。分母为题内标注数，跨题重复的记录按题计。</p>
<h3>问答的变化与新增原文是否同步</h3>
<div class="fsX" tabindex="0" role="region" aria-label="改写与固定搜索的胜平负"><table>
<thead><tr><th>Q8 相对 F8</th><th>全体</th><th>改写后补齐</th><th>改写后丢失</th><th>两组都齐</th><th>两组均不齐</th><th>缺标或无法定位</th></tr></thead>
<tbody>{''.join(details)}</tbody></table></div>
<p>每格为胜 / 平 / 负。留出组 76 题可定位，31 题有标签编号找不到，3 题没有来源标注。未定位的 58 个编号中，37 个为通话。没有把它们算成检索失败。覆盖不等于充分，也不能排除题面选项和未标注证据影响。</p>
<h3>追加结果 · 找全标注也可能答不全</h3>
<p>追加 40 问中，可定位的 21 问三组都答对 16 问。Q8 比 F8 多答对的净 2 问都来自未能完整定位的子集。Q8 与 P8 在全部 40 问均答对 32 / 40，两组对调了两道题。</p>
<p>其中一题追问亲戚说过哪些鼓励的话。三组都展示了 @1069 的日程、@1070 的短信和 @1099 的备忘。备忘只说亲戚的话鼓舞了他，没有给出引文。三组都认出了亲戚、提到备考，也都说缺少原句。F8 和 P8 通过，Q8 被扣分。原分保留，记为判分尺度存疑。检查题内 {data['example']['verified_turns']:,} 条原始记录，参考引语的三处英文短语均无逐字匹配，仍可能有其他改述。</p>
<p class="fsSub">在看过留出分数后做的只读诊断。按 <a href="https://github.com/1754955896/LifeBench/blob/4c97fd13a58e32208ff2040aff041d57a15f89c0/life_bench_data/locomo_format/our_en.json">作者英文数据</a> 逐条核对编号、回合、说话者与正文。<a href="https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/lifebench.py">AMB 适配</a> 跳过空会话，未把文件序号当作原始会话序号。原本同源的 Q8 与 Flex 贡献不能重复计算。各组复算指纹见聚合 JSON 的 life_trace 字段。</p></details>'''
