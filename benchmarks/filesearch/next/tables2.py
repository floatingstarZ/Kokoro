"""Presentation layer for aggregate results. Only rendered snapshots are attached to the local website."""
from html import escape
from rollup import *
from itertools import chain
from pathlib import Path
import csv,io
N=Path(__file__).resolve().parent
HEADS={'Y528':'留出验收','K100':'阶段选拔','D189':'开发回放'}
SNAME={**LABEL,'long':'LongMemEval','replay':'PersonaMem','mab':'MAB','all':'本批全部'}
ORDERED=['Y528','K100','D189']
def f(x):return '—' if x is None else f'{x:.2f}'
def integer(x):return f'{round(x):,}'
def sign(x):return (f'{x:+.2f}'.replace('-','−') if abs(x)>.00001 else '0.00')
def delta(x):
    color='r2Pos' if x>.000001 else 'r2Neg' if x<-.000001 else 'r2Neutral'
    return f'<span class="{color}">{sign(x)}</span>'
def duo(v):return ' / '.join(map(str,(v.get('win',0),v.get('tie',0),v.get('loss',0))))
def ci(r):
    l,h=r['interval']
    return '['+sign(l)+', '+sign(h)+']'
def tab(name,headers,rows,cls=''):
    head=''.join(f'<th scope="col">{v}</th>' for v in headers)
    return (f'<div class="fsX" tabindex="0" role="region" aria-label="{escape(name)}"><table class="{cls}">'
            f'<thead><tr>{head}</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>')
def row(title,*cells,attrs=''):
    return f'<tr {attrs}><th scope="row">{title}</th>'+''.join(f'<td>{v}</td>' for v in cells)+'</tr>'
def box(id_,title,inside,foot='',actions=''):
    return (f'<section class="fsBox" id="{id_}"><div class="fsBar"><h2>{title}</h2>{actions}</div>'+inside+
            (f'<p class="fsSub">{foot}</p>' if foot else '')+'</section>')
def details(id_,title,body):
    return f'<details class="fsBox" id="{id_}"><summary>{title}</summary>'+body+'</details>'
def textblock(body,extra=''):
    return f'<div class="r2Body {extra}">'+body+'</div>'
def line(name,value):
    return f'<div><span>{name}</span><strong>{value[0]}</strong><span>{value[1]}</span></div>'
def lead(study,rec):
    d=rec['methods'];a=d['Ask'];b=d['W2'];c=a['costs'];w=b['costs']
    x=rec['effects']['Ask-W2']['core'];hot=a['details']['core']['n']
    title={'D189':'开发题中选择检索策略','K100':'六种方法按同一批新题选拔','Y528':'锁定后一次验收'}[study]
    return '<div class="r2Lead">'+''.join([
        line(title+f' · 核心 {hot} 题 · Ask 相对 W2',
             (sign(x['pp'])+' 分',f'按 {x["hist"]} 份历史配对，95% 区间 {ci(x)}')),
        line(f'平均总 token · 全部 {c["n"]} 题',(integer(c['tokens']),f'W2 为 {integer(w["tokens"])}，少用 {100*(1-c["tokens"]/w["tokens"]):.1f}%')),
        line('查询与回答 · 模型 P95',(f(c['p95'])+' 秒',f'W2 为 {f(w["p95"])} 秒，Ask 额外搜索 {c["search"]} 次'))])+'</div>'

def matrix(study,rec,p):
    d=rec['methods'];suites=[s for s in SUITES if s in d['W2']['scores']]
    def scoreline(a):
        m=d[a];name=a+'<small>'+DESCRIPTION[a]+'</small>'
        style='fsMark' if a=='W2' else ''
        return (f'<tr data-r2-arm="{a}" class="{style}"><th scope="row">{name}</th><td class="fsCore">'+f(m['scores']['core'])+'</td>'+
                ''.join(f'<td>{f(m["scores"][s])}</td>' for s in suites)+'</tr>')
    records=[scoreline(a) for a in ORDER if a in d]
    footer='先在每套内按题平均，再将前五套等权平均。BEAM 先对每题细则求均值。'
    if 'meme' in suites:
        m=d['W2'];n=m['details']['meme']['n'];valid=m['graded']['meme']
        footer+=f'右侧两项单列。MEME 共 {n} 问，{n-valid} 个前测只参与门控，{valid} 个后测按六任务宏均。MAB 按十四来源、四能力聚合。'
    if study=='Y528' and 'public' in p:
        for mode,title in [('matched','同题 400'),('full','全量 5,032')]:
            r=p['public']
            cells=[f(100*r['summary'][s][mode]) if s in CORE else '—' for s in suites]
            records.append(row('Hindsight<small>'+title+' · 原分 †</small>',f(r['means'][mode]*100),*cells,attrs='class="r2Ref"'))
        footer+=' † 公开原分使用其他 Reader 与 Judge，Persona 存在截止风险。两行都只作背景。'
    footer+=' PersonaMem 各本地方法的原始字母匹配率与正式分数一致。'
    if study=='D189':footer+=' Auto 由已实测动作逐题回放，开发分数含选优偏差。'
    if study=='K100':footer+=' 每套 20 道题，用于选拔。没有候选通过升级门槛。'
    h=['方法','核心均分']+[SNAME[s]+'<small>n = '+str(d['W2']['details'][s]['n'])+'</small>' for s in suites]
    return box('r2-scores-'+study,'各方法实测成绩',tab('各套得分',h,records,'fsMatrix'),footer,
               '<span>单位为分 · 满分 100</span>')
def bar(d,extent):
    y=d['pp'];l,h=d['interval'];x=lambda v:50+v/extent*50
    cls='r2Pos' if y>1e-6 else 'r2Neg' if y< -1e-6 else 'r2Neutral'
    return (f'<div class="r2Axis {cls}" aria-hidden="true"><span style="left:{min(x(y),50):.3f}%;width:{abs(x(y)-50):.3f}%"></span>'
            f'<b style="left:{x(l):.3f}%;width:{max(.15,x(h)-x(l)):.3f}%"></b></div>')
def effects(study,rec):
    d=rec['methods'];v=rec['effects']
    keys=['Ask-W2','Ask-Index','Flex-FlexF']+[k for k in v if k not in ('Ask-W2','Ask-Index','Flex-FlexF')]
    panels='';opt=''
    for i,k in enumerate(keys):
        a,b=k.split('-');measures=v[k]
        opt+=f'<option value="{k}">{a} 减 {b}</option>'
        limit=max(1,math.ceil(max(abs(z) for m in measures.values() for z in m['interval'])))
        def data(s):
            x=measures[s]
            return row(SNAME[s],f(d[a]['scores'][s]),f(d[b]['scores'][s]),delta(x['pp']),bar(x,limit),
                       ci(x),duo(x),str(x['hist']),attrs=f'data-r2-effect="{s}"')
        lines=[data(s) for s in ('core',*CORE)]
        headers=['核心与分项',a,b,'分差',f'−{limit}　←　0　→　+{limit}','95% 区间','胜 / 平 / 负','历史数']
        msg='配对重抽整份历史 10,000 次。色块表示分差，横线表示区间。'
        x=measures['core'];exc=x['leave_suite']
        msg+=f' 依次去掉一套，剩下四套的均分差在 {sign(min(exc.values()))} 到 {sign(max(exc.values()))} 分之间。'
        detail=''.join('<span>'+SNAME[s]+' '+sign(exc[s])+'</span>　' for s in CORE)
        panels+=(f'<div data-r2-pair="{k}"'+(' hidden' if i else '')+'>'+
                 tab('同题配对差值',headers,lines,'r2Delta')+f'<p class="fsSub">{msg}</p><p class="fsSub">去掉各套后　{detail}</p></div>')
    policy='只有留出组 Ask 减 W2 是主检验。其他比较用于定位差异。核心按原始分值平均，胜负按题计数，部分得分可能让两者方向不同。'
    return box('r2-diff-'+study,'同题得失',panels,policy,
               '<label>选择对照<select data-r2-picker>'+opt+'</select></label>')
def fees(study,rec):
    d=rec['methods'];choices=['all']+[s for s in ('core',*SUITES) if s in d['W2']['details']]
    sections='';options=''
    for ix,field in enumerate(choices):
        rows=[]
        for a in ORDER:
            if a not in d:continue
            c=d[a]['costs'] if field=='all' else d[a]['details'][field]
            lines=' / '.join(integer(c[n]) for n in ('search','reader','judge'))
            rows.append(row(a,integer(c['online']),integer(c['tokens']),f(c['p95']),f(c['withjudge_p95']),
                f((c['search']+c['reader'])/c['n']),lines,integer(c['memory']),attrs='data-r2-fee="'+a+'"'))
        options+=f'<option value="{field}">{SNAME[field]} · {c["n"]} 题</option>'
        headers=['方法','推理 token','含评审 token','推理 P95<small>秒</small>','含评审 P95<small>秒</small>','推理调用 / 题','搜索 / 作答 / 评审<small>调用总次数</small>','原文 token<small>估计</small>']
        sections+='<div data-r2-cost-scope="'+field+'"'+(' hidden' if ix else '')+'>'+tab('分方法开销',headers,rows)+'</div>'
    return box('r2-fees-'+study,'每题开销与模型调用',sections,
               '推理量包括搜索与作答的输入、输出。原文长度用 cl100k 估算。P95 按单题模型服务时间相加后取最近秩，不含排队、文件操作和建库。相同请求共享实际回执，表中仍按各方法单独计费。模型异时运行，不能直接推断产品响应速度。',
               '<label>查看范围<select data-r2-scope>'+options+'</select></label>')
def activation(study,p):
    t=p['traffic'][study];proxy=t['proxy'];counts=t['counts'];paths=t['paths']
    def route(s):
        c=counts[s];z=paths[s]
        return row(SNAME[s],integer(c['n']),*(integer(z.get(k,0)) for k in ('W2','GF2','Q8')),
                   duo(c) if c['planned'] else '—',str(c['different']),str(c['change']))
    inside=tab('分支使用与改写贡献',['范围','问题','宽读','重排','主动改写','触发后胜 / 平 / 负','得分改变的历史','切块后换路'],
               [route(s) for s in ('core',*SUITES) if s in counts])
    txt=(f'Flex 用行数、角色和长度选路。在核心题里，无条件猜最大分支可猜中 {proxy["overall"]:.1%}。'
         f'知道套件后总猜该套最常见分支可猜中 {proxy["by_suite"]:.1%}。'
         ' 这项相关性说明不能单凭去掉库名就推断有跨任务适应能力。')
    summary='触发后比较 Flex 与同一程序关闭改写的 FlexF。最后一列只模拟将至少两 token 的每一行平分成两行，保持作者、总长度不变。它衡量行数阈值的敏感性，不对拆分档案重新答题。'
    ctr=p['attribution']['Days189' if study=='D189' else study]['Ask-Index']['counts']
    opt=ctr['all'];active=ctr.get('all/on',{});events=active.get('n',0)
    seq=[]
    for suite in ('all','core',*SUITES):
        if suite not in ctr:continue
        n=ctr[suite]['n'];z=ctr.get(suite+'/on',{});used=z.get('n',0)
        assert used==ctr[suite]['planned']
        seq.append(row(SNAME[suite],str(n),str(used),str(used-z.get('body',0)),
                       duo(z) if used else '—',integer(z.get('search_tokens',0))))
    lead=textblock(f'<h3>Ask 与 Index 逐题对照</h3><p>{opt["template"]} 对原文之外的指令一致。Ask 进行了 {events} 次模型补查，其中 {events-active.get("body",0)} 次改变了最终正文。胜负仅计触发且有分数的问题。搜索成本含模型输入和输出。</p>')
    extra_table=tab('同一目录的主动补查',['范围','问题','模型补查','正文变化','补查后胜 / 平 / 负','搜索总 token'],seq)
    sub=textblock('<h3>Flex 与 FlexF 逐题对照</h3><p>'+txt+'</p>')
    return box('r2-action-'+study,'额外搜索用在了哪里',lead+extra_table+sub+inside,summary)
def extra(study,rec):
    d=rec['methods']
    if 'meme' not in d['W2']['scores']:return ''
    subtasks=['Abs','Agg','Cas','Del','ER','Tr']
    items=[a for a in ORDER if a in d]
    inner=tab('MEME 正确和计分数',['方法',*subtasks,'六任务均分'],
              [row(a,*[str(int(d[a]['meme'][t][0]))+' / '+str(d[a]['meme'][t][1]) for t in subtasks],f(d[a]['scores']['meme'])) for a in items])
    m=list(d['W2']['mab'])
    assert len(m)==4
    label={'Accurate_Retrieval':'准确检索','Conflict_Resolution':'冲突处理','Long_Range_Understanding':'长程理解','Test_Time_Learning':'测试时学习'}
    inner+=tab('MAB 各能力分',['方法',*[label[k] for k in m],'四能力均分'],[row(a,*[f(d[a]['mab'][t]*100) for t in m],f(d[a]['scores']['mab'])) for a in items])
    return details('r2-extra-'+study,'MEME 各任务答对题数与 MemoryAgentBench 能力拆分',
        inner+'<p class="fsSub">第一张表给出通过门控的后测数与后测总数。第二张表按来源先平均，测试时学习先在 ICL 来源内平均，再与推荐任务等权。情境和来源很少，仅供诊断。</p>')
def panel_html(study,p,first):
    data=p['panels'][study]
    return (f'<div data-r2-panel="{study}"'+('' if first else ' hidden')+'>'+lead(study,data)+matrix(study,data,p)+
            effects(study,data)+fees(study,data)+activation(study,p)+supply(study,p)+extra(study,data)+'</div>')

def supply(study,p):
    if study not in p['supply']:
        return ''
    data=p['supply'][study]
    arms=('W2','Index','Ask','FlexF','Flex')
    part=[]
    for s in ('long','locomo','life'):
        q=data['summary'][s]
        t=q['total']
        def count(a):
            d=q['methods'][a]
            return str(d['all'])+' / '+str(d['full_wrong'])+' / '+str(d['partial_right'])
        part.append(row(SNAME[s],str(t['mapped'])+' / '+str(t['n']),str(t.get('unannotated',0)),
                        str(t.get('unresolved',0)),*[count(a) for a in arms]))
    n=sum(t['total']['mapped'] for t in data['summary'].values())
    inside=textblock('<p>从原始数据找出带标注的对话轮，再逐字核对实际发给 Reader 的文本。每格三数依次表示<b>全部给到、给全仍错、未给全也对</b>。同一题拆成多段时要求全部可见，聊天线程按全部关联轮次计算。</p>')
    inside+=tab('标注原文及回答',['套件','可核 / 总题','无完整标注','未能定位',*arms],part)
    changes=[]
    for name in ('Ask-Index','Flex-FlexF','Ask-W2'):
        groups=data['transitions'][name]['combined']
        changes.append(row(name.replace('-',' 减 '),*[duo(groups.get(z,{})) for z in ('added','lost','both','neither','all')]))
    inside+=textblock(f'<p>合计可核 {n} 题。以下每格是左侧方法相对右侧的<b>胜 / 平 / 负</b>。前两行只打开主动搜索，第三行还改变原文预算和选取方式。</p>')
    inside+=tab('标注可见性改变时答案如何变化',['对照','新给全','从全到缺','两侧给全','两侧均缺','全部可核'],changes)
    inside+=textblock('<p class="r2Case">只能证明列出的标注进入了模型请求。其他记录可能同样有用，遗漏标注未必缺答案。三套使用不同标注粒度，没有可比标记的任务不计入此表。</p>')
    if study=='Y528':
        inside+=textblock('<p>LongMemEval 的两道拒答题没有可用的完整标注。其中 e5ba910e_abs 只标出一条部分线索。逐回合核对原文后沿用上次处理，两题都计入全部问答成绩与成本，仅从来源完整率中排除。</p>')
    return details('r2-support-'+study,'关键原文有没有送到，送到后答对了吗',inside)
