"""Render a post-hoc diagnostic, without exporting item-level records to the public assets."""
from address_review import tabulate, CATEGORIES, TITLES
from fsdata import filehash, digest, read
from trial import outputs


def panel(tabs):
    if not all('AM8~RM8' in tabs.get(sp,{}).get('pairs',{}) for sp in ('test','confirm')):
        return ''
    for sp in ('test','confirm'):
        for n in ('AM8','RM8','W2','Lite8','F8'):
            folder=outputs(n,sp)
            h=tabs[sp]['methods'][n]['receipts'][sp]['hashes']
            for key,p in [('support','support.json'),('answers.json','answers.json'),('scores.json','scores.json')]:
                assert filehash(folder/p)==h[key]
    _,groups=tabulate()
    rows=[]
    for group,data in groups.items():
        sp,left,right=group.split('/')
        cells=''
        for key in (*CATEGORIES,None):
            d=[v['change'] for v in data.values() if key is None or key==v['group']]
            cells+=f'<td>{len(d)}<small>{d.count(1)} 胜 / {d.count(-1)} 负</small></td>'
        label='留出' if sp=='test' else '追加'
        rows.append(f'<tr><th scope="row">{left} − {right}<small>{label} · {len(data)} 问</small></th>{cells}</tr>')
    def counts(sp):
        d=groups[sp+'/AM8/RM8']
        gained=[v for v in d.values() if v['group']=='gained']
        wins=[v for v in gained if v['change']==1]
        assert all(v['added'] and v['added']==v['directly_selected'] for v in wins)
        complete=[v['change'] for v in d.values() if v['group']=='both']
        return len(gained),len(wins),complete.count(1),complete.count(-1)
    a,b=counts('test'),counts('confirm')
    first='long__c18a7dc8';second='long__ce6d2d27'
    refs=groups['test/AM8/RM8']
    assert refs[first]['added']==[392] and refs[first]['group']=='gained' and refs[first]['change']==1
    assert refs[second]['group']=='both' and refs[second]['change']==-1
    for name in ('AM8','RM8'):
        f=outputs(name,'test')
        ev=read(f/'evidence'/(second+'.json'))
        assert {9,190,199}<=set(ev['trace']['ids'])
        assert ev['memory_tokens']==(8179 if name=='AM8' else 8178)
        assert ('Thursday' if name=='AM8' else 'Friday') in read(f/'inference'/(second+'.json'))['answer']
        m=read(f/'evidence'/(first+'.json'))['trace']
        assert m['open']['selected']==[392,299] and 299 in m['ids'] and (392 in m['ids'])==(name=='AM8')
    titles=''.join(f'<th>{k}</th>' for k in TITLES)
    return f'''<details id="fsAddressReview" class="fsBox"><summary>采纳选段地址后，哪些题真的多读到了证据？</summary>
<p>只看 LongMemEval 和 LoCoMo。两边都做了相同的检索决策，AM8 采纳 Agent 指定的地址，RM8 按排名取段。
留出组有 {a[0]} 问从缺少标注原文变为全部可读，其中 {a[1]} 问由错转对。追加组是 {b[0]} 问中的 {b[1]} 问。每道转对题新增的标注段都在 Agent 指定的地址里。</p>
<div class="fsCards"><div><h3>补齐原文后答对 · c18a7dc8</h3>
<p>问题是比大学毕业时年长几岁。两边都提名 @392 和 @299。RM8 给出 @299 的现龄 32 岁，遗漏毕业年龄，Reader 表示无法确定。AM8 还展示 @392 中的 25 岁，Reader 答 7 年。</p></div>
<div><h3>两边都读全，采纳地址后答错 · ce6d2d27</h3>
<p>两边都看到 @9 的周四和 @190、@199 更晚的周五。AM8 展示 8,179 token 后回答周四。RM8 展示 8,178 token 后指出前后冲突并答周五。还需检查标记、顺序、周围的干扰信息和回答波动，单次输出无法定位是哪一项。</p></div></div>
<div class="fsX" tabindex="0" role="region" aria-label="按参考原文可见性比较"><table>
<thead><tr><th>前者与后者</th>{titles}<th>全部</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p class="fsSub">格内为题数及前者相对后者的胜负，其余持平。齐指实际交给 Reader 的原文覆盖了全部可定位的作者标注。标签不齐、缺失或无法还原的题单列。两边都齐的题上，AM8 仍有 {a[2]} 胜 {a[3]} 负和 {b[2]} 胜 {b[3]} 负。标注不能穷举所有可用证据，覆盖也不保证模型采用。W2 与 AM8 还改变了窗口和作答条件。此项为判分后分析。配对摘要 <code>{digest(groups)[:16]}</code>。</p></details>'''
