"""Display the preregistered comparisons and their costs, without selecting a winner."""
from board_view import color,delta,interval


ROWS=(
    ('Lite8','F8','按需检索 · 主比较'),
    ('Lite8','FlexF','按需检索与强程序'),
    ('Flex','FlexF','分档读取 · 只增加短改写'),
    ('Q8','F8','分散档案 · 短改写'),
    ('Lite8','Q8','其余档案 · 补查与选段'),
    ('FlexF','F8','程序改变窗口与阅读方式'),
    ('Q8','P8','同一预览 · 模型改写与程序扩词'),
    ('AM8','RM8','接受或忽略选段地址'),
    ('Scout8','Lite8','助手原话集中时再核查'),
    ('Gate8','Lite8','增加长预览选段'),
    ('Spec','FlexF','逐套特化与强程序'),
)


def decomposition(t):
    cost={}
    for tag,data in t['methods'].items():
        if 'costs' not in data:
            continue
        x=data['costs']['all']
        cost[tag]=dict(tokens=x['with_judge_totalTokens']['sum']/data['rows'],
                       calls=x['with_judge_calls']['sum'],search=x['search'].get('calls',0),
                       seconds=x['answer_wall']['p95'])
    c={}
    for left,right,desc in ROWS:
        key=left+'~'+right
        if key not in t['pairs']:
            continue
        x,y=cost[left],cost[right]
        pair=t['pairs'][key]['core']
        c[key]=dict(label=desc,a=left,b=right,net=pair['delta'],ci=pair['ci'],
                    win=pair['win'],loss=pair['loss'],tie=pair['tie'],n=pair['n'],
                    token_delta=x['tokens']-y['tokens'],calls_delta=x['calls']-y['calls'],
                    search_delta=x['search']-y['search'],p95=[x['seconds'],y['seconds']])
        assert sum(pair[k] for k in ('win','loss','tie'))==pair['n']
    if all(k in c for k in ('Lite8~FlexF','Q8~F8','Lite8~Q8','FlexF~F8')):
        for k in ('net','token_delta','calls_delta','search_delta'):
            change=c['Q8~F8'][k]+c['Lite8~Q8'][k]-c['FlexF~F8'][k]
            assert abs(change-c['Lite8~FlexF'][k])<1e-8
        repeat=t['pairs']['Flex~FlexF']['core']['delta']
        assert abs(repeat-c['Q8~F8']['net'])<1e-8
    return c


def explain(t):
    if not t['groups'].get('decision'):
        return ''
    data=decomposition(t)
    rows=''
    for r in data.values():
        d=r['net']
        rows+=f'''<tr><th>{r['label']}<small>{r['a']} − {r['b']}</small></th>
<td class="{color(d)}">{delta(d)}</td><td>{interval(r['ci'])}</td>
<td>{r['win']} / {r['tie']} / {r['loss']}</td>
<td>{r['token_delta']:+,.0f}</td><td>{r['calls_delta']:+,d}</td>
<td>{r['search_delta']:+,d}</td><td>{r['p95'][0]:.2f} / {r['p95'][1]:.2f}</td></tr>'''
    text=''
    if all(k in data for k in ('Lite8~FlexF','Q8~F8','Lite8~Q8','FlexF~F8')):
        a,b,c,d=(data[k]['net'] for k in ('Q8~F8','Lite8~Q8','FlexF~F8','Lite8~FlexF'))
        text=f'''<p>对最强开发集程序 FlexF，Lite8 的分差为 <strong>{delta(d)} 分</strong>。统一以 F8 为起点，短改写贡献 {delta(a)} 分，其他档案的补查与选段贡献 {delta(b)} 分。另一边，固定程序调整窗口和阅读方式贡献 {delta(c)} 分。</p>
<p class="fsSub">前两项相加再减第三项，等于两条路线的分差。使用未舍入分数。Flex 对 FlexF 复用了 Q8 对 F8 的新增请求，只算一次证据。</p>'''
    return f'''<details class="fsBox" id="fsChange-{t['split']}" open><summary>多调一次模型，换来多少分？</summary>{text}
<div class="fsX" tabindex="0" role="region" aria-label="预先选定的效果与开销对照">
<table><thead><tr><th>改动与对照</th><th>五套差</th><th>95% 配对区间</th><th>核心胜 / 平 / 负</th>
<th>平均总 token<small>每问增减</small></th><th>调用增减<small>七套合计</small></th>
<th>其中检索<small>调用增减</small></th><th>两组推理 P95<small>左 / 右 · 秒</small></th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="fsSub">分差与胜负只看核心五套，成本覆盖本页样本的七套。总 token 和调用含独立判分。P95 为搜索与作答的串行模型时长，不含判分。每种方法按独立执行所需的全部请求计量，复用只减少本轮实际支出。时间、答案和判分都可能有运行间波动。除留出主比较外均用于解释差异。</p></details>'''
