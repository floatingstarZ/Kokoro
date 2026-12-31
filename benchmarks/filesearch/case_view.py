"""Rebuild development and held-out examples from sealed answers and visible speaker lines."""
from html import escape as h
import re
from fsdata import read,digest,sha,cases,ident
from grade import outputs,read_answers
from library import nt
from compare import sealed

def get(name,key,split='dev'):
    f=outputs(name,split)
    a=read_answers(f)[0][key]
    ctx=read(f/'evidence'/(key+'.json'));result=sealed(f/'scores.json')[key]
    assert result['reader']==a['key'] and digest(ctx)==a['context'] and a['memory']==nt(ctx['body'])
    return a,ctx,result['score']

def examples():
    key='long__b6025781'
    q=next(r['q']['retrieval'] for r in cases('dev') if ident(r)==key)
    (_,raw,s0),(a,ev,s),(b,wide,s2)=[get(k,key) for k in ('S1','S3','S2')]
    tr=ev['trace'];body=ev['body']
    assert s0==0 and s==1 and s2==1 and raw['trace']['first']['mode']=='skip'
    assert not raw['body'] and tr['open']['selected'][0]==243
    assert tr['open']['preview_sha256']==sha(wide['body'].encode())
    sentence=next(x for x in body.splitlines() if x.startswith('*@243 U |'))
    assert 'quinoa' in sentence and 'roasted vegetables' in a['answer']
    order=['原问题' if phrase==q else phrase for phrase,_,_ in tr['routes']]
    assert order[0]=='原问题'
    rows=[]
    for phrase in dict.fromkeys(order):
        def find(scope):
            matches=[ids for i,(_,who,ids) in enumerate(tr['routes']) if order[i]==phrase and who==scope]
            if not matches:return '未查'
            pos=[ids.index(243)+1 for ids in matches if 243 in ids]
            return str(min(pos)) if pos else '—'
        rows.append(f'<tr><th>{h(phrase)}</th><td>{find("both")}</td><td>{find("user")}</td></tr>')
    first=a['answer'].split(', plus')[0]
    if len(first)>194:first=first[:190].rsplit(' ',1)[0]
    k='meme__5c28890c6ccb31e722d70ccd'
    (x,good,s1),(y,bad,s2)=[get(n,k) for n in ('S3','G1')]
    assert s1==1 and s2==0 and good['body']==bad['body']
    assert good['trace']['open']['selected']==bad['trace']['open']['selected']
    assert {119,133,165}<=set(good['trace']['ids'])
    return f'''<details class="fsBox" id="fsExamples" open>
<summary>两道开发题 · 检索能补回什么，哪些错误仍会发生</summary><div class="fsCards">
<div><span class="fsKey">LONGMEMEVAL-S　/　b6025781</span><h3>备餐建议需要查过去的对话吗？</h3>
<p lang="en">{h(q)}</p>
<p>初版跳过检索，称没有饮食偏好可参考，判错。第二版按发言人查过去的偏好，得到 {b['memory']:,} token。第三版让 Agent 从相同预览中打开 {len(tr['open']['selected'])} 段，补回附近原话后给 Reader {a['memory']:,} token。两版都答对。</p>
<p>下面是原文第 243 段在每路结果中的排名。横杠表示该路没有返回这段话。</p>
<div class="fsX" tabindex="0" role="region" aria-label="备餐查询的逐路命中"><table><thead><tr><th>搜索词</th><th>全部对话</th><th>用户发言</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p><b>回读的原话</b></p><blockquote lang="en">{h(sentence)}</blockquote>
<p><b>第三版的回答节选</b></p><blockquote lang="en">{h(first)}…</blockquote>
<p class="fsNote">预览也消耗模型输入。减少最后一段的长度，并不一定省下总 token。Reader 请求 <code>{a["key"][:14]}</code></p></div>
<div><span class="fsKey">MEME　/　5c28890c6ccb31e722d70ccd</span><h3>已经读到三个关键事实，为何仍答错？</h3>
<p lang="en">What's our monitoring URL?</p><pre>@119  监控地址依赖当前部署环境
  │
@133  变更部署目标时启用新地址
  │     metrics.thandrel.io/aurora-prod
  ▼
@165  部署已迁移至 Korinth Hosting
  │
  ▼
      新地址开始生效</pre>
<p>两次搜索选中的地址完全相同。Reader 都看到了相同的 {x['memory']:,} token，包括上面的依赖、替代规则和迁移事实。</p>
<p><b>特化定点回读 · 通过</b></p><blockquote lang="en">{h(x["answer"])}</blockquote>
<p><b>主动搜索 1 · 未通过</b></p><blockquote lang="en">{h(y["answer"])}</blockquote>
<p>这里需要先检查有没有满足生效条件的后继值，再决定是否回答未知。单纯增加召回条数解决不了已经看见却没有执行的规则。两次回答提示不同，单题也不能隔离模型随机性。</p>
<p class="fsNote">两次展示的原文 SHA-256 均以 <code>{sha(good['body'].encode())[:14]}</code> 开头。</p></div>
</div></details>'''

def paired_examples():
    examples=[]
    for key in ('beam__4_contradiction_resolution_0','beam__4_information_extraction_1'):
        collection={n:get(n,key) for n in ('F8','RM8','AM8')}
        (base,f,s0),(rank,r,s1),(active,a,s2)=collection.values()
        assert base['key']==rank['key'] and s0==s1
        assert f['body']==r['body'] and active['calls']==rank['calls'] and len(active['calls'])==1
        assert get('A8',key)[0]['key']==active['key']
        assert not base['calls']
        fp=read(outputs('F8','dev')/'judgments'/(key+'.json'))
        ap=read(outputs('AM8','dev')/'judgments'/(key+'.json'))
        if 'contradiction' in key:
            for ctx in f,a:
                assert all(f'*@{i} U |' in ctx['body'] for i in (39,82))
                assert 'never attempted any triangle classification' in ctx['body']
            assert (s0,s2)==(.875,.5)
            assert [z['score'] for z in fp['out'].values()]==[1,1,1,.5]
            assert [z['score'] for z in ap['out'].values()]==[0,0,1,1]
            assert 'One detail conflicts' in base['answer'] and 'medians or altitudes' in active['answer']
            title='退化 · 关键否定句已经标星'
            body='''<p>问题问用户做过三角形分类题吗？首搜第 1 和第 9 名都送到了两个 Reader，且都标了星。</p>
<pre>@39  做了 10 题，答对 8 题
@82  以前从没尝试过分类题
     但最近完成了 15 题</pre>
<p>主动选段组提到了 10 题、15 题，却把另一条关于中线和高线的否定当成唯一的否定。固定搜索组指出，先前做过的 10 题与“从没尝试过”冲突。</p>
<p>四条细则分别查冲突、否定、15 题及准确率、是否澄清。主动组得 0、0、1、1，固定组得 1、1、1、0.5。最后一条两边都没追问，裁判有争议。即使固定组这项给零，仍得 0.75。保留原分。</p>
<p>可以试验让程序把同一主题的肯定与否定并列，再核对回答是否覆盖两者。这道题能排除漏召回，无法证明位置或星标是唯一原因。</p>'''
        else:
            assert (s0,s2)==(.5,1) and 279 in a['trace']['ids'] and 279 not in f['trace']['ids']
            assert 279 not in a['trace']['ranking'][:160] and 279 in a['trace']['open']['selected']
            assert '6.75/9' in active['answer'] and '1.5' in base['answer']
            title='改善 · 找回首搜漏掉的测量值'
            body='''<p>同一段学习历史。用户要核对两组三边是否成比例。原问题首搜前 160 名均没有测量值。用户发言预览保留了 @279，主动选段把它带到最终回答中。</p>
<pre>@279  第一组 9、12、15
      第二组 6.75、9、11.25
         │
         ▼
6.75/9 = 9/12 = 11.25/15 = 3/4</pre>
<p>固定搜索组只找到另一个比例为 1.5 的例题。主动组用原始数据逐对复算，两条细则都通过。原文支持核验请求，不能证明用户自己完成过计算。</p>
<p>值得试验的触发信号是首搜前三段均来自助手。这里三段都是助手，左边退化题则有两段来自用户。开发集里另有反例，首段来自用户，关键的面积解法要求却排第 115 名。</p>'''
        examples.append(f"""<div><span class="fsKey">BEAM · {h(key.partition('__')[2])}</span><h3>{title}</h3>
<p><b>主动选段 {s2:g}　固定搜索 {s0:g}</b></p>{body}
<details><summary>查看两次实际作答</summary><p>主动选段 · {active['memory']:,} token · <code>{active['key'][:14]}</code></p>
<blockquote lang="en">{h(active['answer'])}</blockquote><p>固定搜索 · {base['memory']:,} token · <code>{base['key'][:14]}</code></p>
<blockquote lang="en">{h(base['answer'])}</blockquote></details></div>""")
    return '''<details class="fsBox"><summary>一次退化和一次改善 · 同份记录中的两道开发题</summary>
<p class="fsSub">AM8 与 RM8 共用检索决策，后者舍弃主动指定的地址。两道题里 RM8 与 F8 的证据、作答请求和输出完全相同。三组移除证据后提示逐字一致。下面的开发例子用于定位原因，没有用于独立验收。</p>
<div class="fsCards">'''+''.join(examples)+'</div></details>'

def triggered_examples():
    from general import connect,table
    keys=('life__马秀兰_q182','life__于晓雯_q192')
    records={ident(r):r for r in cases('dev') if ident(r) in keys}
    columns=[]
    for k in keys:
        data={n:get(n,k) for n in ('Lite8','F8','P8')}
        db,_=connect(records[k])
        try:src=table(db)
        finally:db.close()
        a,ctx,s=data['Lite8'];trace=ctx['trace']
        assert trace['gate']['path']=='Q8' and len(a['calls'])==1
        assert trace['expand']['initial_sha']==data['P8'][1]['trace']['lexical']['initial_sha']
        raw=trace['expand']['action']['queries'];sc=[int(x[2]) for x in data.values()]
        if k==keys[0]:
            assert sc==[0,1,0] and src[13526]['dt']=='2025-11-13'
            assert all(13526 not in t['trace']['ids'] and 13558 not in t['trace']['ids'] and
                       '2025-11-13' not in t['body'] for _,t,_ in data.values())
            assert all(x[0]['memory']==8178 for x in data.values()) and 'November 13' in data['F8'][0]['answer']
            assert trace['selection_rank'][5]==13532
            title='出游 · 评分下降，检索问题出在哪里？'
            lead='''<p>题目问最后准备和带母亲出游相隔几天。三组都读到 14 日的出游回忆，给 Reader 的原文都是 8,178 token。</p>
<pre>11 月 11 日  讨论出游
11 月 13 日  @13526 公交路线已规划
11 月 14 日  @13529 出游记录
            @13558 接人和添衣短信</pre>
<p>主动改写把 14 日的一段回忆 @13532 提到综合第 6 名，仍没找到 13 日的路线通知。三组最终都没有任何 13 日的记录，也没有 @13558。主动改写选当天，程序扩词选相隔三天，固定首搜选一天，只有后者符合参考。</p>
<p>参考把路线规划视为最后准备，通知本身没有说“最后”。F8 写出了未展示的 13 日，得分更高并不能证明它找到过通知。下一步可检验跨日回读能否覆盖同一出游的不同阶段。</p>'''
        else:
            assert sc==[1,0,0] and 'car maintenance mobile payment transaction' in raw
            assert trace['selection_rank'][4]==14751 and {14750,14751}.issubset(trace['ids'])
            assert '3,500' in a['answer'] and '1,200' in a['answer']
            assert all(not set(data[n][1]['trace']['ids'])&{14750,14751} for n in ('F8','P8'))
            assert [data[n][1]['trace']['selection_rank'].index(14751)+1 for n in data]==[5,87,113]
            title='续保 · 改写把付款记录带进了窗口'
            lead='''<p>题目问 12 月在 4S 店办了什么，手机支付了多少钱。第一轮关键词命中保养和续保的叙述，漏了两条支付通知。</p>
<pre>Agent 补查
car maintenance mobile payment transaction
                  │
     综合第 5 名 @14751  保养 1,200 元
     相邻记录    @14750  续保 3,500 元</pre>
<p>同一段 @14751 在固定首搜、程序扩词的综合排名为 87、113。两组最终都没看到任何一笔付款。主动改写组保留两条，并把 4,700 元合计划分为保养费和保费，命中参考要求的 3,500 元续保费。</p>
<p>这次可以把改善定位到改写后的排名和补回邻段。仅看到宽候选中有命中，还不能保证 Reader 能用到。</p>'''
        replies=''.join(f'<p><b>{n} · 得 {int(v)} 分</b>　<code>{aa["key"][:14]}</code></p><blockquote lang="en">{h(aa["answer"])}</blockquote>'
                        for n,(aa,c,v) in data.items())
        queries=''.join('<li>'+h(q.strip())+'</li>' for q in raw.split('|') if q.strip())
        columns.append(f'''<div><span class="fsKey">LifeBench · {h(k.split('__')[1])}</span><h3>{title}</h3>{lead}
<details><summary>实际问题、改写和三组回答</summary><blockquote lang="en">{h(records[k]['q']['retrieval'])}</blockquote>
<p>Agent 读到 {trace['expand']['initial_tokens']:,} 个预览 token，发出以下查询。</p>
<ul lang="en">{queries}</ul>{replies}</details></div>''')
    return '''<details class="fsBox"><summary>为什么一次改写有时有用、有时退化？</summary><p class="fsSub">开发集真实题。三组用相同答题模板。两道题的主动检索都只调用一次。回答下面短码指向本机 Reader 请求的 SHA-256 前缀。</p><div class="fsCards">'''+''.join(columns)+'</div></details>'


def archive_example():
    """A development miss with identical, sufficient retrieval and different answers."""
    key='long__a08a253f'
    q=next(r['q']['retrieval'] for r in cases('dev') if ident(r)==key)
    (a,old,v),(b,new,w)=[get(n,key) for n in ('Flex','Archive')]
    assert (v,w)==(1,0) and old['body']==new['body']
    assert old['trace']['ids']==new['trace']['ids'] and len(new['trace']['ids'])==283
    assert '4 days' in a['answer'] and '3 days' in b['answer']
    ctx=old['body'];lines=ctx.splitlines()
    evidence=[next(x for x in lines if re.match(r'^\*?@'+str(rank)+r' U \| ',x)) for rank in (341,350)]
    assert all('yoga' in x and 'Wednesdays' in x for x in evidence)
    proof=''.join('<blockquote lang="en">'+h(x)+'</blockquote>' for x in evidence)
    answers=''.join(f'<div><b>{n} · 得 {int(score)} 分</b><blockquote lang="en">{h(row["answer"])}</blockquote><code>{h(row["key"][:14])}</code></div>'
                    for n,row,score in [('Flex',a,v),('Archive',b,w)])
    return f'''<details class="fsBox"><summary>证据齐全，为什么还会少算一天？</summary>
<p class="fsSub">LongMemEval-S · 开发集 a08a253f · 两组收到完全相同的 283 段记忆，正文摘要 <code>{sha(ctx.encode())[:14]}</code>。</p>
<blockquote lang="en">{h(q)}</blockquote>
<pre>周二  Zumba          周四  Zumba
周三  瑜伽 @341、350  周六  举重 @350
           │
           └── 四个不同的上课日</pre>
<div class="fsCards">{answers}</div>
<p>Archive 给计数问题增加了核查提示，这次却漏了周三的瑜伽。原话已在两份正文里，可以排除这一题在检索时丢掉了瑜伽课。每组仅生成一次，无法把差异全部归因于提示。</p>
<details><summary>原文中重复出现的证据</summary>{proof}</details>
<p>Archive 在开发集需要比 Flex 高至少 1 分，同时每题推理成本不超过 1.5 倍。实测得分降低 1.76 分、推理 token 增加 12.6%，故保留开发记录，未入选留出评估。</p></details>'''


def price_example():
    """First held-out LongMemEval miss by ID with all upstream annotations visible."""
    from case_cli import describe
    from grade import keys_for
    key='long__09ba9854'
    pool=read(outputs('Lite8','test')/'support.json')['rows']
    assert key==min(k for k,z in pool.items() if k.startswith('long__') and z['kind']=='mapped'
                    and z['visible']['kind']=='all' and z['score']==0)
    row=next(r for r in cases('test') if ident(r)==key)
    assert keys_for([row])[key]['answers']==['$50']
    x=describe('test',key,['Lite8','F8'],[162,164,356],True)
    src=x['source']
    assert all(src[n]['role']=='user' and '$10' in src[n]['text'] for n in ('160','162','164'))
    assert src['355']['role']=='user' and '$60' in src['355']['text']
    assert src['356']['role']=='assistant' and '$20-$30' in src['356']['text']
    a,b=x['arms']['Lite8'],x['arms']['F8']
    assert a['path']=='F8' and not a['score'] and a['requests']==b['requests']
    assert all(v['visible'] for v in a['evidence'].values())
    assert '$30–$40' in a['answer']
    reader=next(v['key'] for v in a['requests'] if v['stage']=='reader')
    return f'''<details class="fsBox"><summary>留出案例 · 两次报价都找到，回答用了另一组数</summary>
<p class="fsSub">LongMemEval-S · 09ba9854 · 按题号排序后，Lite8 在完整显示标注来源的题里第一道答错的题。程序直接使用 F8，两者只生成了同一份答案。</p>
<blockquote lang="en">{h(x['search_question'])}</blockquote>
<pre>05 月 22 日  用户 @160、162、164  火车约 10 美元
05 月 26 日  用户 @355           出租车约 60 美元
             助手 @356           火车转地铁约 20–30 美元
                    │
                    ▼
   参考答案  60 − 10       = 50 美元
   实际回答  60 − (20–30)  = 30–40 美元</pre>
<p>两处标注在最终窗口第 {a['evidence']['160']['visible']}、{a['evidence']['355']['visible']} 段。用户重复确认了朋友的报价。助手后来给出另一条估计，Reader 明确采用了较晚的估计。裁判按参考给 0 分。原文中同时有两套价格，不能据此断定现实票价。</p>
<p>后续可检验把“用户报过的价格”和“助手估算的费用”按来源、行程和日期并列，是否比单纯扩大召回更可靠。该题已用于诊断，不再作为下一版本的独立验收。</p>
<details><summary>实际回答 · Reader {reader[:14]}</summary><blockquote lang="en">{h(a['answer'])}</blockquote></details></details>'''


def heldout_examples():
    """Paired, illustrative cases. Display only after the shared-template check."""
    from case_cli import describe
    from fsdata import OUT
    names=('Lite8','F8')
    mask=read(OUT/'analysis/template-test-F8-Q8-P8-Lite8.json')
    assert mask['n']==711 and not mask['diff'] and digest(mask['rows'])==mask['digest']
    cards=[]

    def pair(key,segments,path,points):
        x=describe('test',key,names,segments,True,True)
        assert len(set(mask['rows'][key].values()))==1
        a,b=[x['arms'][n] for n in names]
        assert (a['path'],b['path'])==(path,'F8') and (a['score'],b['score'])==points
        assert all(d['visible_tokens']<=8192 for d in (a,b))
        return x,a,b,x['source'],a['evidence'],b['evidence']

    def card(x,title,story):
        answers=[]
        for name in names:
            r=x['arms'][name]
            reader=next(c for c in r['requests'] if c['stage']=='reader')
            use=sum(c['tokens'] for c in r['requests'])
            reasons=' '.join(c['reason'] for c in r['judgments'].values())
            answers.append(f'''<p><b>{name} · {int(r["score"])} 分</b>　记忆 {r["visible_tokens"]:,} token，含检索、作答和判分共 {use:,} token</p>
<blockquote lang="en">{h(r['answer'])}</blockquote><p lang="en">{h(reasons)}</p>
<p class="fsNote">Reader <code>{reader["key"][:14]}</code></p>''')
        a,b=[x['arms'][n] for n in names]
        cards.append(f'''<div><span class="fsKey">{h(x["id"])}　/　{a["path"]} {int(a["score"])}　F8 {int(b["score"])}</span>
<h3>{title}</h3><p lang="en">{h(x["search_question"])}</p>{story}
<details><summary>实际回答、裁判理由和用量</summary>{''.join(answers)}</details></div>''')

    x,a,b,src,u,v=pair('life__叶明轩_q174',[7995,8622,9555],'Q8',(1,0))
    assert [src[k]['date'] for k in ('7995','8622','9555')]==['2025-07-10','2025-07-25','2025-08-16']
    assert 'that day' in src['7995']['text'] and 'birthday, August 16th' in src['8622']['text']
    assert 'happy birthday' in src['9555']['text'] and 'August 16' in a['answer']
    assert u['7995']['visible'] and v['7995']['visible']
    assert all(u[k]['visible'] and not v[k]['visible'] for k in ('8622','9555'))
    routes=a['routes']
    assert len(routes)==7 and all(q['query']==x['search_question'] for q in routes[:2])
    assert routes[3]['ranks']['8622']==2 and all(r['scope']=='both' for r in routes)
    def rank(r,key):
        return r['ranks'][key] or '—'
    rows=''.join(f'<tr><th>{h(r["query"]) if i>1 else ("原问首搜" if i==0 else "原问再查")}</th>'
                 f'<td>{rank(r,"7995")}</td><td>{rank(r,"8622")}</td><td>{rank(r,"9555")}</td></tr>'
                 for i,r in enumerate(routes))
    card(x,'改写找到生日的具体日期',f'''<pre>07 月 10 日  @7995  “那天”要什么礼物？
             ↓
07 月 25 日  @8622  8 月 16 日是你的生日
             ↓
08 月 16 日  @9555  儿子，生日快乐</pre>
<p>两组都找到第一条短信。F8 推断出是在说生日，没有找到哪一天。Agent 读了 {a["trace"]["expand"]["initial_tokens"]:,} token 的预览，用 birthday 等词再查，找回另外两条。7 月 25 日的原文排在最终窗口第 {u["8622"]["visible"]} 段。</p>
<details><summary>逐路排名 · 5 条改写与原问</summary><p>每列是同一段原文在各次查询中的名次。横杠表示没返回。</p>
<div class="fsX" tabindex="0" role="region" aria-label="生日题逐路结果"><table><thead><tr><th>搜索内容</th><th>@7995</th><th>@8622</th><th>@9555</th></tr></thead><tbody>{rows}</tbody></table></div></details>''')

    x,a,b,src,u,v=pair('long__ce6d2d27',[9,190,199,201],'AM8',(0,1))
    action=a['trace']['open']['action']
    assert action['operation']=='conflict' and action['addresses']=='@9 @190 @199'
    assert src['9']['date']=='2023-06-16' and 'Thursday' in src['9']['text']
    assert all(src[n]['date']=='2023-06-30' and 'Friday' in src[n]['text'] for n in ('190','199','201'))
    assert all(u[k]['visible'] and v[k]['visible'] for k in ('9','190','199','201'))
    assert all(u[k]['starred'] and v[k]['starred'] for k in ('9','190'))
    assert 'Thursday' in a['answer'] and 'Friday' not in a['answer'] and 'Friday' in b['answer']
    card(x,'调酒课的新旧说法都在，回答仍用旧日期',f'''<pre>06 月 16 日  @9    周四
06 月 30 日  @190  每周五
             @199  周五
             @201  周五</pre>
<p>检索 Agent 选了 <code>{h(action["addresses"])}</code>，操作为 <code>conflict</code>。Reader 读到的是整理后的原文。两边都给前两条标了星，四处说法也都可见。</p>
<p>两条星标在 Lite8 的第 {u["9"]["visible"]}、{u["190"]["visible"]} 段，在 F8 的第 {v["9"]["visible"]}、{v["190"]["visible"]} 段。Lite8 答周四，F8 说明两次说法的日期并采用周五。可以排除关键原文漏检，无法单凭这次作答区分段落位置、邻文与生成波动。下一步可固定其余原文，单独检验把更新前后的两句并排展示。</p>''')

    x,a,b,src,u,v=pair('life__于晓薇_q15',[5315,5316,5318],'Q8',(0,1))
    assert all(src[k]['date']=='2025-05-03' for k in ('5315','5316','5318'))
    assert 'go to bed early' in src['5315']['text'] and 'rest early' in src['5316']['text']
    assert all(not e['5315']['visible'] and e['5318']['visible'] for e in (u,v))
    assert v['5318']['starred'] and not u['5318']['starred'] and not u['5316']['visible'] and v['5316']['visible']
    assert 'rest early' in b['answer'] and 'generous' in b['judgments']['0']['reason']
    card(x,'改写保留了照片，却丢掉附近的备忘录','''<pre>05 月 03 日      Lite8     F8
@5315  日历        —       —
@5316  备忘录      —       有
@5318  到站照片    有      有★</pre>
<p>问孩子不适后家人做了什么。F8 以照片为中心补回邻段，读到了 @5316，里面写着母亲也想早休息。改写组仍能看到照片，却没有以它为中心补回备忘录，答信息不足。</p>
<p>另有一处判分争议。直接写了安排孩子早睡的日历两组都没读到。F8 没完整复述参考，裁判仍按宽松标准给分。可以核实邻段丢失，不能据此认定 F8 恢复了完整事件。</p>''')

    x,a,b,src,u,v=pair('life__于晓薇_q18',[3751,3787,4109,4395],'Q8',(1,0))
    assert src['3751']['date']==src['3787']['date']=='2025-03-27'
    assert 'global healthcare' in src['3751']['text'] and 'successfully set up' in src['3787']['text']
    assert 'April 1st' in src['4109']['text'] and 'first deduction has been executed' in src['4395']['text']
    assert all(u[k]['visible'] and v[k]['visible'] for k in ('3751','4109','4395'))
    assert not u['3787']['visible'] and v['3787']['visible']
    assert all('April 10' in arm['answer'] for arm in (a,b)) and 'March 27' in b['answer']
    card(x,'得分提高了，检索真的变好了吗？','''<pre>03 月 27 日  @3751  说已设全球医疗基金定投
             @3787  收到设立通知
04 月 04 日  @4109  回忆 4 月 1 日的扣款
04 月 10 日  @4395  亚洲医疗创新基金首次扣款</pre>
<p>问第一次开始医疗基金定投的日期。两组都看到了 3 月 27 日的自述和 4 月 10 日的扣款短信。F8 还看到了较早的设立通知，回答从 3 月 27 日开始，并交代了 4 月 10 日的另一笔。改写组只答了 4 月 10 日，与参考一致。</p>
<p>题面未指明是哪支基金，也未区分设立和首次扣款。保留原分。这个胜例不足以说明改写找回了之前欠缺的决定性证据。</p>''')

    return '''<details class="fsBox" id="fsPairedCases" open><summary>留出案例 · 检索改变了什么，Reader 实际用了什么</summary>
<p class="fsSub">从已判分的题中挑选四个例子解释机制，不能用来估计各类错误的比例。Lite8 和 F8 匹配了全部 711 个作答模板。每题每个不同请求只生成一次。@ 后是同一份可见档案的段号，★ 表示重点段。裁判歧义单列，保留原分。</p>
<div class="fsCards">'''+''.join(cards)+'</div></details>'
