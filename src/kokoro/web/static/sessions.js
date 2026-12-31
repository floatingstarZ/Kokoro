"use strict";
const folded=new Set(), searchFolded=new Set();
const visibleDepth=3;
let reveal=false;
// A session tree shows one parent. The map can display every recorded relation.
const roles={
  ownership:{key:"owner",source:"负责人",target:"Worker",icon:"workerIcon",tone:"worker",link:" owner"},
  fork:{key:"parent",source:"分叉自",target:"分叉",icon:"forkIcon",tone:"branch",link:"",title:"回到来源",missing:"来源"},
  decision:{key:"decision",source:"主 Agent",target:"Goal 代理",icon:"decisionIcon",tone:"twin",link:" twinLink"},
  patrol:{key:"patrol",source:"巡检对象",target:"目标巡检",icon:"clock",tone:"patrol",link:" patrolLink",missing:"Goal 代理"}
};
const treeRoles=[roles.decision,roles.patrol,roles.ownership,roles.fork];
const roleOf=a=>treeRoles.find(r=>a[r.key+"_sid"]);
function treeRoleOf(a){
  const role=roleOf(a);
  // A KoKoRo with its own memory keeps fork provenance without nesting under its source.
  return role===roles.fork&&a.memory?undefined:role;
}
function sourceSid(a){
  const role=treeRoleOf(a);
  return role&&a[role.key+"_sid"];
}
function parentLink(a){
  const role=roleOf(a);
  const name=role&&a[role.key+"_name"];
  if(!name)return "";
  return `<button class="parentLink${role.link}" data-sid="${esc(a[role.key+"_sid"])}" title="${role.title||role.source} · ${esc(name)}">${icon(role.icon)}<span>${esc(name)}</span>${icon("chevron")}</button>`;
}
function originLabel(a,role){
  if(!role)return "";
  const name=a[role.key+"_name"];
  if(!name)return (role.missing||role.source)+"已移除";
  if(role===roles.fork)return "分叉自 "+name;
  return (role===roles.patrol?"巡检":role.source)+" · "+name;
}
function agentRow(a,role,count,expanded,nested,blocked,partial){
  const label=esc(a.name),origin=originLabel(a,role);
  const warning=goalBlockCount(blocked,partial);
  const toggle=(expanded?"收起":"展开")+"「"+label+"」的 "+count+(a.memory?" 个关联项":" 个子会话");
  return `<div class="agent-row ${selected===a.sid?"active":""}">
    <button class="agent" data-sid="${a.sid}" title="${label}${origin?" · "+esc(origin):""}">${avatar(a.name)}
      <span class="identity${a.sid!==selected&&drafts.get(a.sid)?" hasDraft":""}"><b>${label}</b>${status(a)}
      ${!nested&&origin?`<span class="origin">${icon(role.icon)}${esc(origin)}</span>`:""}</span></button>
    ${a.pinned?'<span class="pinmark">'+icon("pin")+'</span>':""}
    ${count?`<button class="fold" data-fold="${a.sid}" aria-expanded="${expanded}" aria-label="${toggle}" title="${toggle}">${count}${icon("chevron")}</button>`:""}
    <button class="icon logTab" data-log-tab="${esc(a.sid)}" title="在新标签页查看记录" aria-label="新标签页查看 ${label} 的记录">${icon("openTab")}</button>
    <button class="icon more" data-menu="${a.sid}" title="会话操作" aria-label="会话操作 ${label}">${icon("more")}</button>
    ${a.goal?`<button class="goalJump" data-goal="${esc(a.sid)}" aria-label="查看${label}的团队进展">
      ${goalLabel(a,a.goal.paused?"已暂停 ":"进展 ")}${warning?`<span>阻塞 ${warning}</span>`:""}${icon("chevron")}</button>`:""}</div>`;
}
function memoryRow(a){
  return `<div class="node memoryLink"><div class="agent-row">
    <button class="agent" data-memory="${esc(a.sid)}" aria-label="查看 ${esc(a.name)} 的记忆助手">
      <span class="avatar">${icon("memoryIcon")}</span>
      <span class="identity"><b>${esc(a.name)}-记忆</b>
      <small><span>记忆助手</span>查看记录</small></span>${icon("chevron")}</button>
  </div></div>`;
}

function libraryHints(e){
  return e.library || e.packets?.find(p=>p.revision===0)?.items?.[0]?.library || [];
}
function explicitReads(e){
  const r=e.reads||{};
  const hits=[["编号",r.number],["关键词",r.keyword],["研究库",r.library],["Hindsight",r.hindsight],["Reflect",r.reflect]]
    .filter(([,n])=>n>0).map(([label,n])=>label+" "+n+" 次");
  return hits.length?'<p class="readHits">主动查到 · '+esc(hits.join(" · "))+'</p>':"";
}
function libraryCard(e){
  const labels={checkout:"工作树",paper:"论文",repo:"仓库",symbol:"源码",code:"本地实现",journal:"研究记录"};
  const hints=libraryHints(e);
  if(!hints.length)return "";
  return '<section class="memPacket researchHints"><strong>研究库 · 独立参考</strong>'+hints.map(item=>{
    const ref=String(item.ref||"");
    const local=/^Notes\/[\w./-]+\.md$/.test(ref)&&!ref.includes("..");
    const url=local?"http://127.0.0.1:8792/"+ref:/^https:\/\/github\.com\//.test(ref)?ref:null;
    const source=url?'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">查看出处 ↗</a>':esc(ref);
    return '<div class="memItem"><small>'+esc(labels[item.kind]||"参考")+' · '+source+
      '</small><div><b>'+esc(item.title)+'</b></div><p>'+esc(item.note)+'</p></div>';
  }).join("")+'</section>';
}
function workspaceEntry(e,first){
  const state={pending:"Luna 复核中",ready:"待本轮工具返回",offered:"已提示修订",local:"本地检索",
    late:"本轮已结束 · 未提示修订",superseded:"已被新请求替代",failed:"复核失败",silent:"Luna 未选取",same:"沿用本地候选",expired:"已过期"};
  const ratings={helpful:"有帮助",neutral:"中性",harmful:"误导",unknown:"尚不确定"};
  const words=e.packets.map(p=>{
    const label=p.revision===0?"本地候选":p.offered?"Luna 修订 · 已提示":"Luna 复核 · 未提示";
    return '<section class="memPacket"><strong>'+label+'</strong>'+p.items.map(item=>{
      const review=item.review;
      const badge=review?(review.phase==="followup"?"追评 · ":"")+(ratings[review.rating]||"未评"):"未评价";
      const sources=item.ids.map(i=>"#"+i).join(" ");
      const override=item.reason?'（原分 '+Number(item.code_score).toFixed(2)+'）':"";
      return '<div class="memItem"><small>'+esc(item.slot+' · '+sources+' · 置信度 '+Number(item.confidence).toFixed(2)+override)+
        (p.offered?' · '+esc(badge):'')+'</small><div>'+esc(item.text)+'</div>'+
        (item.reason?'<p>分数修正 · '+esc(item.reason)+'</p>':'')+
        (review?.note?'<p>反馈 · '+esc(review.note)+'</p>':'')+'</div>';
    }).join("")+'</section>';
  }).join("");
  return '<details class="recallEvent" '+(first?"open":"")+'><summary><span><time>#'+esc(e.id)+' · '+stamp(e.ts)+'</time><b>'+
    esc(state[e.status]||e.status)+'</b></span><span class="stimulus">'+esc(e.body)+(e.clipped?"…（节选）":"")+'</span></summary>'+
    '<p>'+esc(e.engine)+' · 本地 '+esc(e.fast_ms)+' ms'+(Number.isFinite(e.review_ms)?' · 后台 '+(e.review_ms/1000).toFixed(2)+' 秒':'')+
    ' · '+esc(e.version.slice(0,8))+'</p>'+(e.error?'<p>诊断 · '+esc(e.error)+'</p>':'')+
    explicitReads(e)+libraryCard(e)+(words||'<p>本轮没有提示旧记录。</p>')+'</details>';
}
const recallGrades={H:"增量帮助",R:"轨迹已有",D:"包内重复",B:"仅背景",N:"无关",S:"过时",X:"可能误导",U:"无法判断"};
function recallStudy(events){
  const packets=events.map(e=>e.hindsight?.evaluation).filter(e=>e?.protocol==="recall-v1");
  if(!packets.length)return "";
  const live=packets.filter(e=>e.cohort==="live");
  const ratings=live.map(e=>e.reviews.at(-1)?.ratings).filter(Boolean);
  const count=ratings.filter(s=>s.includes("H")).length;
  const trial=packets.length-live.length;
  const coverage=live.length?"最近已评 "+ratings.length+"/"+live.length+" 轮":"暂无正式样本";
  return `<details class="recallStudy"><summary>召回反馈 · ${coverage}${trial?" · 试录 "+trial+" 轮":""}</summary>
    <p>最近记录中有返回的正式轮次，${count} 轮标出增量帮助。按最新评价计，未评价与试录不计入结论。</p>
    <p>本体对照当时可见轨迹的主观判断，未验证回答得分变化。</p></details>`;
}
function reviewNotes(evaluation){
  if(!evaluation)return "";
  const reviews=evaluation.reviews;
  if(!reviews.length)return '<p class="recallOpinion">尚未评价</p>';
  const note=r=>`<p class="recallOpinion"><strong>本体评价 · v${esc(r.revision)}</strong> ${esc(r.note)}</p>`;
  const history=reviews.slice(0,-1).map(r=>note(r)+"<small>"+esc([...r.ratings].map((c,i)=>(i+1)+" "+recallGrades[c]).join(" · "))+"</small>").join("");
  return note(reviews.at(-1))+(history?`<details><summary>历史评价</summary>${history}</details>`:"");
}
function thoughtEntry(entry,first){
  const p=entry.hindsight,items=p.items||[],shown=items.filter(i=>i.offered);
  const review=p.reviews?.at(-1);
  const status={checking:"后台检查中",queued:"已排队",error:"检查异常",
    checked:p.outcomes?.silent?"未产生提醒":Object.keys(p.outcomes||{}).some(k=>k.startsWith("skipped"))?"已跳过":"检查完成"};
  const label=items.length?"已提示 "+shown.length+" / "+items.length+" 条":status[p.state]||"无记录";
  const notes=items.map(item=>{
    const index=review?.visible.indexOf(item.seq)??-1;
    const grade=index>=0?recallGrades[review.ratings[index]]:"";
    return `<div><strong>Thought #${esc(item.number)} · ${item.offered?"已提示":"未提示"}${grade?" · "+esc(grade):""}</strong>
      <div>${esc(item.text)}</div></div>`;
  }).join("");
  return `<details class="recallEvent" ${first?"open":""}><summary>
      <span><time>#${esc(entry.id)} · ${stamp(entry.ts)}</time><b>Thoughts · ${esc(label)}</b></span>
      <span class="stimulus">${esc(entry.body)}${entry.clipped?"…（节选）":""}</span></summary>
      <p>本地观察 · ${esc(p.model)}${p.finished?" · 后台 "+Math.max(0,p.finished-p.started).toFixed(1)+" 秒":""}</p>
      ${review?'<p class="recallOpinion"><strong>本体评价</strong> '+esc(review.note)+'</p>':""}
      ${explicitReads(entry)}<div class="recallHits">${notes}</div></details>`;
}
function memoryEntry(entry,first){
  if(entry.status==="hindsight_thoughts"&&entry.hindsight)return thoughtEntry(entry,first);
  if(entry.packets)return workspaceEntry(entry,first);
  const native=entry.status==="hindsight",fallback=entry.status==="hindsight_fallback";
  const done=native||entry.status==="ok";
  const facts=entry.hindsight?.items||[];
  const kind={world:"事实",experience:"经历",observation:"认知"};
  const evaluation=entry.hindsight?.evaluation;
  const grades=evaluation?.reviews.at(-1)?.ratings;
  const recalled=facts.map((f,i)=>{
    const grade=grades?.[i];
    const label=grade?`<span class="recallGrade" data-grade="${esc(grade)}">${esc(recallGrades[grade]||"无法判断")}</span>`:"";
    return `<div><strong>${i+1} · ${esc(kind[f.kind]||"记忆")}${f.source?" · #"+esc(f.source):""}</strong>${label}<div>${esc(f.text)}</div></div>`;
  }).join("");
  const reviewState=evaluation?(evaluation.cohort==="pilot"?" · 试录":"")+(grades?" · 已评":" · 待评"):"";
  const local=entry.status==="TimeoutError"&&entry.hits.length>0;
  const label=native?(entry.hindsight?"Hindsight · "+facts.length+" 条":"Hindsight 检索"):
    fallback?"本地原文回退":local?"联想超时 · 本地检索 "+entry.hits.length+" 条":
    done?(entry.hits.length?"联想 "+entry.hits.length+" 条":libraryHints(entry).length?"研究库":"没有相关记忆"):
    ({running:"联想中",unknown:"无结果记录",TimeoutError:"联想超时"}[entry.status]||"联想未完成");
  const duration=Number.isFinite(entry.ms)?" · "+(entry.ms/1000).toFixed(2)+" 秒":"";
  return `<details class="recallEvent" ${first?"open":""}>
    <summary><span><time>#${esc(entry.id)} · ${stamp(entry.ts)}</time><b>${esc(label)}${duration}${reviewState}</b></span>
      <span class="stimulus">${esc(entry.body)}${entry.clipped?"…（节选）":""}</span></summary>
    ${reviewNotes(evaluation)}${explicitReads(entry)}${libraryCard(entry)}<div class="recallHits">${recalled||entry.hits.map(n=>`<div><strong>#${esc(n.id)} · ${esc(n.kind)} · ${esc(n.source)}</strong>
      <div>${esc(n.body)}${n.clipped?"…（节选）":""}</div></div>`).join("")||
      `<p>${done?"本轮没有向本体提示旧记录。":"本轮没有可展示的联想结果。"}</p>`}</div>
  </details>`;
}

function memoryOverview(working,events,counts,inv,hs){
  const last=events[0],cat=inv?.catalogue;
  const rows=events.map(e=>({
    refs:libraryHints(e).length,
    hits:e.packets?e.packets.filter(p=>p.offered).flatMap(p=>p.items).length:e.hits.length,
    reads:Object.values(e.reads||{}).reduce((n,x)=>n+x,0)
  }));
  const sum=field=>rows.reduce((n,r)=>n+r[field],0);
  const shown=events.flatMap(e=>e.packets||[]).filter(p=>p.offered);
  const items=shown.flatMap(p=>p.items);
  const cards=[["历史候选",sum("hits")],["研究线索",sum("refs")],["主动查到",sum("reads")+" 次"]];
  const idList=last?.packets?last.packets.filter(p=>p.offered).flatMap(p=>p.items.flatMap(i=>i.ids)):last?.hits.map(h=>h.id);
  const ids=[...new Set(idList)].map(i=>"#"+i).join("  ");
  const pool={lexical:"词法",semantic:"语义",fusion:"融合"}[inv?.pool];
  const sources=inv?.sources==="user"?" · 限用户原文":"";
  const pipeline=working?"AgentRecall 首选 · "+(inv?.adviser==="off"?"后台复核关闭":"Luna 后台复核"+(pool?" · "+pool:""))+sources:
    "本地检索 → Luna 联想 → 提示编号，按需读原文";
  const latest=last?'<div class="memLatest"><b>最近一次 #'+esc(last.id)+'</b> · '+
    (last.status==="running"?"联想中":last.status==="unknown"?"无记录":(last.packets?"工作区":"经典")+
    ' · '+(ids?'候选 '+esc(ids):'无历史候选')+' · '+rows[0].refs+' 条研究线索')+'</div>':"";
  const store=inv?'<p>经历含 '+esc(inv.inputs)+' 条输入、'+esc(inv.answers)+' 条答复。'+
    (inv.retired?esc(inv.retired)+' 条旧记录已退出默认召回，仍可按编号查证。':'')+'</p>':"";
  const show=n=>n==null?"暂不可读":esc(n);
  const catalogue=cat?'<section class="memSources"><strong>本地研究库</strong><span>'+
    (cat.automatic?"自动联想 + 主动查阅":"仅主动查阅")+'</span><p>'+
    ['论文笔记 '+show(cat.papers),'仓库 '+show(cat.repos),'现行记录 '+show(cat.journal),'代码索引 '+show(cat.code)].join(' · ')+
    '</p></section>':(inv?'<p>此身份未连接研究库</p>':'<p>当前后台未提供研究库状态</p>');
  if(hs)return '<section class="memOverview">'+store+catalogue+
    '<p>原文与 Hindsight 分开保存，编号可用于核对原话。'+
    (hs.compat?"服务下次加载后可查看库内统计。":"")+'</p></section>';
  return '<section class="memOverview"><div class="memFlow">'+esc(pipeline)+'</div>'+
    '<h3>最近 '+events.length+' 次输入</h3><div class="memStats">'+cards.map(([label,value])=>
    '<div><span>'+label+'</span><b>'+esc(value)+'</b></div>').join("")+'</div>'+latest+
    '<p>候选和线索按提示次数累计。主动查阅仅统计启用计数后的成功查询。均无法证明回答采用了内容。</p>'+
    (shown.length?'<p>工作区已提示修订 '+shown.filter(p=>p.revision===1).length+' 次 · 逐项反馈 '+items.filter(i=>i.review).length+' / '+items.length+'</p>':"")+
    '<section class="memSources"><strong>个人记忆 · 累计写入</strong><span>经历 '+esc(counts.E||0)+' · 认知 '+esc(counts.B||0)+
    ' · 意向 '+esc(counts.I||0)+'</span>'+store+'</section>'+catalogue+'</section>';
}

function memoryStatus(hs,events){
  const last=events.find(e=>e.status?.startsWith("hindsight"));
  const stats=hs.counts||{};
  const cloud=hs.memory_provider==="openai-codex"||hs.memory_llm==="gpt-6-luna";
  const model=hs.memory_llm==="gpt-6-luna"?"GPT-6-Luna":hs.memory_llm;
  const inference=cloud?"云端推理":hs.memory_provider==="ollama"||model==="qwen2.5vl:7b"?"本地推理":"推理模型";
  const setup=model?'<p class="hsModel">本地存储 · '+inference+' '+esc(model)+'</p>':"";
  const state=hs.offline?"暂时离线":hs.error?"写入待重试":hs.failed?"整合异常":
    hs.writing?(hs.pending?"正在整合":"正在写入"):hs.pending?"等待整合":hs.compat?"已接入":"就绪";
  const metrics=hs.offline||hs.compat?"":`<div class="memStats">
    <div><span>文档</span><b>${esc(hs.documents||0)}</b></div>
    <div><span>事实与经历</span><b>${esc((stats.world||0)+(stats.experience||0))}</b></div>
    <div><span>认知</span><b>${esc(stats.observation||0)}</b></div></div>`;
  const note=hs.offline?"保留本地原文，服务恢复后补写。":
    hs.error?"原文已保留，下次写入时重试。":
    hs.failed?hs.failed+" 条事实整合失败。":
    last?.status==="hindsight_thoughts"?"Thoughts · 本地观察，按需提醒。Agent 可主动检索。":
    last?.status==="hindsight_fallback"?"上次检索未完成，已回退到本地原文。":
    last?.hindsight?"上次召回 "+last.hindsight.items.length+" 条 · "+last.ms+" ms":
    "新对话在后台写入，复杂问题按需综合。";
  return `<section class="hsOverview"><div class="hsTitle"><b>Hindsight</b><span>${state}</span></div>
    ${setup}${metrics}<p>${esc(note)}</p></section>`;
}

function openMemory(a){
  if(!a?.memory)return;
  show(a.name+"-记忆",`<section id="memoryPanel">
    <div class="memHead">${icon("memoryIcon")}<strong>记忆助手</strong> <span>读取中</span>
      <button type="button">刷新</button></div>
    <div class="memBody" aria-live="polite"></div></section>`,"");
  const panel=$("memoryPanel"),body=panel.querySelector(".memBody"),button=panel.querySelector("button");
  async function load(){
    button.disabled=true;
    const boxBefore=body.querySelector('input[type="search"]');
    const term=boxBefore?.value||"",checked=body.querySelector('input[type="checkbox"]')?.checked;
    const y=body.scrollTop;
    if(!boxBefore)body.textContent="正在读取记忆…";
    try{
      const snapshot=await api({action:"memory-view",sid:a.sid});
      const {counts,events,usage,mode,can_switch,inventory}=snapshot;
      // An already running Web process can serve the new static assets before
      // it can expose bank counters. Never label graph counts as Hindsight data.
      const hs=snapshot.hindsight||(!("hindsight" in snapshot)&&events.some(e=>
        e.status?.startsWith("hindsight")||e.reads?.hindsight||e.reads?.reflect)?{compat:true}:null);
      const working=mode==="workspace";
      const cost=chatUsage.line(chatUsage.estimate(usage));
      const advanced=body.querySelector(".memAdvanced")?.open;
      panel.querySelector(".memHead span").textContent=hs?"独立记忆库":working?"Luna 工作区":"经典联想";
      body.innerHTML=`${hs?memoryStatus(hs,events)+recallStudy(events):""}
        <details class="memAdvanced" ${advanced?"open":""}><summary>${hs?"原文与研究库":"记忆详情与设置"}</summary>
          ${hs?"":`<div class="memMode"><div><b>${working?"Luna 工作区":"经典联想"}</b><p></p></div>
          ${can_switch?'<button type="button" class="memSwitch">'+(working?"恢复经典模式":"启用工作区")+'</button>':""}</div>`}
          ${memoryOverview(working,events,counts,inventory,hs)}
          ${!hs&&cost?`<div class="memCost">记忆线程累计 · ${esc(cost)}（API 估算）</div>`:""}
        </details>
        <div class="memRecallTools">
          <h3>最近记录</h3>
          <input type="search" aria-label="筛选最近记录" placeholder="搜索问题或记忆">
          <label ${inventory?.catalogue?"":"hidden"}><input type="checkbox"> 只看研究库</label>
        </div>
        <p class="memSummary"></p>
        ${events.map(e=>memoryEntry(e,false)).join("")||"<p>还没有记录。</p>"}`;
      const box=body.querySelector('.memRecallTools input[type="search"]');
      const only=body.querySelector('.memRecallTools input[type="checkbox"]');
      const cards=[...body.querySelectorAll("details.recallEvent")];
      function filter(){
        const needle=box.value.trim().toLowerCase();
        let visible=0,refs=0;
        cards.forEach((el,i)=>{
          const items=libraryHints(events[i]);
          const matches=!needle||(el.textContent+" "+items.map(x=>x.ref).join(" ")).toLowerCase().includes(needle);
          el.hidden=!matches||(only.checked&&!items.length&&!events[i].reads?.library);
          if(!el.hidden){
            visible++;
            if(items.length)refs++;
          }
        });
        body.querySelector(".memSummary").hidden=!needle&&!only.checked;
        body.querySelector(".memSummary").textContent="显示 "+visible+" / "+events.length+" 次 · "+refs+" 次附研究出处";
      }
      box.value=term;
      only.checked=!!checked;
      box.oninput=only.onchange=filter;
      filter();
      body.scrollTop=y;
      const toggle=body.querySelector(".memSwitch");
      if(toggle)toggle.onclick=async()=>{
        toggle.disabled=true;
        button.disabled=true;
        try{
          await api({action:"memory-mode",sid:a.sid,mode:working?"classic":"workspace"});
          await load();
        }catch(e){
          body.querySelector(".memMode p").textContent=e.message;
          toggle.disabled=false;
        }finally{button.disabled=false}
      };
    }catch(e){body.textContent=e.message}
    finally{button.disabled=false}
  }
  const state=x=>JSON.stringify([x?.active_id,x?.state,x?.updated]);
  let previous=state(a);
  panel.syncMemory=()=>{
    if(button.disabled||!$("dialog").open||panel.contains(document.activeElement))return;
    const next=state(data.bySid.get(a.sid));
    if(previous!==next){previous=next;load()}
  };
  button.onclick=load;
  load();
}

function agentList(){
  const q=$("search").value.trim().toLowerCase();
  const hidden=q?searchFolded:folded;
  const nodes=new Map(data.agents.map(a=>[a.sid,{a,children:[],pinned:false}]));
  const open=[],closed=[];
  // Keep open and archived sessions separate, even when only one side was closed.
  for(const node of nodes.values()){
    const {a}=node, parent=nodes.get(sourceSid(a));
    if(!parent||!!parent.a.closed_at!==!!a.closed_at)continue;
    // Imported metadata may contain cycles.
    let top=parent;
    while(top.parent)top=top.parent;
    if(top===node)continue;
    node.parent=parent;
    parent.children.push(node);
  }
  // A pinned fork raises its whole path. Searching also keeps the path visible.
  for(const node of nodes.values()){
    if(!node.a.closed_at&&(goalIssue(node.a)||missingGoalState(node.a))){
      // Forks and other decision twins can share this tree, but not the team.
      let n=node;
      while(n.parent&&(n.a.owner_sid||n.a.patrol_sid))n=n.parent;
      if(n.a.goal){
        if(missingGoalState(node.a))n.partial=true;
        else n.blocked=(n.blocked||0)+1;
      }
    }
    const match=node.a.name.toLowerCase().includes(q);
    node.memory=node.a.memory&&(match||(node.a.name+"-记忆 记忆助手 luna hindsight").toLowerCase().includes(q));
    if(match||node.memory){
      for(let n=node;n&&!n.visible;n=n.parent)n.visible=true;
    }
    if(node.a.pinned){
      for(let n=node;n&&!n.pinned;n=n.parent)n.pinned=true;
    }
  }
  for(let n=nodes.get(selected)?.parent;n;n=n.parent){
    n.containsSelection=true;
    if(reveal)hidden.delete(n.a.sid);
  }
  let archived=0;
  for(const node of nodes.values()){
    if(!node.visible)continue;
    if(node.a.closed_at)archived++;
    if(!node.parent)(node.a.closed_at?closed:open).push(node);
  }
  function group(list,depth=0){
    return list.sort((a,b)=>b.pinned-a.pinned).map(({a,children,containsSelection,blocked,partial,memory})=>{
      const visible=children.filter(n=>n.visible);
      const expanded=!hidden.has(a.sid);
      const role=roleOf(a);
      const count=visible.length+Number(!!memory);
      const row=agentRow(a,role,count,expanded,depth>0 && depth<=visibleDepth,blocked,partial);
      const branch=count && expanded
        ? `<div class="branches${depth>=visibleDepth?" deep":""}" role="group" aria-label="${esc(a.name)} 的子会话">${group(visible,depth+1)}${memory?memoryRow(a):""}</div>`:"";
      return `<div class="node${role&&role!==roles.fork?" "+role.tone:""}${containsSelection?" ancestor":""}">${row}${branch}</div>`;
    }).join("");
  }
  replace("agents",group(open)||(archived?"":'<div class="hint">'+(q?"没有匹配的会话":"这个目录还没有 Agent")+'</div>'));
  $("archive").hidden=!archived;
  $("archiveTitle").textContent="已关闭 · "+archived;
  if(q||current()?.closed_at)$("archive").open=true;
  replace("closed",group(closed));
  if(reveal)document.querySelector("nav .active")?.scrollIntoView({block:"nearest"});
  reveal=false;
}
function renderTerminals(){
  const agents=data.open;
  $("terminalCount").textContent=agents.filter(a=>["attached","background"].includes(a.terminal)).length;
  if(!$("terminalPanel")||!$("dialog").open)return;
  const limit=data.replay_limit;
  const rows=agents.map(a=>{
    const here=cli.ready && cli.agent?.sid===a.sid && a.terminal==="attached";
    const size=a.replay_bytes;
    const cache=size==null?"—":size<1048576?Math.ceil(size/1024)+" KiB":(size/1048576).toFixed(1)+" MiB";
    return `<tr><td>${esc(a.name)}</td><td>${esc(states[a.state]||a.state)}</td>
      <td data-tty="${esc(a.terminal)}">${here?"本页连接":terminals[a.terminal]||"—"}</td>
      ${limit?`<td>${cache}${a.clipped?" · 已截断":""}</td>`:""}</tr>`;
  }).join("");
  replace("terminalPanel",agents.length?`<table><thead><tr><th>Agent</th><th>任务</th><th>终端</th>${limit?"<th>回放缓存</th>":""}</tr></thead>
    <tbody>${rows}</tbody></table><p class="hint">后台终端仍在运行，当前没有窗口接入。${limit?"每个终端最多保留 "+limit/1048576+" MiB 输出。":""}</p>`:'<div class="hint">暂无打开的会话</div>');
}
$("terminalsBtn").onclick=()=>{
  if(!data)return;
  show("终端状态",'<div id="terminalPanel"></div>',"");
  renderTerminals();
  refresh();
};
function details(a){
  const fields={"名称":a.name,"当前状态":stateText(a),"原生终端":terminals[a.terminal]||"—",
    "本轮开始":stamp(a.started),"最近消息":stamp(a.updated),"上次结果":states[a.last]||"—",
    "排队消息":a.queued,"定时器":(a.timer_count??0)+(a.patrol_due?1:0),"工作目录":data.cwd,"Session ID":a.sid,"Thread ID":a.thread||"首次接入或投递时创建"};
  const links=a.memory?[`<button type="button" data-memory="${esc(a.sid)}">${icon("memoryIcon")}记忆助手 · ${esc(a.name)}-记忆</button>`]:[];
  if(a.memory){
    fields["KoKoRo"]=a.profile?a.profile.model+" · "+a.profile.effort:"Astra · "+a.memory.effort;
    fields["记忆助手"]="独立记忆，点开查看引擎与记录";
    fields["执行 Worker"]=data.agents.filter(x=>x.owner_sid===a.sid&&!x.closed_at)
      .map(x=>x.name+(x.worker_model?" · "+x.worker_model+" · "+x.worker_effort:"")).join("、")||"暂无";
    fields["继承记录"]=(a.memory.count||0)+" 轮 · 快照";
    fields["心跳"]=a.memory.heartbeat?(a.memory.heartbeat%60?a.memory.heartbeat+" 秒":a.memory.heartbeat/60+" 分钟"):"关闭";
  }
  if(a.worker_model)fields["派工模型"]=a.worker_model+" · "+a.worker_effort;
  if(a.profile){
    fields["原生终端"]="实验仅用记录模式";
    fields["工作目录"]=a.profile.workspace==="persistent"?"会话持久目录":"独立临时目录";
    fields["实验记录"]=data.shared+"/agents/"+a.name+"/experiment.jsonl";
    fields["Experiment Profile"]=a.profile.name||"Custom";
    links.push(`<button type="button" data-profile="${esc(a.sid)}">View Profile · ${esc(a.profile.name||"Custom")}</button>`);
  }
  if(data.shared)fields["会话目录"]=data.shared+"/agents/"+a.name;
  if(a.patrol_sid)fields["下次巡检"]=a.patrol_due?stamp(a.patrol_due):"已停止";
  if(a.closed_at)fields["关闭时间"]=stamp(a.closed_at);
  for(const x of data.agents){
    const role=treeRoles.find(r=>x.sid===a[r.key+"_sid"]||x[r.key+"_sid"]===a.sid);
    if(!role)continue;
    const label=x.sid===a[role.key+"_sid"]?role.source:role.target;
    links.push(`<button type="button" data-relative="${esc(x.sid)}">${icon(role.icon)}${label} · ${esc(x.name)}</button>`);
  }
  for(const role of treeRoles){
    if(a[role.key+"_sid"]&&!a[role.key+"_name"])fields[role.missing||role.source]="原会话已移除";
  }
  show("会话详情",'<div id="relatives">'+links.join("")+"</div>"+values(fields),"");
  $("relatives").onclick=e=>{
    const profileSid=e.target.closest("button")?.dataset.profile;
    if(profileSid){const agent=data.bySid.get(profileSid);if(agent)profileView(agent);return}
    const sid=e.target.closest("button")?.dataset.relative;
    if(sid){$("dialog").close();$("search").value="";choose(sid)}
  };
}
// Only profile fields cross the JSON boundary. Never serialize state or service definitions.
const profileLabels={prompt:"Prompt",preferences:"User Preferences",skills:"Skills",mcp:"MCP Servers",
  project_docs:"Project AGENTS.md",chat:"Receive Chat Messages",web_search:"Web Search",model:"Model",effort:"Reasoning Effort"};
function profileLabel(key,label){
  return key&&key!==label?`${esc(label)}<code class="profileKey">${esc(key)}</code>`:esc(label);
}
const profileBase={name:"",prompt:"",preferences:false,skills:[],mcp:[],project_docs:false,chat:false,web_search:false,model:"",effort:"high"};
function profileDefaults(schema){
  return {...profileBase,...Object.fromEntries(Object.entries(schema?.fields||{}).map(([key,f])=>[key,f.default]))};
}
function profileSnapshot(p,schema,memory){
  const defaults=profileDefaults(schema);
  if(memory&&Object.hasOwn(defaults,"memory"))p={...p,memory:true};
  return Object.fromEntries(Object.entries(defaults).map(([k,v])=>[k,Array.isArray(v)?
    (p[k]||[]).filter(x=>typeof x==="string"):p[k]??v]));
}
function profileGroups(schema){
  const groups=new Map();
  for(const [key,f] of Object.entries(schema?.fields||{})){
    if(!groups.has(f.group))groups.set(f.group,[]);
    groups.get(f.group).push([key,f]);
  }
  const first=schema?.fields?.history?.group;
  return [...groups].sort(([a],[b])=>Number(b===first)-Number(a===first));
}
function profileTable(entries){
  const format=v=>typeof v==="boolean"?String(v):v===""?"(empty)":v;
  return "<dl>"+entries.map(([k,v,key])=>`<dt>${profileLabel(key,k)}</dt><dd>${esc(format(v))}</dd>`).join("")+"</dl>";
}
function profileFixed(schema,open=false){
  const fixed=Object.entries(schema?.fixed||{});
  return fixed.length?`<details class="profileGroup" ${open?"open":""}><summary>Runtime Constraints</summary>${profileTable(fixed)}</details>`:"";
}
async function copyProfile(text,button,showEditor){
  try{
    await navigator.clipboard.writeText(text);
    button.textContent="Copied";
    setTimeout(()=>button.textContent="Copy JSON",1600);
  }catch{
    if(!button.isConnected)return;
    if(showEditor)showEditor();
    const fallback=$("profileJSON");
    fallback.hidden=false;fallback.value=text;fallback.focus();fallback.select();
    $("error").textContent="Copy the selected JSON manually.";
  }
}
function profileView(a){
  const schema=data.profile_schema,p=profileSnapshot(a.profile,schema,a.memory);
  const fields=Object.entries(profileBase).filter(([k])=>k!=="name").map(([key])=>[
    profileLabels[key],Array.isArray(p[key])?p[key].join(", ")||"None":p[key],key]);
  if(!schema?.fields?.memory)fields.push(["KoKoRo Private Memory",!!a.memory]);
  const groups=profileGroups(schema).map(([group,entries])=>`<h3>${esc(group)}</h3>${
    profileTable(entries.map(([key,f])=>[f.label,p[key],key]))}`).join("");
  show("Experiment Profile · "+a.name,`<div class="profileSummary"><div class="profileBar"><b>${esc(p.name||"Custom")}</b>
    <button type="button" id="profileCopy">Copy JSON</button></div>
    <textarea id="profileJSON" aria-label="Profile JSON" readonly hidden></textarea>
    ${profileTable(fields)}${groups}${profileFixed(schema,true)}</div>`,"");
  $("profileCopy").onclick=e=>copyProfile(JSON.stringify(p,null,2),e.currentTarget);
}
function values(fields){
  return "<dl>"+Object.entries(fields).map(([k,v])=>"<dt>"+k+"</dt><dd>"+esc(v)+"</dd>").join("")+"</dl>";
}
async function manage(a,action){
  const req={action,sid:a.sid,name:a.name,id:a.active_id,pinned:!a.pinned};
  if(action==="incarnate")return incarnate(a);
  if(action==="fork")return forkAgent(a);
  if(action==="compare")return compareForks(a);
  if(action==="worker")return create(a);
  if(action==="decision")return createDecision(a);
  if(action==="release"){
    show("解除「"+a.name+"」的 Worker 关联？","<p>会话将独立显示，保留历史和已派发的任务。</p>","解除关联",()=>api(req));
    return;
  }
  if(action==="delete"){
    const running=!a.closed_at&&a.active_id;
    const warning=a.closed_at?"":`<p>${running?"将中断当前任务，":""}关闭终端并丢弃未发送的草稿。</p>`;
    show("删除「"+a.name+"」？",warning+"<p>会话移入本机回收目录，移除排队消息、相关定时消息和触发器。保留分叉、Worker、决策分身、偏好和工作文件。</p>",running?"中断并删除":"确认删除",async()=>{
      await api({...req,direct:!a.closed_at});
      drafts.delete(a.sid);
      pending.delete(a.sid);
      if(selected===a.sid){
        cli.close();
        selected="";
        inCLI=true;
        sessionStorage.removeItem("agent:"+data.cwd);
        if(location.hash.startsWith("#agent="))history.replaceState(null,"",location.pathname);
      }
    });
    $("confirm").classList.add("destructive");
    return;
  }
  if(action==="close"){
    const warning=a.active_id?"将中断当前任务并关闭终端。":"将关闭这个会话的原生终端。";
    const keep="历史记录会保留，未提交的终端草稿会丢失。";
    const pending=(a.queued||a.timer_count)?`<p>${a.queued} 条排队消息和 ${a.timer_count} 个发给它的定时器将暂停，重新打开后继续。</p>`:"";
    show("关闭「"+a.name+"」？","<p>"+warning+keep+"</p>"+pending,"关闭会话",()=>api(req));
    $("confirm").classList.add("destructive");
    return;
  }
  if(action==="interrupt"){
    show("中断「"+a.name+"」当前任务？","<p>保留会话。后续排队消息和定时器仍会执行。</p>","中断任务",()=>api(req));
    return;
  }
  if(action==="rename")return rename(a.sid);
  if(action==="details")return details(a);
  try{
    await api(req);
    error="";
    if(action==="reopen")return choose(a.sid,true);
  }catch(e){error=e.message}
  refresh();
}
function openMenu(el){
  const a=data.bySid.get(el.dataset.menu);
  if(!a)return;
  const canDelegate=!a.closed_at&&!a.patrol_sid;
  // parent_sid records provenance. An independent incarnation can create another.
  const canIncarnate=data.session_actions&&canDelegate&&!a.profile&&a.memory&&!a.owner_sid&&!a.decision_sid&&!a.goal;
  const options=[
    ["tab","openTab","在新标签页打开"],
    ["rename","pencil","重命名"],
    canDelegate&&!a.profile&&data.supports_decisions&&["decision","decisionIcon","创建 Goal 代理"],
    canDelegate&&data.supports_workers&&["worker","workerIcon","新建 Worker"],
    canIncarnate&&["incarnate","memoryIcon","分身"],
    data.session_actions&&!a.profile&&a.thread&&["fork","forkIcon","分叉 Fork"],
    data.supports_compare&&a.thread&&(a.parent_sid||forkPeers(a,data.agents).length)&&["compare","listIcon","Fork 方案对照"],
    ["pin","pin",a.pinned?"取消置顶":"置顶"],
    ["details","info","会话详情"],
    a.owner_sid&&["release","workerIcon","解除 Worker 关联"],
    a.active_id&&["interrupt","stopIcon","中断任务"],
    a.closed_at?["reopen","refreshIcon","重新打开"]:["close","close","关闭会话"],
    data.session_actions&&["delete","trashIcon","删除会话"]
  ].filter(Boolean);
  const panel=$("menu");
  panel.innerHTML=options.map(([id,symbol,label])=>`<button data-op="${id}">${icon(symbol)}${label}</button>`).join("");
  panel.onclick=e=>{
    const op=e.target.closest("button")?.dataset.op;
    if(!op)return;
    panel.hidePopover();
    if(op==="tab")return openTab(a.sid);
    manage(a,op);
  };
  const rect=el.getBoundingClientRect();
  panel.showPopover();
  panel.style.left=Math.max(8,rect.right-panel.offsetWidth)+"px";
  panel.style.top=Math.max(8,rect.bottom+panel.offsetHeight+8>innerHeight?rect.top-panel.offsetHeight-4:rect.bottom+4)+"px";
  panel.querySelector("button").focus();
}
$("searchBtn").onclick=()=>{
  const search=$("search");
  search.hidden=!search.hidden;
  if(!search.hidden)search.focus();
  else {search.value="";agentList();}
};
$("search").oninput=()=>{searchFolded.clear();agentList()};
$("search").onkeydown=e=>{if(e.key==="Escape")$("searchBtn").click()};
$("closeSession").onclick=()=>manage(current(),"close");
$("interrupt").onclick=()=>manage(current(),"interrupt");
$("reopen").onclick=()=>manage(current(),"reopen");
$("details").onclick=()=>details(current());

function profileField(key,f){
  const name=`name="profile_${esc(key)}"`;
  const label=`<span title="${esc(key)}">${esc(f.label)}</span>`;
  const help=f.help?`<p class="hint">${esc(f.help)}</p>`:"";
  let control;
  if(f.choices)control=`<select ${name}>${f.choices.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join("")}</select>`;
  else if(typeof f.default==="boolean")return `<div><label><input type="checkbox" ${name}>${label}</label>${help}</div>`;
  else if(typeof f.default==="number")control=`<input type="number" step="1" required ${name}
    ${f.min!=null?`min="${esc(f.min)}"`:""} ${f.max!=null?`max="${esc(f.max)}"`:""}>`;
  else control=`<textarea rows="2" ${name}></textarea>`;
  return `<div><label>${label}${control}</label>${help}</div>`;
}
function profileNames(key,label,names){
  const choices=Array.isArray(names)?names.filter(n=>typeof n==="string"):[];
  return `<div><label>${label}<input name="profile_${key}" autocomplete="off" placeholder="Comma-separated names"></label>
    <div class="profileNames">${choices.map(n=>`<button type="button" data-list="${key}" aria-pressed="false">${esc(n)}</button>`).join("")}</div></div>`;
}
function profileEditor(presets,schema){
  const groups=profileGroups(schema).map(([group,entries],i)=>`
    <details class="profileGroup" ${i===0?"open":""}><summary>${esc(group)}</summary>
      <div class="profileGrid">${entries.map(([k,f])=>profileField(k,f)).join("")}</div></details>`).join("");
  return `<section class="profileOptions"><label>Experiment Profile<select name="profile_choice">
    <option value="daily">Daily · Space defaults</option>
    ${presets.map((p,i)=>`<option value="${i}">${esc(p.name)}</option>`).join("")}
  </select></label>
  <div id="profileFields" hidden>
    <p id="profileAccess" class="hint" hidden>Full Access allows commands to read and modify files outside the experiment directory.</p>
    <div class="profileBar"><button type="button" id="profileReset">Reset to Preset</button>
      <button type="button" id="profileEdit">Edit JSON</button><button type="button" id="profileCopy">Copy JSON</button></div>
    <div id="profileImport" hidden>
      <label>Profile JSON<textarea id="profileJSON" rows="11" spellcheck="false"></textarea></label>
      <p class="hint">Use server names only. Keep credentials out of the profile.</p>
      <div class="profileBar"><button type="button" id="profileApply">Apply JSON</button>
        <button type="button" id="profileCancel">Cancel</button></div>
    </div>
    <fieldset id="profileForm">
    ${groups}
    <label>${profileLabels.prompt}<textarea name="profile_prompt" rows="4" maxlength="8000"></textarea></label>
    <div class="profileChecks">
      ${["preferences","project_docs","chat","web_search"].map(k=>
        `<label><input type="checkbox" name="profile_${k}">${profileLabels[k]}</label>`).join("")}
    </div>
    ${profileNames("skills",profileLabels.skills,schema?.skills||["kokoro","kokoro-space"])}
    ${profileNames("mcp",profileLabels.mcp,schema?.mcp||data.mcp_servers)}
    <p class="hint">Select a name or type it above. Skills and MCP servers can access external data.</p>
    <div class="profilePair"><label>${profileLabels.model}<input name="profile_model" maxlength="100" required></label>
      <label>${profileLabels.effort}<select name="profile_effort" required><option>none</option><option>minimal</option><option>low</option>
        <option>medium</option><option>high</option><option>xhigh</option><option>max</option><option>ultra</option><option>persistent</option></select></label></div>
    ${profileFixed(schema)}
    <label><input type="checkbox" name="save_profile">Save as New Preset${schema?"":" (configure memory separately)"}</label>
    <label hidden>Preset Name<input name="profile_name" maxlength="32" autocomplete="off" required></label>
    </fieldset>
  </div></section>`;
}

function bindProfileEditor(presets,schema){
  const m=$("modal").elements,choice=m.profile_choice,fields=$("profileFields"),form=$("profileForm");
  const defaults=profileDefaults(schema),json=$("profileJSON"),editor=$("profileImport");
  const control=k=>m.namedItem("profile_"+k);
  const names=k=>control(k).value.split(/[,，]/).map(x=>x.trim()).filter(Boolean);
  const chips=fields.querySelectorAll("[data-list]");
  let draftName;
  function syncAccess(){
    $("profileAccess").hidden=control("sandbox")?.value!=="danger-full-access";
  }
  control("sandbox")?.addEventListener("change",syncAccess);
  function syncNames(){
    for(const b of chips)b.setAttribute("aria-pressed",names(b.dataset.list).includes(b.textContent));
  }
  for(const b of chips)b.onclick=()=>{
    const key=b.dataset.list,set=new Set(names(key)),name=b.textContent;
    if(set.has(name))set.delete(name);else set.add(name);
    control(key).value=[...set].join(", ");syncNames();
  };
  m.profile_skills.oninput=m.profile_mcp.oninput=syncNames;
  function read(){
    return Object.fromEntries(Object.entries(defaults).map(([k,v])=>{
      const el=control(k);
      if(k==="name")return [k,m.save_profile.checked?el.value.trim():draftName];
      if(Array.isArray(v))return [k,names(k)];
      if(typeof v==="boolean")return [k,el.checked];
      if(typeof v==="number")return [k,el.valueAsNumber];
      return [k,k==="model"?el.value.trim():el.value];
    }));
  }
  function fill(p){
    draftName=p.name;
    for(const [k,v] of Object.entries(p)){
      const el=control(k);
      if(k==="name")el.value=m.save_profile.checked?v:"";
      else if(typeof v==="boolean")el.checked=v;
      else el.value=Array.isArray(v)?v.join(", "):v;
    }
    syncNames();syncAccess();
  }
  function edit(on){
    $("error").textContent="";
    editor.hidden=!on;form.hidden=form.disabled=$("profileEdit").hidden=on;
    if(on){json.value=JSON.stringify(read(),null,2);json.focus()}
    else json.value="";
  }
  function parse(){
    let p;
    try{p=JSON.parse(json.value)}catch{throw Error("Invalid JSON. Check the syntax and try again.")}
    if(!p||Array.isArray(p)||typeof p!=="object")throw Error("Enter a JSON object.");
    for(const key of Object.keys(p))if(!Object.hasOwn(defaults,key))throw Error("Unknown profile key "+key);
    for(const [k,v] of Object.entries(defaults)){
      const f=schema?.fields[k],el=control(k);
      if(!Object.hasOwn(p,k)&&f)p[k]=v;
      const value=p[k];
      if(Array.isArray(v)){
        if(!Array.isArray(value)||value.some(x=>typeof x!=="string"||!x.trim()||/[,，\r\n]/.test(x)))
          throw Error(k+" must be an array of names.");
        continue;
      }
      if(typeof value!==typeof v||
        typeof v==="number"&&(!Number.isSafeInteger(value)||value<f.min||value>f.max)||
        typeof v==="string"&&((el.maxLength>=0&&value.length>el.maxLength)||el.required&&!value.trim())||
        el.options&&![...el.options].some(o=>o.value===value))
        throw Error("Invalid value for "+(f?.label||k));
    }
    return p;
  }
  $("profileEdit").onclick=()=>edit(true);
  $("profileCancel").onclick=()=>edit(false);
  $("profileApply").onclick=()=>{
    try{fill(parse());edit(false)}catch(e){$("error").textContent=e.message}
  };
  $("profileCopy").onclick=async e=>{
    try{
      const text=JSON.stringify(editor.hidden?read():parse(),null,2);
      await copyProfile(text,e.currentTarget,()=>edit(true));
    }catch(err){$("error").textContent=err.message}
  };
  m.save_profile.onchange=()=>{
    m.profile_name.parentElement.hidden=m.profile_name.disabled=!m.save_profile.checked;
    if(m.save_profile.checked)m.profile_name.focus();
  };
  function render(){
    const p=presets[Number(choice.value)],active=choice.value!=="daily";
    edit(false);
    fields.hidden=form.disabled=!active;
    if(m.withMemory){
      const separate=active&&!!schema;
      m.withMemory.closest("section").hidden=separate;
      m.withMemory.checked=false;
      m.withMemory.onchange();
      m.withMemory.disabled=separate||(!schema&&p?.name==="Clean");
      $("memoryFields").querySelectorAll("label,#inheritNote").forEach(el=>el.hidden=active);
      if(!active){m.withHeartbeat.onchange();m.source.onchange()}
      $("memoryFields").querySelector(".hint").textContent=active?
        "Starts with empty private memory, no Worker and no heartbeat.":
        "记忆由独立的 Luna · Low 管理。直接提问时会额外调用，可按需查阅旧记录。";
    }
    m.save_profile.checked=false;m.save_profile.onchange();
    if(p)fill(profileSnapshot(p,schema));
  }
  choice.onchange=$("profileReset").onclick=render;
  render();
  return ()=>{
    if(choice.value==="daily")return {};
    if(!presets[Number(choice.value)])throw Error("Preset unavailable. Refresh and try again.");
    if(!editor.hidden)throw Error("Apply the JSON or cancel editing first.");
    return {profile:read(),save_profile:m.save_profile.checked};
  };
}

function create(owner){
  const title=owner?"为「"+owner.name+"」新建 Worker":"新建 Agent";
  const note=owner?'<p class="hint">独立保存对话，首次接入或收到任务时启动。负责人可以持续派发任务。</p>':"";
  const presets=data.supports_profiles?data.profiles:null;
  const schema=data.profile_schema,editor=presets?profileEditor(presets,schema):"";
  const memory=!owner&&data.supports_memory?`
    <section class="watchOptions">
      <label><input type="checkbox" name="withMemory">♡ KoKoRo · 长期记忆</label>
      <fieldset disabled hidden id="memoryFields">
        <p class="hint">记忆由独立的 Luna · Low 管理。直接提问时会额外调用，可按需查阅旧记录。</p>
        <label>初始记忆<select name="source"><option value="">空白记忆</option>
          ${data.agents.filter(a=>a.thread&&!a.closed_at).map(a=>`<option value="${esc(a.sid)}">继承 · ${esc(a.name)}</option>`).join("")}
        </select></label>
        <p class="hint" id="inheritNote" hidden>复制来源已完成的用户对话与答复，可能含私人资料。仅作独立快照，不同步之后的修改和删除。</p>
        <label>身份与职责<textarea name="identity" rows="2" maxlength="1500" placeholder="可选，例如负责 KoKoRo 项目的开发与维护"></textarea></label>
        <label>本体<select name="effort"><option value="high">Astra · High</option><option value="medium">Astra · Medium</option><option value="low">Astra · Low</option></select></label>
        ${data.supports_luna_workspace?'<label><input type="checkbox" name="lunaWorkspace">Luna 工作区 · 本地先给正文，后台异步复核</label>':""}
        <label><input type="checkbox" name="withWorker" checked>持久执行 Worker · Luna xhigh</label>
        <label><input type="checkbox" name="withHeartbeat">空闲时定期唤醒</label>
        <label hidden id="heartField">间隔（分钟）<input name="interval" type="number" min="1" max="525600" value="30" disabled required></label>
      </fieldset>
    </section>`:"";
  show(title,'<label>名称<input name="name" placeholder="例如 dev、设计、测试" maxlength="32" required autofocus autocomplete="off"></label>'+note+editor+memory,"创建",async v=>{
    const name=v.name.trim();
    if(data.agents.some(a=>a.name===name))throw Error("此名称已存在");
    const config=profileSubmission();
    if(v.withMemory&&!owner&&!(schema&&config.profile)){
      config.memory=config.profile?{worker:false}:{
        ...(v.lunaWorkspace?{workspace:true}:{}),worker:!!v.withWorker,source:v.source||null,identity:v.identity,effort:v.effort,
        heartbeat:v.withHeartbeat?Number(v.interval):0
      };
    }
    const a=await api({action:owner?"worker":"create",owner_sid:owner?.sid,name,...config});
    $("search").value="";
    if(owner){folded.delete(owner.sid);return}
    await choose(a.sid);
  });
  if(memory){
    const m=$("modal").elements;
    m.withMemory.onchange=()=>{$("memoryFields").hidden=$("memoryFields").disabled=!m.withMemory.checked};
    m.source.onchange=()=>{$("inheritNote").hidden=!m.source.value};
    m.withHeartbeat.onchange=()=>{$("heartField").hidden=m.interval.disabled=!m.withHeartbeat.checked};
  }
  const profileSubmission=presets?bindProfileEditor(presets,schema):()=>({});
}
function incarnate(a){
  show("创建分身 · "+a.name,`<label>分身名称<input id="incarnateName" name="new_name" maxlength="32" required autofocus autocomplete="off"></label>
    <p>分身与本体平级，保留来源链接。原生上下文继承到最近已完成的一轮。</p>
    <p class="hint">分身用已完成的直接对话建立独立的私有记忆。对话可能含私人资料。不会复制私人笔记、定时任务、权限或 Worker。</p>`,"创建分身",async v=>{
    const name=v.new_name.trim();
    if(!name)throw Error("请输入分身名称");
    if(data.agents.some(x=>x.name===name))throw Error("此名称已存在");
    const child=await api({action:"incarnate",sid:a.sid,name:a.name,new_name:name});
    if(!child?.sid||child.sid===a.sid)throw Error("未收到独立的分身编号，请刷新会话列表核对");
    $("search").value="";
    selectAgent(child.sid,true);
  });
}
async function forkAgent(a){
  show("从「"+a.name+"」分叉",'<div id="forkLoading" class="hint">正在读取已完成的轮次…</div>',"");
  const loading=$("forkLoading");
  try{
    const points=await api({action:"fork_points",sid:a.sid});
    if(!loading.isConnected||!$("dialog").open)return;
    if(!points.length){loading.textContent="还没有可以分叉的已完成轮次。";return}
    const choices=points.map((m,i)=>`<option value="${esc(m.turn)}">${i===0?"最近 · ":""}${stamp(m.ts)} · ${esc(m.preview)}</option>`).join("");
    show("从「"+a.name+"」分叉",`<label>新会话名称<input name="new_name" maxlength="32" autocomplete="off" required></label>
      <label>保留到这一轮<select name="last_turn_id">${choices}</select></label>
      <p class="hint">分叉会继承所选轮次及之前的对话，共用工作目录。排队任务和定时消息留在原会话。</p>`,"创建分叉",async v=>{
        const child=await api({action:"fork",sid:a.sid,name:a.name,new_name:v.new_name.trim(),last_turn_id:v.last_turn_id});
        $("search").value="";
        selectAgent(child.sid,true);
      });
    $("modal").elements.new_name.focus();
  }catch(e){if(loading.isConnected)loading.textContent=e.message}
}
function rename(sid){
  const agent=data.bySid.get(sid);
  if(!agent)return;
  show("重命名会话",'<label>新名称<input name="new_name" value="'+esc(agent.name)+'" maxlength="32" required autofocus autocomplete="off"></label>',"保存",v=>
    api({action:"rename",sid,name:agent.name,new_name:v.new_name.trim()}));
  $("modal").elements.new_name.select();
}

// Keep this in an existing static asset so a frontend refresh needs no server restart.
(()=>{
  const aside=document.querySelector("aside"),handle=document.getElementById("sidebarSizer");
  if(!aside||!handle)return;
  const key="kokoro.sidebar-width",base=270,min=220;
  const desktop=matchMedia("(min-width: 741px)");
  let preferred=base,width=base,drag=null;
  function bounds(){return {min,max:Math.max(min,Math.min(520,innerWidth-420))}}
  function clamp(value){const b=bounds();return Math.round(Math.max(b.min,Math.min(b.max,value)))}
  function apply(value=preferred,save=false){
    preferred=value;
    width=desktop.matches?clamp(preferred):preferred;
    if(save){
      preferred=width;
      try{localStorage.setItem(key,String(preferred))}catch{}
    }
    document.documentElement.style.setProperty("--sidebar-width",width+"px");
    handle.setAttribute("aria-valuemin",bounds().min);
    handle.setAttribute("aria-valuemax",bounds().max);
    handle.setAttribute("aria-valuenow",width);
    handle.setAttribute("aria-valuetext",width+" pixels");
  }
  try{
    const saved=Number(localStorage.getItem(key));
    if(Number.isFinite(saved)&&saved>0)preferred=saved;
  }catch{}
  apply(preferred);
  handle.addEventListener("pointerdown",event=>{
    if(!desktop.matches||event.button!==0)return;
    event.preventDefault();
    drag={id:event.pointerId};
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing-sidebar");
  });
  handle.addEventListener("pointermove",event=>{
    if(drag?.id===event.pointerId)apply(event.clientX-aside.getBoundingClientRect().left,true);
  });
  function stop(event){
    if(!drag||event.pointerId!==drag.id)return;
    drag=null;
    document.body.classList.remove("resizing-sidebar");
    if(handle.hasPointerCapture(event.pointerId))handle.releasePointerCapture(event.pointerId);
  }
  handle.addEventListener("pointerup",stop);
  handle.addEventListener("pointercancel",stop);
  handle.addEventListener("lostpointercapture",()=>{
    drag=null;
    document.body.classList.remove("resizing-sidebar");
  });
  handle.addEventListener("dblclick",event=>{
    if(!desktop.matches)return;
    event.preventDefault();
    apply(base,true);
  });
  handle.addEventListener("keydown",event=>{
    if(!desktop.matches)return;
    const step=event.shiftKey?40:12;
    if(event.key==="ArrowLeft")apply(width-step,true);
    else if(event.key==="ArrowRight")apply(width+step,true);
    else if(event.key==="Home")apply(base,true);
    else if(event.key==="End")apply(bounds().max,true);
    else return;
    event.preventDefault();
  });
  addEventListener("resize",()=>apply(preferred));
  addEventListener("storage",event=>{
    if(event.key!==key)return;
    const saved=Number(event.newValue);
    if(Number.isFinite(saved)&&saved>0)apply(saved);
  });
  desktop.addEventListener?.("change",()=>{
    document.body.classList.remove("resizing-sidebar");
    apply(preferred);
  });
})();
