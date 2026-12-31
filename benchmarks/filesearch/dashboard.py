"""Compile the file search tab, a standalone local copy, aggregate tables and provenance. Never calls a model."""
from html import escape as h
from pathlib import Path
from collections import Counter
import argparse, json
from fsdata import W,OUT,SRC,ROOT,read,save,digest,filehash
from display import PAPERS,LINKS,LABELS,SPLITS,name,desc
from tablebook import collect,unique,export
from board_view import a,matrix,compared,cost_table,support_table,extensions,delta,percent,interval,color
from case_view import examples,paired_examples,triggered_examples,archive_example,price_example,heldout_examples
from reference_view import reference_card
from context_view import scope_table,build_table,native_card
from delta_view import explain
from error_views import missed,gate_effects
from technical_view import notice
from option_view import view as option_review
from usage_view import panel as usage_panel
from relation_case import card as relation_case
from bridge_view import card as bridge_card
from life_view import markup as life_card
from update_view import panel as update_case
from repeat_view import panel as repeat_panel
from cost_plot import panel as cost_plot
from address_view import panel as address_panel
from trace_view import route_table,timing_table,policy_guide,robust_table
from results import PREVIOUS,CORE
from context_view import source_stages
from urllib.parse import urlencode

def link(text,root,tag,ext):
    url=f'{root}FileSearch-{tag}{ext}'
    return f'<a download href="{h(url,quote=True)}">{h(text)}</a>'

def story(t):
    left,right=t['groups']['pairs'][0];pair=t['pairs'][left+'~'+right]['core']
    x=t['methods'][left];z=pair['delta']
    note=SPLITS[t['split']][2]
    if t['split']=='dev':note+=' 下表保留开发过程中表现下降的方案。'
    if pair['ci'][0]<=0<=pair['ci'][1]:note+=' 区间包含零，暂不能确认哪方稳定领先。'
    control=t['pairs'].get('Lite8~FlexF')
    adjacent=''
    if control:
        dn=control['core'];description='分档读取 · 固定搜索'
        ci=interval(dn['ci'])
        adjacent=f'<p>换成开发集上最强的固定程序「{description}」，Lite8 的分差为 <strong class="{color(dn["delta"])}">{delta(dn["delta"])} 分</strong>，区间 {ci}。</p>'
    if left=='Lite8' and right=='F8':
        a=x['costs']['all'];b=t['methods'][right]['costs']['all']
        tokens=a['with_judge_totalTokens']['mean']-b['with_judge_totalTokens']['mean']
        time=a['answer_wall']['p95']-b['answer_wall']['p95']
        adjacent+=f'''<p>七套合计，Lite8 比 F8 多 {a['search'].get('calls',0):,} 次检索模型调用，每题含判分 {tokens:+,.0f} token，推理 P95 {time:+.2f} 秒。<a href="#fsPlot-{t['split']}">按套件看成本 ↗</a></p>'''
    return f'''<div class="fsStory"><b>「{h(name(left))}」五套均分 {percent(x["scores"]["core"])}，相对「{h(name(right))}」<span class="{color(z)}"><span class="fsD">{delta(z)} 分</span></span></b>
<p>95% 配对区间 {interval(pair['ci'])}。{h(note)}</p>{adjacent}</div>'''

def table(t,group,section,note,star='',footer=''):
    names=t['groups'].get(group,[])
    if not names:return ''
    html=matrix(t,names,star,section)
    return f'<section class="fsBox"><div class="fsBar"><h2>{h(section)}</h2><span>{h(note)}</span></div>{html}<p class="fsSub">{footer}</p></section>'

def meme(t,names):
    out=[]
    for k in names:
        v=t['methods'][k];z=v['meme']
        if not z:continue
        cols=''.join(f'<td>{int(z[m][0])} / {z[m][1]}</td>' for m in ('ER','Agg','Tr','Del','Cas','Abs'))
        out.append(f'<tr><th>{h(name(k))}</th><td>{percent(v["scores"]["meme"])}</td>{cols}</tr>')
    if not out:return ''
    return '''<details class="fsBox"><summary>MEME 的六类更新任务</summary>
<p class="fsSub">单元格显示答对数 / 计分数。删除、级联更新和信息不足要求前测和后测同时正确。删除只评估回答时是否仍泄露旧值，不验证磁盘擦除。</p>
<div class="fsX" tabindex="0" role="region" aria-label="MEME 各类题"><table><thead><tr><th>方法</th><th>六项等权</th><th>精确回忆</th><th>聚合</th><th>跟踪</th><th>删除</th><th>级联更新</th><th>信息不足</th></tr></thead><tbody>'''+''.join(out)+'''</tbody></table></div></details>'''

def intervention(t):
    info=t['arms'].get('address')
    if not info:return ''
    d=t['pairs'].get(info['arms'])
    extra=''
    if d:extra=f'<p>两个方案的五套差为 {delta(d["core"]["delta"])} 分，区间 {interval(d["core"]["ci"])}。两边都包含选段调用的成本。</p>'
    return f'''<section class="fsBox"><div class="fsBar"><h2>8K 对照 · Agent 点名回读有用吗？</h2><span>一套检索记录，两种原文选法</span></div>
<div class="fsCards"><div><h3>只换回读地址</h3>
<p>两组共用 {info['model_decisions']:,} 次检索模型决策，使用相同的补查词及补查结果。收到有效地址的有 {info['selected']} / {info['n']} 问。换成排名选段后，{info['changed']} 问实际展示的原文或星标发生变化。</p>{extra}</div>
<div><h3>两组实际读了多少？</h3><p>最终记忆上限都是 8,192 token。按整段装入，不盲目补空白。每题实际长度差的绝对值平均为 {info['mean_absolute_tokens']:.1f}，最大为 {info['max_absolute_tokens']:,}。搜索阶段看过的预览单独计入推理消耗。</p><p>两组都没用检索模型的 {info['unchanged']} 道题，和 8K 程序检索逐字一致，复用同一份实测回答。</p></div></div></section>'''

def sample(t,selected):
    p=t['split'];cfg=t['groups'];main=cfg['main'];first=main[0]
    full=t['methods'][first]
    submitted=full['submitted'];den=full['denominators']
    meta=f"核心 {sum(submitted[s] for s in CORE)} 问 · 扩展 {submitted['meme']+submitted['mab']} 问"
    note=f"前五套分别计分后等权平均。BEAM 每题先对各条细则求均值。MEME 的 {submitted['meme']} 问中有 {den['meme']} 道后测计分，按六类等权。MemoryAgentBench 按四种能力等权。两列扩展指标单列。"
    if 'AM8~W2' in t['pairs']:
        note+=' AM8、Spec、Flex 各对 W2，以及 AM8、W2 各对 FlexF 为留出后追加的探索性配对。'
    if any(t['methods'][k]['invalids'] for k in main):note+=' 含技术无效题，按预先约定记零。'
    elements=[
        '<article data-fs-sample="'+h(p)+'"'+('' if selected else ' hidden')+'>',
        story(t),
        table(t,'main','Codex Agent + Memory',meta,first,note),
        notice(t),
        cost_plot(t),
        explain(t),
        native_card(t),
        route_table(t),
        intervention(t),
        compared(t,cfg['pairs']),robust_table(t),
        cost_table(t,main),timing_table(t,main),
        support_table(t,main),missed(t),option_review(t),meme(t,main),gate_effects(t),extensions(t,main)
    ]
    if cfg.get('others'):
        elements.append(table(t,'others','同题参考','协议、历史截止或模型不同','','公开作答取自 Hindsight 发布的逐题记录。证据回放沿用其上下文，改用 Codex 答题。其他旧基线沿用 Mini700。历史边界、模型用量和提示存在差异，不能据此声称超越同协议的公开最高水平。'))
    if cfg.get('dev'):
        elements.append(table(t,'dev','开发过程与局部消融','— 表示未覆盖该套件','','部分方法只在单个基准上验证。条件图有一题两次技术尝试都返回空字符串，按预案记零。所有版本按整体或整套结果报告，没有按题挑选最好答案。'))
    elements.append('</article>')
    return '\n'.join(elements)

def methods(keys):
    cells=[]
    for key in keys:
        label=name(key);description=desc(key)
        if key in LINKS:source=a(LINKS[key][1],LINKS[key][0]+' ↗')
        elif key in PREVIOUS:source='Mini700 · 2026.12'
        else:source='本地研究 · '+h(key)
        cells.append(f'<p id="fs-method-{h(key)}"><b>{h(label)}　<span class="fsKey">{source}</span></b>{h(description)}</p>')
    return '<details id="fsMethods" class="fsBox"><summary>各方法用了哪些文件、模型和操作</summary><div class="fsLinks">'+''.join(cells)+'</div></details>'

def system_description():
    return '''<details class="fsBox"><summary>文件如何建库和使用</summary>
<div class="fsCards"><div><h3>建库 · 保存原文和可见版本</h3>
<pre>历史对话、记录与文档
          │
          ▼
按来源、时间、发言人拆成原文段
          │
          ├──► JSON 文件与行号
          ├──► SQLite FTS5 全文索引
          └──► 每次可见前缀的版本清单</pre>
<p>Mini900 共 253 份历史、309 个快照、12,939 个文件，拆为 300,787 段。程序建库无需大模型。相同历史复用索引，早期问题只打开当时可见的文档。</p></div>
<div><h3>作答 · 按需找原文</h3><pre>问题 ────► 程序检索与初筛
                 │
         ┌───────┴────────┐
         ▼                ▼
      直接读取      Agent 看命中并补查
         │                │
         │           点名回读原文
         └───────┬────────┘
                 ▼
         Codex Reader 作答
                 │
           封存后独立判分</pre>
<p>搜索 Agent 用结构化指令操作只读工具，程序执行词法检索、按日期匹配、打开原文与邻段。没有任意命令权限。PersonaMem 在检索后才给出四个候选。使用的地址必须属于该历史和时间前缀。</p></div></div></details>'''

def refs():
    return '''<details class="fsBox"><summary>公开参照与结论边界</summary><div class="fsCards">
<div><h3>哪部分可以比较？</h3><p>本地使用同一批公开题和 Codex 运行条件。搜索决策和阅读采用 gpt-6-luna high，语义裁判采用 gpt-6.1-sol high。选择题和规则题另按各自程序计分。原提示行使用既有 AMB 与两套扩展的 Reader 模板，并逐题核对实际报文。</p>
<p>开发、留出和追加确认使用不同题单。题目来自公开数据。LongMemEval 有共享干扰段，部分套件共享历史或问题模板。没有作者保密测试。部分历史和样题也曾用于旧榜，不能视为完全未知。</p></div>
<div><h3>为什么不直接给出世界排名？</h3><p>''' + a('https://benchmarks.hindsight.ai/benchmarks','Hindsight 官方榜')+''' 使用不同 Reader 和裁判，完整测试的预算、任务版本未统一。''' +a('https://arxiv.org/abs/2612.04831','LongMemOS')+'''、'''+a('https://arxiv.org/abs/2611.11929','SoMem')+''' 与 '''+a('https://arxiv.org/abs/2605.15184','Is Grep All You Need?')+''' 都有保留原文或直接搜索的先例。</p><p>这里验证文件搜索什么时候能改善问答、会额外花费多少。最终效果同时受召回、上下文组织、Reader、格式和裁判影响。小样本的一次优势不能直接外推到全量测试或持续运行的助手。</p></div></div></details>'''

def section(obj,root='/Notes/'):
    recipe=obj['recipe'];tabs=obj['tables'];order=recipe['order'];tag=recipe['tag']
    names=unique(k for p in order for k in tabs[p]['methods'])
    pages=[]
    for p in order:
        text,n,_=SPLITS[p]
        active=' aria-current="page"' if p==order[0] else ''
        pages.append(f'<a href="?view=file-search&amp;sample={p}" data-fs-tab="{p}"{active}>{text}<small>{n}</small></a>')
    more=''
    if 'lock' in obj['inputs']:
        more=f' 方案冻结于 {h(obj["inputs"]["at"])}。冻结清单 <span class="fsHash">{h(obj["inputs"]["lock"])}</span>。'
    jumps=[]
    if all(t['groups'].get('decision') for t in tabs.values()):
        jumps.append(f'<a href="#fsChange-{order[0]}" data-fs-anchor="fsChange">得失</a>')
    jumps.append(f'<a href="#fsPlot-{order[0]}" data-fs-anchor="fsPlot">成本图</a>')
    jumps.append(f'<a href="#fsCost-{order[0]}" data-fs-anchor="fsCost">用量与耗时</a>')
    if 'source_audit' in obj['inputs']:
        jumps.append('<a href="#fsNativeFlow">原生召回</a>')
    target='fsPairedCases' if 'test' in order else 'fsExamples'
    jumps.append(f'<a href="#{target}">实际案例</a>')
    jumps.append('<a href="#fsMethods">方法速查</a>')
    jumps.append('<a href="#fsEvidence">复核</a>')
    return f'''<section id="fsBoard" hidden>
<div class="fsTop"><div><h1>文件记忆实验</h1><p>Codex 主动搜索与程序检索 · {h(recipe["date"])} · {h(tag)}</p></div>
<div class="fsControls"><button id="fsVersion" type="button">版本记录</button><button id="fsPrint" type="button">打印</button>{link('下载成绩 CSV',root,tag,'.csv')}</div></div>
<div class="fsSampleBar"><div class="fsSamples" role="navigation" aria-label="样本切换">{''.join(pages)}</div>
<div class="fsJump" role="navigation" aria-label="跳到实验说明">{''.join(jumps)}</div></div>
{repeat_panel(tabs)}
{''.join(sample(tabs[p],i==0) for i,p in enumerate(order))}
{usage_panel(obj['inputs'].get('usage'))}
{build_table(obj['inputs'].get('scope'))}
{source_stages(obj['inputs'].get('source_audit'))}
{scope_table(obj['inputs'].get('scope'))}
{heldout_examples() if 'test' in order else ''}
{address_panel(tabs)}
{life_card(obj['inputs'].get('life_trace'))}
{update_case(obj['inputs'].get('reader_update'))}
{relation_case(obj['inputs'].get('relation_audit'))}
{bridge_card(obj['inputs'].get('bridge'))}
{price_example() if 'test' in order else ''}
{triggered_examples()}
{archive_example() if "Archive" in names else ""}
{examples()}
{paired_examples()}
{policy_guide()}
{system_description()}
{methods(names)}
{reference_card(obj['inputs'].get('references'))}
{refs()}
<section class="fsBox" id="fsEvidence"><div class="fsBar"><h2>数据与复核</h2><div class="fsControls">
{link("配对分差",root,tag,"-paired.csv")}{link("运行摘要",root,tag,"-checks.csv")}{link("聚合 JSON",root,tag,".json")}{link("文件校验",root,tag,".sha256")}</div></div>
<p class="fsSub">所有成绩采用百分制。汇总和分差以未舍入的逐题分数计算。</p>
<p class="fsSub">原始请求、响应、读取轨迹、选行、答案与判分均保存在本地研究目录。此页只提供聚合数据和公开样题。{more}</p>
<p class="fsSub">Mini900 输入清单　<span class="fsHash">{h(obj["inputs"]["panel"])}</span></p></section>
</section>'''

def generate(recipe_path):
    recipe,tables=collect(recipe_path)
    folder=W/('stage' if recipe.get('preview') else 'reports/'+recipe['tag'])
    if recipe.get('preview'):
        for old in (folder/'Notes').glob('FileSearch-*.json'):
            k=read(old)['recipe']['tag']
            if k!=recipe['tag']:
                import re
                assert re.fullmatch('[a-zA-Z0-9_-]+',k) and read(old)['recipe'].get('preview')
                target=W/'preview-store'/k/filehash(old)[:10]
                target.mkdir(parents=True,exist_ok=True)
                for ext in ('.json','.sha256','-paired.csv','.csv','-checks.csv'):
                    f=old.parent/('FileSearch-'+k+ext)
                    assert not (target/f.name).exists() or filehash(f)==filehash(target/f.name)
                    f.replace(target/f.name)
    obj=export(recipe,tables,folder/'Notes')
    fragment=section(obj)
    (folder/'fragment.html').write_text(fragment)
    css=(SRC/'board_fragment.css').read_text()
    script=(SRC/'board_fragment.js').read_text()
    host='''* {box-sizing:border-box}body{margin:0;background:#f5f7fc;color:#1f2937;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif}main{width:min(1440px,95%);margin:auto}button,select{font:inherit}'''
    html=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>文件记忆实验 · KoKoRo</title><style>{host}
{css}</style><main>{section(obj,'Notes/')}</main><script>{script}
setupFileSearch();</script></html>'''
    (folder/'index.html').write_text(html)
    print(folder,obj['hash'])
    return obj
if __name__=='__main__':generate(Path(__import__('sys').argv[1]))
