"""Aggregate-only PersonaMem reader and phrase audit."""
from html import escape
from fsdata import filehash,digest,read,SRC
from option_audit import locate,ARMS,MATCHES,PLAN,summarize
from results import parts


def summary(t):
    matched=set(MATCHES)<=set(t['groups']['main'])
    arms=ARMS+MATCHES if matched else ARMS
    rows={}
    provenance={}
    for sp in parts(t['split']):
        path=locate(sp,matched or sp=='dev')
        z=read(path)
        assert z['split']==sp and z['code']==filehash(SRC/'option_audit.py')
        assert z['plan']==filehash(PLAN) and z['digest']==digest(z['rows'])
        assert not (rows.keys()&z['rows'].keys())
        for n in arms:
            hashes=t['methods'][n]['receipts'][sp]['hashes']
            for k,value in z['inputs'][n].items():
                assert hashes['audit' if k=='audit.json' else k]==value
        provenance[sp]=filehash(path)
        rows.update(z['rows'])
    data=summarize(rows,arms)
    for name,v in data['methods'].items():
        c=v['counts']
        method=t['methods'][name]
        assert method['denominators']['replay']==data['n']==c['n']
        assert abs(method['scores']['replay']-c['correct']/c['n'])<1e-10
    return dict(**data,plan=filehash(PLAN),sources=provenance)


def view(t):
    z=t.get('option_audit')
    if not z:
        return ''
    def fraction(n,d):
        return f'{n} / {d}' if d else '—'
    lines=''
    for n,data in z['methods'].items():
        c=data['counts']
        lines+=f"""<tr><th>{escape(n)}</th><td>{c['correct']} / {c['n']}</td><td>{c.get('unavailable',0)}</td><td>{c['full_user']}</td>
<td>{fraction(c['full_user_wrong'],c['full_user'])}</td><td>{fraction(c['shown'],c['marked'])}</td>
<td>{fraction(c['unseen_correct'],c['marked']-c['shown'])}</td></tr>"""
    compare=''
    if z['templates']:
        tab=''
        for n,x in z['templates'].items():
            tab+=f"""<tr><th>{escape(n)} / O{escape(n)}</th><td>{x['changed']}</td><td>{x['changed_users']}</td>
<td>{x['main_only']}</td><td>{x['original_only']}</td><td>{x['both']}</td><td>{x['neither']}</td>
<td>{x['changed_both_wrong']}</td></tr>"""
        compare=f"""<h3>只改回答模板，四选一会变吗？</h3>
<p>每对方法实际发出的搜索指令和最终记忆逐字相同。左侧用文件方案提示，右侧用 AMB 官方答题模板。两边各作答一次。差异也可能来自模型随机性。</p>
<div class="fsX" role="region" tabindex="0" aria-label="同一证据两次选择的变化"><table><thead>
<tr><th>配对方法</th><th>选择改变</th><th>涉及用户</th><th>仅左对</th><th>仅右对</th><th>都对</th><th>都错</th><th>其中选了不同的错项</th></tr>
</thead><tbody>{tab}</tbody></table></div>"""
    return f"""<details class="fsBox" id="fsChoices-{t['split']}"><summary>PersonaMem · 用户的原话都在，仍会选错吗？</summary>
<p>这里有 {z['persons']} 个用户、{z['n']} 道题。逐题按原始数据的提问时间截断历史，复核四个选项和金标，再核对实际送达的证据。只在回答时才提供选项。</p>
<div class="fsX" role="region" tabindex="0" aria-label="用户原文和选项线索"><table><thead>
<tr><th>方法</th><th>正确 / 总题数</th><th>服务中断</th><th>所有用户段都在</th><th>其中选错</th><th>找到线索 / 有线索</th><th>没找到仍选对</th></tr>
</thead><tbody>{lines}</tbody></table></div>
<p class="fsSub">服务中断保留在正确率分母，证据诊断仅看已作答题。全见要求用户发言的每段原文都送达，可能仍缺助手或系统内容。线索指至少两个选项共用、当前消息中没有、历史用户段中出现的连续三个英文或数字单词，其中至少一个词长达六个字符。找到指最终保留了至少一处。缺少这类短语时仍可通过同义表达或选项结构作答。该检查在判分后进行，不参与检索。横杠表示分母为零。</p>
{compare}</details>"""
