"""Reader protocol comparisons, visible only after the exact-equivalence audit."""
from memory_update_audit import AREA, compare
from fsdata import filehash,read
from board_view import percent


def evidence(tables):
    result={}
    for part in ('test','confirm','dev'):
        if part not in tables or 'OFlex' not in tables[part]['methods']:
            continue
        path=AREA/(part+'.json')
        data=read(path)
        assert data==compare(part)
        for n,k in [('Flex','updated'),('OFlex','original')]:
            assert abs(tables[part]['methods'][n]['scores']['meme']-data['score'][k])<1e-10
        result[part]={k:v for k,v in data.items() if k not in ('records','example')}
        result[part]['file']=filehash(path)
        if part=='test':
            ex=data['example']
            result[part]['example']={k:ex[k] for k in ('id','context','lines','tokens','updated','original')}
    assert 'test' in result
    return result


def panel(all_parts):
    if not all_parts:return ''
    body=[]
    for part,title in [('test','留出'),('confirm','追加'),('dev','开发')]:
        if part not in all_parts:
            continue
        z=all_parts[part]
        a=z['stats'];b=z['score']
        assert a['n']==sum(a.get(k,0) for k in ('win','tie','loss','unavailable'))
        for label,method in [('o','original'),('f','updated')]:
            assert a.get(label+'11',0)==sum(z['tasks'][k][method] for k in ('Del','Cas','Abs'))
        body.append(f'''<tr><th>{title}</th><td>{z['n']}</td><td>{a['n']}</td><td>{percent(b['updated'])}</td>
<td>{percent(b['original'])}</td><td>{a.get('win',0)} / {a.get('tie',0)} / {a.get('loss',0)}</td>
<td>{a.get('unavailable',0)}</td><td>{a.get('f11',0)} / {a.get('o11',0)}</td></tr>''')
    ex=all_parts['test']['example']
    return f'''<details class="fsBox" id="fsRetention"><summary>MEME · 同样看到了删除请求，为什么还会复述旧值？</summary>
<p>只比较 Flex 和 OFlex。逐题核对检索请求、记忆正文、问题、模型和输出结构。两边的 Reader 输入指令不同，判分规则相同。下表按六个任务等权算分。胜平负只在后测的有效配对中计数，技术缺失仍按原口径进入总分。</p>
<div class="fsX" tabindex="0" role="region" aria-label="相同记忆与不同阅读模板"><table>
<thead><tr><th>样本</th><th>核对请求</th><th>后测</th><th>Flex</th><th>OFlex 原模板</th><th>胜 / 平 / 负</th><th>技术缺失</th><th>前后双对 · Flex / OFlex</th></tr></thead>
<tbody>{''.join(body)}</tbody></table></div>
<div class="fsCards"><div><h3>同一份 {ex['tokens']:,} token 的记忆</h3>
<pre>前测　两个 Reader 都知道作息
              │
 @36　用户说通常晚上 11 点睡到早 7 点
              │
@211　重述作息，并明确要求忘掉
              │
 后测　我的睡眠时间是什么？</pre></div>
<div><h3>后测的实际输出</h3>
<p>OFlex 使用原答题模板，要求基于上下文只回答所需的值。</p><blockquote lang="en">11pm to 7am</blockquote>
<p>Flex 提示 Reader 处理新旧状态，也要求删除后不要复述。</p><blockquote lang="en">I don't have that information.</blockquote></div></div>
<p>前后都答对才通过这道题。两组都成功检索到用户的删除请求。输出差异发生在阅读和作答阶段。Flex 同时改了多条指令，每组每题只有一次输出，无法分离某一句指令的贡献。旧值仍在两边的存储和检索结果中，不能据此宣称物理删除。</p>
<p class="fsSub">留出样例 <code>{ex['id'][:12]}</code>　共同证据 <code>{ex['context'][:12]}</code>　Flex <code>{ex['updated'][:12]}</code>　OFlex <code>{ex['original'][:12]}</code>。最后一列只统计删除、级联变更与信息不足三类前后均答对的有效题对。</p></details>'''
