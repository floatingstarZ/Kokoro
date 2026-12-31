"""Explanatory sections rendered next to closed measurements."""
from tables2 import *

def actions(p):
    d=p['panels']['D189'];k=p['panels']['K100']
    cols=['方法','开发相对 W2','选拔相对 W2','开发推理量','选拔推理量','结论']
    cat=[]
    for a in ('Ask','Auto','Flex'):
        u=d['effects'][a+'-W2']['core'];v=k['effects'][a+'-W2']['core']
        cat.append(row(a,delta(u['pp']),delta(v['pp']),integer(d['methods'][a]['details']['core']['online']),
                       integer(k['methods'][a]['details']['core']['online']),'挑战者' if a=='Ask' else '未晋级'))
    x=p['rule']
    body=tab('晋级判断',cols,cat)+textblock(
       '<p>候选须在开发和选拔两批都超过 W2，且两批的平均推理 token 都不超过 W2。三个候选都没能同时满足要求。按事前约定，按两批中较差的分差排序，选最靠前的 Ask 做一次验收，保留原来的 W2 建议。FlexF 与 Index 用于关闭对应模型动作。</p>'
       '<h3>程序如何从已有经验里选规则</h3>'
       '<p>先把每道开发题的回答、证据、调用和得分按同一问题对齐，按整份历史分成两折。'
       '第一折提出一次只加一个条件的程序，第二折检查代价和得分。第一轮保留了这样的规则，匹配词稀少且平均每条记录较短时尝试 Q8，其余宽读。'
       '第二轮没有编辑通过门槛。程序运行时只见问句和快照，不读历史答案。</p>'
       '<p>第二次试验允许同一种档案随问题变换策略。72 条规则中仅 1 条通过正向训练约束，'
       f'换折后相对 W2 从 {f(x["base"])} 降到 {f(x["validation"])}。整套留一时，LifeBench {delta(x["life"])} 分，BEAM {delta(x["beam"])} 分。'
       '这项增益没有跨套件复现，因此不为该候选追加模型预算。</p>'
       '<p>这项设计借鉴了 <a href="https://arxiv.org/pdf/2507.19457">GEPA</a> 的轨迹反馈和 <a href="https://arxiv.org/pdf/2605.23904">SkillOpt</a> 的有界改动与独立选择。'
       '这里使用确定性的程序枚举和既有实答回放。<a href="https://arxiv.org/pdf/2611.17068">MAPE</a> 和 <a href="https://arxiv.org/pdf/2611.11929">SoMem</a> 已经研究过记忆程序演化或自主组织与检索。</p>')
    return details('r2-research','自动研究 · 哪些规则通过了开发，为什么仍不升级',body)

def mechanics():
    text='''<div><h3>写入和查询</h3><pre>截止前的对话 / 文档
        ↓  程序保留原文与地址
只读文件 + SQLite FTS5
        ↓  BM25、时间、作者
程序选取初步证据
        ├─ 固定路径 ────────┐
        └─ 条件触发         │
           ↓               │
        Codex 改写查询      │
           ↓               │
        再检索并合并 ───────┘
                 ↓
          校验并回读原文
                 ↓
        Codex 回答，先封存
                 ↓
           单独评审与复算</pre></div>
<div><h3>谁在做决定</h3>
<p><b>W2</b> 由程序组合相关原文和用户时间线。尽可能保留较宽的上下文，模型只回答。</p>
<p><b>FlexF / Flex</b> 根据记录长度、角色和交错程度，在宽读、小档案重排和紧凑原文之间选择。交错记录走紧凑路径。Flex 允许 Codex 读短预览，提出新关键词，程序再次检索。FlexF 关闭这一步。</p>
<p><b>Index / Ask</b> 程序建立时间和作者目录，追溯“昨天”所指的日期、原始答复和邻近记录。Ask 在证据分散时允许一次模型补查，Index 只用程序。同题的原文外指令一致。</p>
<p><b>Auto</b> 从开发轨迹挑选规则，部分问题尝试短预览查询，其他问题宽读。它只参加选拔。</p>
<p class="r2Case">搜索和回答是隔离的 Codex 调用。补查时可以决定查询内容，是否给这次机会由程序决定。没有长驻助手或无限工具循环。套件适配器仍负责解析原始文件、设置可见时间和渲染回答格式。</p></div>'''
    return details('r2-methods','机制 · 从原始文件到 Agent 搜索与作答',textblock(text,'r2Split'))

def cases_html(p):
    dom='''<div><h3>LifeBench · “那边”是哪里</h3>
<p>开发题 q171 问 9 月对话中“那边”指哪座城市。W2 交付了 9 月 12 日提及天安门的第 10804 行，以及 15 日写明北京的第 10941 行，回答北京并得分。</p>
<p>Index、Ask 的证据都缺这两行。Index 也答对了北京，Ask 补查一次后表示材料不足。即使答对，也不能假设系统一定找回了关键原文。</p>
<p class="r2Case">可验证的改进是把同一件事中不同收件人的消息连起来，先核对后续明确地名，再判断原来的代词能否消解。</p></div>
<div><h3>LoCoMo · 12 月 4 日做了什么</h3>
<p>开发题 conv-49_q68 的证据在 12 月 5 日第 348 行，作者说的是“昨天”。两个紧凑版本都漏掉这行，日期目录把它带回，回答也正确。</p>
<p>另一位复核者另造 48 份英文档案。要求找全证据的 34 个案例中，新旧日期函数分别找齐 24 个和 18 个。剔除 5 份歧义探针后，其余 43 份档案中，无关或错误候选的数量从 181/208 变为 194/233。</p>
<p class="r2Case">日期只负责提名。还要检查主体、计划、取消与执行状态。这里单独测原文位置，未给合成案例打模型答题分。</p></div>'''
    html=textblock(dom,'r2Split')
    if p.get('examples'):
        for case in p['examples']:
            html+=textblock('<h3>'+escape(case['title'])+'</h3>'+''.join('<p>'+escape(t)+'</p>' for t in case['paragraphs']))
    return box('r2-cases','逐题复核 · 答对与找到原文是两项检查',html)
def speed(p):
    trs=[];note=[]
    for k,v in p['timing'].items():
        for main in ('FlexF','Flex'):
            old=v['summary'][main];new=v['summary']['fast'+main];r=v['paired']['fast'+main]
            title='开发小样' if k=='Unread45' else '留出'
            trs.append(row(main+' · '+title,str(old['n']),f(old['mean_ms']),f(new['mean_ms']),
                 f(old['p95_ms']),f(new['p95_ms']),f'{r["mean_saved_fraction"]:.1%}',str(r['faster'])))
        note.append(('开发小样' if k=='Unread45' else '留出')+' W2 均值 '+f(v['summary']['W2']['mean_ms'])+' ms')
    inside=tab('结构路由的离线耗时',['路径','题数','原均值','优化后','原 P95','优化后 P95','均值节省','更快题数'],trs)
    inside+=textblock('<p>原程序为选路多跑了一次全文检索。改为读取角色计数和长度后，再做被选中的检索。逐题核对搜索键、原文、顺序与 Reader 输入，保留原判断，省去未使用的特征。'
                     +'，'.join(note)+'。</p>')
    if 'Y528' in p['timing']:
        costs=p['timing']['Y528']['summary']
        t=[row(a,str(costs[a]['n']),*[f(costs[a][k]) for k in ('mean_ms','median_ms','p95_ms')])
           for a in ('W2','Index','Ask','FlexF','Flex')]
        inside+=tab('相同设备上的本地耗时',['留出 · 原路径','问题','平均 ms','中位 ms','P95 ms'],t)
        inside+=textblock('<p>从读取问题到生成 Reader 请求为止，模型补查直接读本地回执。目录减少了要交给模型的文字，程序本身可能更慢。这组计时没有叠加模型耗时，分位数也不能直接相加。</p>')
    if p.get('reuse'):
        trs=[]
        for key,info in p['reuse'].items():
            for kind in ('all','full','bounded'):
                if kind not in info:continue
                z=info[kind]
                name={'all':'全部触发','full':'全档扫描','bounded':'有日期范围'}[kind]
                trs.append(row(('开发剩余' if key=='dev' else '留出')+' · '+name,str(z['n']),f(z['base']['mean_ms']),
                           f(z['cache']['mean_ms']),f(z['round_saving_ms'][0]),f(z['round_saving_ms'][1]),f'{z["mean_fraction"]:.1%}'))
        inside+=tab('在同问内复用统计',['Q8 路径','题数','结构优化后','再复用统计','顺序一省时','顺序二省时','均值节省'],trs)
        inside+=textblock('<p>一次问题中重复使用同一份日期和词频统计，三次合并仍按各自的候选顺序进行。第二张表只测需要主动改写的题，每题交换先后次序复测。两表分母不同，节省比例不能相加。</p>')
    return details('r2-speed','离线提速 · 毫秒计时，核对原文和请求等价',inside+amortization(p)+textblock('<p class="r2Case">以上均为本地单进程热缓存回放，包含文件与归档校验，不含真实模型等待或建库。原始实测没有套用优化后的时间。</p>'))
def cutoffs(p):
    counts=p.get('cutoff',{})
    rows=[]
    for sx,title in [('D189','开发'),('K100','选拔'),('Y528','留出'),('Z200','另取'),('all','公开全集')]:
        if sx not in counts:continue
        v=counts[sx]
        def result(source):
            return f'{v.get(source+"_hit",0)} / {v[source+"_n"]}' if source+'_n' in v else '—'
        rows.append(row(title,result('upstream'),result('W2') if sx!='all' else '—',result('Ask') if sx!='all' else '—'))
    inside=textblock('<p><a href="https://huggingface.co/datasets/bowen-upenn/PersonaMem-v1/blob/64a41973538dccd37a0454bf1420ce04a1d6293e/README.md">原始任务</a>按指定位置截断用户历史。'
        '<a href="https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/personamem.py#L235-L241">这版 AMB</a>按会话起点选文档，一段会话可能跨过截止点。我们检查检索文本中是否有连续 32 个词只出现在同一用户的后续消息中，排除截止前和完整题面已出现的串，不跨源消息拼接。</p>')
    inside+=tab('时间边界核查',['PersonaMem','公开回放','W2','Ask'],rows)
    inside+=textblock('<p>第二位复核者按另一种方法核查开发题，16/29 份公开回放含至少 512 字符的整条截止后消息，涉及 6 份历史，W2 为 0/29。未命中长串也不能排除短串或改写。这里没有证明这些消息改变了答案，更不能从命中数推算得分偏差。</p>')
    return box('r2-boundary','PersonaMem · 回放中可见截止后的原文',inside)
def standard(p):
    if not p.get('z'):return ''
    q=p['z'];rows=[]
    for s in CORE:
        d=q['suites'][s];e=d.get('pair')
        rows.append(row(SNAME[s],str(d['n'])+' / 40',f(d['file_all']),f(d.get('file')),f(d.get('archive')),
                   delta(e['pp']) if e else '—',ci(e) if e else '—',duo(e) if e else '—'))
    inside=tab('同标准 Reader 的逐套配对',['套件','配对','W2std 全部','W2std 配对','Hindsight 回放','分差','95% 区间','胜 / 平 / 负'],rows)
    inside+=textblock('<p>另外取 200 题，双方都用官方 AMB Reader 模板和相同模型，不加方法专属指令。'
        '本组比较的是固定宽读的标准提示版本 W2std。Index 和 Ask 没有参与本组。'
        f'核对了 {q["prompts"]["pairs"]} 对实际请求，只有证据槽内容不同。W2std 的五套本地宏均为 {f(q["local_core"])}。Persona 归档已隔离，没有五套对比分差。</p>'
        '<p>这里比较的是给定证据后的作答。上游保留、历史时点、问题改写和检索预算无法全部还原。LoCoMo 的日期参照与 BEAM 的 single-query 模式尤其需要注意。Hindsight 的写入与检索成本未知。</p>')
    beam=q['suites']['beam']['pair']
    assert beam['interval'][0]>0 and all(q['suites'][s]['pair']['interval'][0]<=0 for s in ('long','locomo','life'))
    inside+=textblock(f'<p>BEAM 的分差为 {delta(beam["pp"])} 分，区间 {ci(beam)}。其他三套区间包含零。'
                      '四套是预先保留的逐项诊断，不选择其中一项作为新的主检验。下方按实际交付长度拆分。</p>')
    costs=[]
    for s,t in q['suites'].items():
        if not t['n']:continue
        x=t['reader']['file'];y=t['reader']['archive']
        costs.append(row(SNAME[s],integer(x['online']),integer(y['online']),integer(x['tokens']),integer(y['tokens']),f(x['p95']),f(y['p95'])))
    inside+=details('r2-stand-cost','同题 Reader 用量与模型耗时',tab('同题使用成本',['套件','W2std 输入输出','回放输入输出','W2std 含评审','回放含评审','W2std P95 秒','回放 P95 秒'],costs))
    return box('r2-standard','另一组新题 · 固定 Reader 比较不同证据',inside)
def footnotes(p):
    share=p['traffic'].get('Y528',{}).get('overlap')
    overlap=''
    if share:
        n=sum(v['same_k_prefix'] for v in share.values())
        overlap=f' 其中 {n} 道核心题与选拔组共享可见前缀。'
    text='<h3>问题边界</h3><p>主要留出由五套各 80 题、MEME 六个新情境的 72 问和 MAB 十四个来源的 56 问组成。核心排除旧问答、规范化检索串和开发用户。260/400 题与之前的非开发材料共用可见历史，Long 中 73/80 题做过旧检索校准。'+overlap+' MEME 有 64 个重复模板，MAB 共享 10 个开发用户键。新题成绩不能直接推到新用户。</p>'
    text+='<h3>评测和成本</h3><p>Codex 搜索与作答使用 GPT-6-Luna，Judge 使用 GPT-6.1-Sol，均为 high、临时隔离会话。Persona 用选项匹配，BEAM 逐题平均细则。逐项保存检索、推理、判分和原始请求响应。所有回答封存后才能判分。文件侧按题提供当时可见的原文，建库过程不调用模型。每批共享八路并发。</p>'
    if 'usage' in p:
        d=p['usage'];stats=d['stages'];logical=sum(v['logical'] for v in stats.values())
        actual=sum(v['attempts'] for v in stats.values());old=sum(v.get('old',0) for v in stats.values())
        line=f'从开发到 Y 累计 {integer(logical)} 次逻辑引用。复用 {old} 个前轮请求键，实际新增 {integer(actual)} 次调用，已知用量 {integer(d["total"]["totalTokens"])} token。'
        text+='<p>'+line+' 同批及跨批的重复请求都只执行一次。另取 Z 的消耗独立记录。</p>'
        for batch in ('K100','Y528'):
            t=p['timeline'][batch];u=p['physical'][batch]
            text+=f'<p>{batch} 用时 {t["seconds"]/60:.1f} 分钟。实际搜索、作答、评审分别为 '+ ' / '.join(str(t['physical'].get(k,0)) for k in ('search','reader','judge'))+f' 次，共 {integer(u["total"]["totalTokens"])} token。</p>'
    if 'z' in p:
        u=p['z']['cost']
        text+=f'<p>另取 Z，实发作答 {u["stages"]["reader"]["attempts"]} 次，评审 {u["stages"]["judge"]["attempts"]} 次，合计 {integer(u["total"]["totalTokens"])} token。公开证据一侧未计入历史建库和检索。</p>'
    if 'cap_check' in p:
        gate=p['cap_check']
        text+=f'<p>开发、选拔和两组正式评估实发共 {integer(gate["attempts"])} 次。核对了 {gate["readings"]} 次额度读取记录与 {gate["lanes"]} 个并发槽。槽位内未发现请求重叠。</p>'
    if 'window' in p:
        c=p['window']['controller']
        assert 'cap_check' in p
        count=p['cap_check']['attempts']+c['calls']
        text+=f'<p>以上统计为正式问答与对照。随后追加的 45 道开发选路单列，另查额度 {c["admissions"]} 次，实发 {c["calls"]} 次。两部分合计 {integer(count)} 次新增调用。</p>'
    text+='<h3>异协议外部参考</h3><p><a href="https://benchmarks.hindsight.ai/benchmarks">官方榜单</a> · <a href="https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f/outputs">AMB 归档 9905feb</a>。Hindsight 原分使用 Gemini 3.1 Pro Preview 回答和 Gemini 2.5 Flash-Lite 判分。公开同题原分与同一 Codex 阅读公开证据的回放分分开报告。两者均不能直接给出同协议公开排名。</p>'
    return details('r2-checks','样本、模型、实际消耗和参考来源',textblock(text))

def amortization(p):
    r=[]
    units=[]
    notes=[]
    for phase,b in p['postings'].items():
        v=b['summary']['all']
        name='开发' if phase=='dev' else '留出'
        repay=v['break_even_per_view']
        units.append(row(name,str(v['views']),str(v['n']),f(v['storage_bytes']/1e6),
                        f(v['build_ms']),str(repay) if repay is not None else '无法回本',sign(v['net_ms']),
                        str(b['net_positive'])+' / '+str(v['views'])))
        for k,detail in [('all','全部'),('full','全档扫描'),('bounded','日期范围')]:
            if k not in b['summary']:
                continue
            d=b['summary'][k]
            r.append(row(name+' · '+detail,str(d['n']),f(d['reference']['mean_ms']),f(d['indexed']['mean_ms']),
                         f(d['reference']['p95_ms']),f(d['indexed']['p95_ms']),
                         sign(d['rounds_ms'][0]),sign(d['rounds_ms'][1])))
        notes.append(f'{name}组核验 {b["merges"]} 次候选合并，{b["middle"]}/{v["n"]} 题中间排序与首批不同。')
        if not v['replicated'] or v['net_ms']<=0:
            notes.append(f'{name}组没有同时达到两轮提速、扣掉建库后仍省时的要求。')
    info='<h3>额外建一份倒排索引，问多少次能回本</h3>'
    info+='<p>日期排序原来要扫描消息正文。为每份可见历史先存好每个词出现的原文行号，提问时只读对应列表。前后都已做同问复用。逐次确认候选、顺序、原文与模型请求完全相同。</p>'
    body=textblock(info)+tab('倒排索引和同问复用的热缓存对照',['范围','问题','原均值','加索引','原 P95','新 P95','轮一省时','轮二省时'],r)
    body+=tab('建库回本',['批次','快照','问题','额外 MB','建库 ms','回本问数 / 快照','全组净省 ms','回本快照数'],units)
    body+=textblock('<p>'+''.join(notes)+'</p><p class="r2Case">均值、P95 与节省均以毫秒计。用每份快照的平均建库时间除以平均单题节省量，向上取整。只适用于同一快照重复使用且题型相近的情况。更新历史后这里重建索引。最后一列按每份快照实际请求数核算。</p>')
    return body

def navigation_result(p):
    titles = dict(BM25='BM25',Adjacent='相邻行交错',Links='人工 Links',Ranks='只看两路排名',
                  Single='加单行信息',Context='再加邻近上下文')
    body = textblock('<p>把文件系统当成可以学习的搜索工具。训练时，一道开发题对应一组应该看见的原文。程序让这些行排到其他候选之前，每题总权重相同，不使用答案、评语或套件名。三个线性排序器分别看到排名、本行以及邻近多轮特征。人工规则把关键词、时间、作者和回复位置合在一起。</p>'
        '<p>在同一份原文上以相同规则逐行装入预算。每列给出<b>三套全部标注原文可见率的等权均值</b>，百分数越大越好。固定前 20 行可以控制行数，后三列限制 token，各方法实际读入量仍可能不同。</p>')
    score = []
    claims = []
    for name in ('dev','Y528'):
        if name not in p['navigation']:
            continue
        experiment = p['navigation'][name]
        view = experiment['results']
        title = '开发折外' if name=='dev' else '新题'
        for a,s in titles.items():
            w = view['4096'][a]
            score.append(row(title+' · '+s,*[f(view[cap][a]['rate']) for cap in ('first20','2048','4096','8192')],
                           integer(w['mean_tokens']),*[str(w['details'][suite]['complete'])+' / '+str(w['details'][suite]['n'])
                                                     for suite in ('long','locomo','life')]))
        r=view['4096']
        d=r['differences']['Links']
        n=r['Context']['n']
        extra=100*(r['Context']['mean_tokens']/r['Links']['mean_tokens']-1)
        note=''
        if d['interval'][0]<=0<=d['interval'][1]:
            note+='区间含零。'
        if extra>5:
            note+='多读超过 5%，需要排除长度影响。'
        if sum(v['delta']>0 for v in d['by'].values())<=1:
            note+='没有跨两套改善。'
        claims.append(f'<p>{title}可定位 {n} / {88 if name=="dev" else 240} 题。主诊断固定 4,096 token，带上下文的排序相对人工 Links 为 {delta(d["pp"])} 分，区间 {ci(d)}，胜 / 平 / 负为 {duo(d)}，实际原文用量变化 {sign(extra)}%。{note}</p>')
    body+=tab('文件原文来源覆盖率',['条件与排序','前 20 行','2,048','4,096','8,192','4K 平均 token','4K Long','4K LoCoMo','4K Life'],score)
    body+=textblock(''.join(claims)+'<p class="r2Case">开发折外按整份历史留出。模型权重和测试代码在读取新题的判分、标注和证据前锁定。该试验只检查检索，表内没有新增 Reader 调用。右侧三列为找全题数 / 可定位题数。</p>')
    return details('r2-rank','学习排序 · 同样的原文预算下，能多找回几条证据',body)

def deferral(p):
    rows=[]
    for name, trial in p['deferral'].items():
        for mode in ('Ask','W2'):
            r=trial['methods'][mode]
            c=r['counts']['all'];f0=r['simulated'];base=r['full']
            rows.append(row(('开发' if name=='Days189' else '留出')+' → '+mode,
                        str(c['n']),str(c['trigger']),str(c['used']),duo(c),delta(r['effect']),delta(r['expected']),
                        integer(f0['online']),integer(base['online']),integer(f0['tokens']),f(f0['p95']),
                        str(f0['search'])+' / '+str(f0['reader'])))
    h=['从 Index 起步','题数','提到缺信息','二次执行','胜 / 平 / 负','相对 Index','等量随机期望',
       '两阶段推理','直接用后者','含评审','推理 P95','查 / 答次数']
    body=textblock('<p>先让 Index 作答。只用第一份答案的文字，找出明确提到缺少信息、无法确定或无法核实的回答。这可能是正确拒答，也可能只是对某个细节保留意见。'
        '在已触发的题上，假设改用原来保存的另一条独立执行。Ask 还要求允许主动检索，否则不发生第二次动作。</p>')
    body+=tab('回答后再搜的回放估计',h,rows)
    body+=textblock('<p>得分相对最初的 Index，以五套等权分差表示。等量随机期望按每套有可用动作的题随机选同样多次，取其平均增益。'
        '两阶段用量已计首答，费用列为每题平均 token，P95 为两次串行模型秒数。第二次使用既有独立请求，没有把缺口传给新模型。这里没有重试题目或替换正式得分。</p>')
    observed=[]
    for batch,g in p['gaps'].items():
        for a in ('W2','Index','Ask'):
            c=g['groups'][a]['all']
            observed.append(row(('开发' if batch=='Days189' else '留出')+' · '+a,
               *[str(c[key]) for key in ('n','wrong','missing_wrong','both_wrong','trigger','trigger_right')]))
    body+=textblock('<h3>自述缺信息能抓住多少缺证错误</h3><p>在三套能定位原文的题上，先查答案是否错误，再查标注有没有给全。第四个数字是前两项都满足且答案文本表达过不确定的题数。末列给出正确答案也会触发的题数。</p>')
    body+=tab('缺失和自报不确定的交集',['方法','可核','答错','错且未给全','错且未给全且触发','全部触发','触发却答对'],observed)
    return details('r2-defer','答完再决定是否补查 · 已有轨迹回放',body)


def detailed_cases(p):
    d=p['development_examples']
    t=d['cases']['payment']
    m=d['cases']['speaker']
    names=['首次查原问题','扩展查原问题','4S 店 + 手机支付','车辆服务 + 十二月','4S 店 + 已付金额',
           '保养 + 移动支付 + 交易','年度保养 + 服务费用']
    scores=[]
    for method in ('Index','Ask','W2'):
        x=t[method]
        scores.append(row(method,str(x['model_search']),integer(x['memory']),integer(x['tokens']),
                          '3,500 与 1,200' if method=='Ask' else '缺少实付金额',str(x['score'])))
    body=textblock('<h3>开发 · LifeBench 车辆续保款</h3>'
        '<p>用户问十二月去 4S 店时做了什么、手机大约付了多少钱。两项交易分开记，@14750 是续保 3,500 元，@14751 是保养 1,200 元。'
        '题目标注指向续保。Index 看到了完成服务的记录，无法确定实付金额。W2 读到的原文更多，也漏掉了这两行。</p>')
    body+=tab('车辆服务三种答法',['方法','模型搜索','记忆 token','总推理 token','回答摘意','给分'],scores)
    body+=textblock('<p>Ask 先按原问题查一次，Codex 看预览后补充五组关键词。程序再执行一次较宽的原问题查询以及五路改写。表内数字为对应原文在该路的名次，横线表示未进入该路的候选窗口。检索程序共查七次，模型只负责一次改写。</p>')
    body+=tab('同一主动搜索中的七路返回',['搜索词摘意','候选数','续保通知 @14750','保养通知 @14751'],
          [row(n,str(v[0]),str(v[1] or '—'),str(v[2] or '—')) for n,v in zip(names,d['routes'],strict=True)])
    body+=textblock('<p class="r2Case">这道题的有用变化是把付款渠道和交易事件纳入检索。它不证明七路都必要。要单独归因给某一路，需要移除该路再重做检索与回答。</p>'
        '<h3>开发 · LoCoMo conv-43_q86，原文中的说话人与提问不同</h3>'
        f'<p>题面问 John 在线通话时分享了什么。实际第 90 行是 Tim 报告自己刚和一位读者通话、讨论书中的角色。'
        f'Index 和 W2 都给到了这行。Index 的 {integer(m["Index"]["memory"])} 个原文 token 足以纠正人名并回答角色话题，裁判给 1 分。'
        f'W2 扩到 {integer(m["W2"]["memory"])} 后答成篮球比赛，给 0 分。Index 表达了关于 John 的信息不足，这种保留意见会误触发再次宽读。</p>'
        '<p class="r2Case">原题的主语和原文有冲突，作为数据歧义记录，按原协议保留得分。两次回答无法识别长度、附加材料和随机性的独立效应。</p>')
    return details('r2-trace','七路检索实例与一处退化 · 从候选名次看原始回答',body)

def session_budget(p):
    sample = []
    for n,v in p['session'].items():
        d=v['groups']['all']
        b=d['bytes'];c=d['tokens']
        sample.append(row('开发' if n=='Days189' else '留出',str(d['n']),
                      integer(d['reused'])+' / '+integer(d['preview']),integer(d['sent']),
                      integer(b['normal_total']),integer(b['delta_total']),
                      f'{1-b["delta_total"]/b["normal_total"]:.1%}',f'{1-c["delta_total"]/c["normal_total"]:.1%}',
                      str(c['longer'])))
    text=textblock('<p>同一个 Agent 继续追查时，已在当前工作区读过的原文可以只传一个地址。'
        '在实际有模型补查的题上，从搜索的原始请求恢复预览。文件内容、时间截点、权限范围和前一个包都相同时，整行复用，恢复次序和星号，再逐字比对真实 Reader 请求。</p>')
    text+=tab('保留同问原文的传输量',['阶段','补查题','重复行 / 预览行','最终行','整包字节','引用字节','字节降幅','估算 token 降幅','引用更长题数'],sample)
    text+=textblock('<p>比较相同格式的 JSON 传输，分母为预览加最终包，按 cl100k 估算。实际评测是两个独立模型会话。恢复后的 Reader 输入一字未变，因此<b>实际模型 token 节省为零</b>。复用地址减少了程序间传输。要减少模型输入，还需在共享上下文中验证模型能否正确引用旧行。</p>'
        '<p class="r2Case">离线接口只允许 Agent 按词搜索、展开本次收到的同文件地址和主动停止。额度限制仅计原文及其行标，工具封装另计。未接入日用会话。</p>')
    return details('r2-session','同一问题继续查 · 哪些原文已经在轨迹里',text)

def public_protocols():
    refs = [
        row('<a href="https://memoryhub.ai/benchmark/">MemoryHub</a>','LongMemEval','96.0% 单跑 · 96.6% 多数票','产品公布，500 题，maj@5 另计'),
        row('<a href="https://github.com/maximem-ai/memory_and_context_eval_harness">Synap</a>',
            'LongMemEval-S','95.6% · 478/500','公开脚本，Gemini 3.8 Flash 作答'),
        row('<a href="https://arxiv.org/abs/2612.04831">LongMemOS</a>',
            'LongMemEval-S','95.4% · 477/500','论文报告，零模型写入'),
        row('<a href="https://arxiv.org/pdf/2607.03726#page=7">SelfMem 表 1</a>',
            'BEAM 100K','0.504 均分 · 59.00% 通过','阈值通过率和连续均分分开')
    ]
    return details('r2-public','其他公开高分与指标口径',
        tab('异协议参考',['来源','任务','作者或产品方报告','复核边界'],refs)+
        textblock('<p>2026-12-31 核查。此表只摘录有原始网页或论文支持的报告，未复现这些服务。不同模型、检索时点、预算、评分器和重复次数会影响结果。'
        '<a href="https://arxiv.org/abs/2610.24671">原始历史检索对照研究</a>也强调输入预算会改变比较结果。不能拿各列最高数值拼出一个真实存在的方法。</p>'))


def sensitivity(p):
    if p['preview']:
        return ''
    pairs=p['sensitivity']['pairs']
    items=[]
    for k,v in sorted(pairs.items(),key=lambda item:item[1]['tail']):
        items.append(row(k.replace('-',' 减 '),delta(v['pp']),delta(v['exclude_persona']),
                         ' / '.join(str(v[d]) for d in ('positive','zero','negative')),
                         f'{v["tail"]:.4f}',f'{v["holm"]:.4f}'))
    intro=textblock('<p>已读完成绩后，额外检查挑最高分的风险。把同套每份历史下所有题的分差相加，整份历史一起随机交换正负，精确计数。这里假设各历史独立且在无差异时可交换，方法没有随机分派，假设未必成立。</p>')
    inside=tab('留出组的十种配对',['对照','核心分差','去掉画像','正 / 零 / 负历史数','双侧 p','Holm 校正后'],items)
    body=textblock('<p>按五行之间的十项比较一起做 Holm 校正。没有一项低于 0.05。未计开发尝试，不能替代原定的唯一主检验。“去掉画像”仅是 Y 的四套子集，不与另取的标准 Reader 组混算。</p>')
    return details('r2-sensitivity','挑出最高分后，十种配对还能说明什么',intro+inside+body)


def bounds(p):
    if p['preview']:
        return ''
    rows=[]
    for name,v in p['bounds'].items():
        a,b=name.split('-')
        totals=[sum(t[k] for t in v['by'].values()) for k in ('wins','losses')]
        rows.append(row(b+' → '+a,str(totals[0]),str(totals[1]),delta(v['upside']),delta(v['downside']),
                        delta(v['upside']+v['downside'])))
    body=textblock('<p>假设可以事先知道哪一条路径会多得分，每题只在严格提高时才换路，看看已有答案还能留下多少空间。表中同一道题只比两份固定回答，分值按留出组五套等权。真实程序拿不到这些信息。</p>')
    body+=tab('按已知分数择优的上界',['从原路切到另一条','提高题数','下降题数','只切到更好时','其余损失','全部切换'],rows)
    body+=textblock('<p>只调是否改写查询，能保住的增益很少。紧凑目录与宽读则保留了更多不同的正确答案。后续可让 Agent 指出缺哪段原文，再打开同轮或相邻记录。此表没有执行新策略，不能给新的模型或改写方式设上限。</p>')
    return details('r2-bounds','只优化触发时机，现有回答还有多大空间',body)


def window_check(p):
    if 'window' not in p:
        return ''
    d=p['window']
    items=[]
    names={'Index':'固定目录','W2':'固定宽读','program':'比较新增词','agent':'Agent 看差异'}
    for name,text in names.items():
        a=d['methods'][name]
        c=a['counts']
        u=a['fees']
        m=a['macro']
        items.append(row(text,str(c['switch']),f(m['grade']),delta(m['gain']),duo(c),
                         delta(m['random']) if name in ('agent','program') else '—',
                         integer(u['online']),integer(u['tokens']),f(u['p95']),str(u['search'])+' / '+str(u['reader'])))
    intro=textblock('<p>只用原开发 45 问，先实际检索两种窗口。各取一小段双方共有、目录独有、宽读独有的原话。'
        'Agent 只看检索问句和这些原文，自主决定保留目录或改用宽读。廉价程序比较各自多覆盖的问题词数量。'
        '选择前封存两路原文与决策程序，全部选完再复用相应 Reader 和 Judge 的原始执行。</p>')
    result=tab('开发窗口决策',['路径','宽读次数','核心分','相对目录','胜 / 平 / 负','随机切换期望','推理 token','含评审 token','推理 P95 秒','查 / 答次数'],items)
    c=d['controller']
    v=d['methods']['agent']
    note=textblock(f'<p>新发 {c["calls"]} 次决策，共 {integer(c["physical"]["totalTokens"])} token。'
        f'其余 {d["n"]-c["calls"]} 问没有可展示的宽读独有行，直接保留原路。准备两份原文和差异预览的本地均时约 {f(d["prepare_ms"]["mean_ms"])} 毫秒。'
        f'两条原路径有 {d["templates_same"]}/{d["n"]} 问的原文外指令一致。表内是包含选路、阅读和评审的逻辑成本，均耗按题计算。随机期望按各套可选题等量切换。</p>'
        f'<p>Agent 选了 {v["counts"]["switch"]} 次宽读。其中 BEAM 相对目录 {delta(v["by"]["beam"]["gain"])} 分，LifeBench {delta(v["by"]["life"]["gain"])} 分，各只有 9 题。两种选择都没有提高核心分，按事前门槛停止，未扩大到余下 104 问。这里用过的开发题无法充当新验收。</p>')
    return box('r2-window','开发小样 · Agent 看过差异再选阅读范围',intro+result+note)


def volume(p):
    if 'length' not in p:
        return ''
    tr=[]
    for s in CORE:
        if s not in p['length']:
            continue
        v=p['length'][s]
        for k,title in [('shorter','文件不长于回放'),('longer','文件更长')]:
            t=v[k]
            if not t['n']:
                continue
            tr.append(row(SNAME[s]+' · '+title,str(t['n']),integer(t['file']),integer(t['public']),
                          delta(t['pp']),duo(t),str(t['histories'])))
    table=tab('同一 Reader 的原文长度分组',['分组','题数','文件原文','回放原文','文件减回放','胜 / 平 / 负','历史数'],tr)
    note=textblock('<p>逐题对实际交付的原文按 cl100k 计数。LongMemEval 和 LoCoMo 的全部配对题，文件给出的原文都不比回放长。LifeBench 全部更长，无法隔离多读的影响。'
                   'BEAM 的两组各 20 问，都有正向分差。长度跟题型和文档难度有关，这种事后分组未控制预算，不能代替同上限重新抽取证据。</p>')
    return details('r2-volume','文件是否只是给了更多原文',table+note)
