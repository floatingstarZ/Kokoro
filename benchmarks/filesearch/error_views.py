"""Post-score diagnostics. Results here are annotations and cannot feed the routing code."""
from collections import Counter, defaultdict
from functools import cache
from html import escape
from statistics import fmean
from board_view import percent
from fsdata import read,digest,filehash
from results import parts,profile,outputs


@cache
def marked(arm,split):
    annotations={}
    for part in parts(split):
        z=read(outputs(arm,part)/'support.json')
        assert digest(z['rows'])==z['digest']
        assert not annotations.keys()&z['rows'].keys()
        annotations.update(z['rows'])
    return annotations


def transition(left,right,split):
    a,b=marked(left,split),marked(right,split)
    assert set(a)==set(b)
    scores={n:profile(n,split) for n in (left,right)}
    result=defaultdict(Counter)
    for k in a:
        x,y=a[k],b[k]
        assert x['kind']==y['kind']
        if x['kind']!='mapped':
            continue
        assert x['refs']==y['refs']
        assert scores[left][k]['score']==x['score'] and scores[right][k]['score']==y['score']
        s=k.split('__')[0]
        if any(scores[n][k].get('invalid') for n in (left,right)):
            result[s]['unavailable']+=1
            continue
        point=x['score']-y['score']
        # Right is the control, left is the intervention.
        code=''.join('1' if v['visible']['kind']=='all' else '0' for v in (y,x))
        c=result[s]
        c['n']+=1
        c[code]+=1
        c[code+('_win' if point>0 else '_loss' if point<0 else '_tie')]+=1
    return dict(result)


def temporal(arm,split):
    scores=profile(arm,split)
    groups=defaultdict(Counter)
    trace=[]
    for part in parts(split):
        f=outputs(arm,part)/'meme.json'
        data=read(f)
        trace.append(filehash(f))
        for q,v in data['rows'].items():
            t=v['task']
            assert scores['meme__'+q]['score']==v['correct']
            c=groups[t]
            c['post']+=1
            if v.get('invalid'):
                row=scores['meme__'+q]
                assert not v['correct'] and (row.get('invalid') or row.get('missing_gate'))
                assert v['after_pass'] is None or (v['before_id'] and v['before_pass'] is None)
                c['pass_after']+=int(v['after_pass'] is True)
                c['unavailable']+=1
                continue
            c['pass_after']+=int(v['after_pass'])
            c['official']+=int(v['correct'])
            if t in ('Del','Cas','Abs'):
                assert v['before_id'] and v['before_pass'] is not None
                assert v['correct']==(v['before_pass'] and v['after_pass'])
                c[str(int(v['before_pass']))+str(int(v['after_pass']))]+=1
            else:
                assert v['correct']==v['after_pass']
    assert len(groups)==6
    counts={k:sum(v[k] for v in groups.values()) for k in ('00','01','10','11','unavailable')}
    return dict(both=counts,tasks=dict(groups),files=trace,
                post_only=fmean(v['pass_after']/v['post'] for v in groups.values()),
                official=fmean(v['official']/v['post'] for v in groups.values()))


def collect(t):
    names=t['groups']['main']
    sp=t['split']
    transitions={}
    for x,y in (('Lite8','F8'),('Lite8','FlexF'),('Spec','FlexF'),('AM8','RM8')):
        if x in names and y in names:
            transitions[x+'~'+y]=transition(x,y,sp)
    gates={}
    for x in names:
        if x=='native':
            continue
        gates[x]=temporal(x,sp)
        assert abs(gates[x]['official']-t['methods'][x]['scores']['meme'])<1e-10
    return dict(support=transitions,gates=gates)


def missed(t):
    z=t.get('diagnostics')
    if not z:
        return ''
    names={'long':'LongMemEval-S','locomo':'LoCoMo'}
    clue=''
    if t['split']=='confirm':
        clue=('<p class="fsSub">追加的 40 道 LongMemEval-S 中，37 道有可用的完整来源标注。'
              '两道拒答题 982b5123_abs 和 gpt4_c27434e8_abs 分别只标到了另一座城市和两辆模型车中的一辆。'
              '部分线索不能构成完整答案，和另 1 道拒答题一样不进入这张覆盖表。三道都保留在问答分数中。</p>')
    rows=''
    for key,groups in z['support'].items():
        for s in names:
            c=groups[s]
            cols=''
            for tag in ('01','10','11','00'):
                win,tie,loss=[c.get(tag+'_'+v,0) for v in ('win','tie','loss')]
                assert win+tie+loss==c.get(tag,0)
                cols+=f'<td>{win} / {tie} / {loss}</td>'
            rows+=f'<tr><th>{escape(key.replace("~"," − "))}<small>{names[s]}</small></th><td>{c["n"]}</td><td>{c.get("unavailable",0)}</td>{cols}</tr>'
    return f'''<details class="fsBox"><summary>答题进退是否伴随原文覆盖的改变？</summary>
<p>只看上游给出且能定位完整来源的题。每格按左边方法相对右边方法的<strong>胜 / 平 / 负</strong>显示。补齐表示右边缺少至少一段标注，左边给 Reader 看到了全部标注。</p>
<div class="fsX" tabindex="0" role="region" aria-label="展示标注与得分变化"><table>
<thead><tr><th>左侧 − 右侧</th><th>可定位且有效</th><th>技术无效另列</th><th>补齐标注</th><th>丢失标注</th><th>两组都齐</th><th>两组都缺</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="fsSub">两组都齐仍会有得失，可能来自标注以外的上下文、顺序、提示或回答波动。部分题有未标注的替代证据。仅凭这些计数不能断言是阅读错误或检索错误。</p>{clue}</details>'''


def gate_effects(t):
    z=t.get('diagnostics')
    if not z:
        return ''
    rows=''
    for k,v in z['gates'].items():
        x=v['both']
        rows+=f'''<tr><th>{escape(k)}</th><td>{x['11']}</td><td>{x['10']}</td><td>{x['01']}</td><td>{x['00']}</td>
<td>{x['unavailable']}</td><td>{percent(v['post_only'])}</td><td>{percent(v['official'])}</td></tr>'''
    return f'''<details class="fsBox"><summary>MEME · 答对了新状态，之前的状态知道吗？</summary>
<p>前四列只数删除、级联更新与信息不足三类中的有效配对。技术无效列按六类计入缺作答或缺判分的后测，以及缺失必要前测的配对。仅看后测时保留真实后测结果，后测缺失记零。最后两列均按六任务等权，只有最后一列用作正式成绩。原生服务的逐项前后测在独立账本中，不填入此表。</p>
<div class="fsX" tabindex="0" role="region" aria-label="前测和后测分解"><table>
<thead><tr><th>方法</th><th>前后都对</th><th>前对后错</th><th>前错后对</th><th>前后都错</th><th>技术无效</th><th>仅看后测</th><th>正式均分</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="fsSub">前错后对不能证明系统成功维护过更新前的事实。前对后错也可能来自检索、过时原文、回答和裁判，需回看轨迹。</p></details>'''
