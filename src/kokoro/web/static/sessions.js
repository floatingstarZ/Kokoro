"use strict";
const folded=new Set(), searchFolded=new Set();
const visibleDepth=3;
let reveal=false;
const sourceSid=a=>a.decision_sid||a.patrol_sid||a.owner_sid||a.parent_sid;
const sourceIcon=a=>a.decision_sid?"decisionIcon":a.patrol_sid?"clock":a.owner_sid?"workerIcon":"forkIcon";
function agentRow(a,count,expanded,nested){
  const label=esc(a.name);
  const origin=a.decision_sid?(a.decision_name?"主 Agent · "+a.decision_name:"主 Agent 已移除"):
    a.patrol_sid?(a.patrol_name?"巡检 · "+a.patrol_name:"KoKoRo 已移除"):
    a.owner_sid?(a.owner_name?"负责人 · "+a.owner_name:"负责人已移除"):
    a.parent_sid?(a.parent_name?"分叉自 "+a.parent_name:"来源已移除"):"";
  const toggle=(expanded?"收起":"展开")+"「"+label+"」的 "+count+" 个子会话";
  return `<div class="agent-row ${selected===a.sid?"active":""}">
    <button class="agent" data-sid="${a.sid}" title="${label}${origin?" · "+esc(origin):""}">${avatar(a.name)}
      <span class="identity"><b>${label}</b>${status(a)}
      ${!nested&&origin?`<span class="origin">${icon(sourceIcon(a))}${esc(origin)}</span>`:""}</span></button>
    ${a.pinned?'<span class="pinmark">'+icon("pin")+'</span>':""}
    ${count?`<button class="fold" data-fold="${a.sid}" aria-expanded="${expanded}" aria-label="${toggle}" title="${toggle}">${count}${icon("chevron")}</button>`:""}
    <button class="icon more" data-menu="${a.sid}" title="会话操作" aria-label="会话操作 ${label}">${icon("more")}</button></div>`;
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
    if(!q||node.a.name.toLowerCase().includes(q)){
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
    return list.sort((a,b)=>b.pinned-a.pinned).map(({a,children,containsSelection})=>{
      const visible=children.filter(n=>n.visible);
      const expanded=!hidden.has(a.sid);
      const row=agentRow(a,visible.length,expanded,depth>0 && depth<=visibleDepth);
      const branch=visible.length && expanded
        ? `<div class="branches${depth>=visibleDepth?" deep":""}" role="group" aria-label="${esc(a.name)} 的子会话">${group(visible,depth+1)}</div>`:"";
      return `<div class="node${a.decision_sid?" twin":a.patrol_sid?" patrol":a.owner_sid?" worker":""}${containsSelection?" ancestor":""}">${row}${branch}</div>`;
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
  const agents=data.agents.filter(a=>!a.closed_at);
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
  if(data.shared)fields["会话目录"]=data.shared+"/agents/"+a.name;
  if(a.patrol_sid)fields["下次巡检"]=a.patrol_due?stamp(a.patrol_due):"已停止";
  if(a.closed_at)fields["关闭时间"]=stamp(a.closed_at);
  const links=[];
  for(const x of data.agents){
    const role=x.sid===a.decision_sid?"主 Agent":x.decision_sid===a.sid?"KoKoRo":
      x.sid===a.patrol_sid?"负责决策":x.patrol_sid===a.sid?"目标巡检":
      x.sid===a.owner_sid?"负责人":x.owner_sid===a.sid?"Worker":
      x.sid===a.parent_sid?"来源":x.parent_sid===a.sid?"分叉":"";
    if(!role)continue;
    const iconId=sourceIcon(x.sid===sourceSid(a)?a:x);
    links.push(`<button type="button" data-relative="${x.sid}">${icon(iconId)}${role} · ${esc(x.name)}</button>`);
  }
  if(a.decision_sid&&!a.decision_name)fields["主 Agent"]="原会话已移除";
  if(a.patrol_sid&&!a.patrol_name)fields["KoKoRo"]="原会话已移除";
  if(a.owner_sid&&!a.owner_name)fields["负责人"]="原会话已移除";
  if(a.parent_sid&&!a.parent_name)fields["分叉来源"]="原会话已移除";
  show("会话详情",'<div id="relatives">'+links.join("")+"</div>"+values(fields),"");
  $("relatives").onclick=e=>{
    const sid=e.target.closest("button")?.dataset.relative;
    if(sid){$("dialog").close();$("search").value="";choose(sid)}
  };
}
function values(fields){
  return "<dl>"+Object.entries(fields).map(([k,v])=>"<dt>"+k+"</dt><dd>"+esc(v)+"</dd>").join("")+"</dl>";
}
async function manage(a,action){
  const req={action,sid:a.sid,name:a.name,id:a.active_id,pinned:!a.pinned};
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
  const a=data.agents.find(a=>a.sid===el.dataset.menu);
  if(!a)return;
  const options=[["rename","pencil","重命名"],["pin","pin",a.pinned?"取消置顶":"置顶"],["details","info","会话详情"]];
  if(data.session_actions&&a.thread)options.splice(1,0,["fork","forkIcon","分叉 Fork"]);
  if(data.supports_compare&&a.thread&&(a.parent_sid||forkPeers(a,data.agents).length))
    options.splice(2,0,["compare","listIcon","Fork 方案对照"]);
  if(data.supports_workers&&!a.closed_at&&!a.patrol_sid)options.splice(1,0,["worker","workerIcon","新建 Worker"]);
  if(data.supports_decisions&&!a.closed_at&&!a.patrol_sid)options.splice(1,0,["decision","decisionIcon","创建 KoKoRo"]);
  options.unshift(["tab","openTab","在新标签页打开"]);
  if(a.owner_sid)options.push(["release","workerIcon","解除 Worker 关联"]);
  if(a.active_id)options.push(["interrupt","stopIcon","中断任务"]);
  options.push(a.closed_at?["reopen","refreshIcon","重新打开"]:["close","close","关闭会话"]);
  if(data.session_actions)options.push(["delete","trashIcon","删除会话"]);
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

function create(owner){
  const title=owner?"为「"+owner.name+"」新建 Worker":"新建 Agent";
  const note=owner?'<p class="hint">独立保存对话，首次接入或收到任务时启动。负责人可以持续派发任务。</p>':"";
  show(title,'<label>名称<input name="name" placeholder="例如 dev、设计、测试" maxlength="32" required autofocus autocomplete="off"></label>'+note,"创建",async v=>{
    const name=v.name.trim();
    if(data.agents.some(a=>a.name===name))throw Error("此名称已存在");
    const a=await api({action:owner?"worker":"create",owner_sid:owner?.sid,name});
    $("search").value="";
    if(owner){folded.delete(owner.sid);return}
    await choose(a.sid);
  });
}
function renderGoal(g,closed){
  const n=g.accepted.length,done=n===g.count;
  const control=done||closed?"":g.paused?button("goal-resume","继续",""):button("goal-pause","暂停","");
  const label=done?"已达成":g.paused?"已暂停":"已验收";
  const items=g.accepted.map(i=>`<li><strong>${esc(i.title)}</strong> · ${esc(i.evidence)}</li>`).join("");
  const w=g.patrol&&data.agents.find(a=>a.sid===g.patrol.sid&&a.patrol_sid===selected);
  const busy=w&&(w.queued||w.active_id||["unknown","sending"].includes(w.state));
  const next=!w?"已移除":w.closed_at?"已关闭":!w.patrol_due?"已停止":busy?(w.state==="unknown"?"待核对":w.queued?"巡检排队中":"巡检中"):
    "下次 "+new Date(w.patrol_due*1000).toLocaleTimeString("zh-CN",{hour12:false,hour:"2-digit",minute:"2-digit"});
  const watch=g.patrol?`<div class="watch">
    ${w?`<button data-sid="${w.sid}" title="查看巡检记录">${icon("clock")}${esc(w.name)}</button>`:"目标巡检"}
    <span title="${stamp(w?.patrol_due)}">${next}</span>
    ${w?.patrol_due&&!busy?button("goal-check","立即巡检",""):""}</div>`:"";
  replace("goalBar",`<div><b>${icon("decisionIcon")}Goal · ${label} ${n}/${g.count}</b>
    <progress value="${n}" max="${g.count}"></progress>${control}</div>${watch}
    <details><summary>${esc(g.objective)}</summary>
    ${g.focus?"<p>重点 · "+esc(g.focus)+"</p>":""}${items?"<ol>"+items+"</ol>":""}
    ${w?`<p>每 ${g.patrol.minutes} 分钟巡检 · ${g.patrol.search?"按需联网调研":"不联网调研"} · 由 KoKoRo 决策</p>`:""}
    ${control?"<small>暂停后停止新派工，已派任务会继续。</small>":""}</details>`);
}
function createDecision(source){
  const request_id=crypto.randomUUID();
  show("创建 KoKoRo",`<div class="twinIntro">
    <b>${icon("decisionIcon")}${esc(source.name)} 的决策分身</b>
    <p>分身从已完成的对话了解目标与偏好，只做决策，由自己的 Worker 执行。</p></div>
    <label>名称<input name="name" placeholder="留空，由主 Agent 命名" maxlength="32" autocomplete="off"></label>
    <p class="twinHint" id="namingHint">留空将发消息请主 Agent 取名，之后可改。</p>
    <div class="twinMode"><label><input type="radio" name="mode" value="normal" checked>普通</label>
    <label><input type="radio" name="mode" value="goal">Goal</label></div>
    <p class="twinHint" id="normalHint">先和你对齐目标、计划和偏好，等你给任务再行动。</p>
    <fieldset id="goalFields" hidden disabled>
      <label>推进目标<textarea name="objective" rows="2" maxlength="1000" required placeholder="例如，改进远程终端的操作体验"></textarea></label>
      <label>成果数量<input type="number" name="count" min="1" max="100" value="1" required></label>
      <label>重点与约束<input name="focus" maxlength="500" placeholder="例如，优先 TUI，保留快捷键"></label>
      ${data.supports_patrol?`<section class="watchOptions">
        <label><input type="checkbox" name="watch" checked>${icon("clock")}独立巡检</label>
        <fieldset id="patrolFields">
          <label>每<input type="number" name="minutes" min="1" max="525600" value="30" required>分钟</label>
          <label><input type="checkbox" name="research" checked>按需联网调研</label>
        </fieldset>
        <p class="twinHint">巡检员关注进展，有新发现再通知分身。</p>
      </section>`:""}
      <p class="twinHint">创建即派工。成果逐项验收，达标即停。</p>
    </fieldset>`, "创建并对齐",async v=>{
      const goal=v.mode==="goal"?{objective:v.objective.trim(),count:Number(v.count),focus:v.focus.trim()}:null;
      if(goal&&v.watch)goal.patrol={minutes:Number(v.minutes),search:!!v.research};
      const child=await api({action:"decision",sid:source.sid,name:v.name.trim(),goal,request_id});
      $("search").value="";
      folded.delete(source.sid);
      selectAgent(child.sid);
      inCLI=false;
    });
  if($("patrolFields"))document.querySelector(".watchOptions input").onchange=e=>{
    $("patrolFields").disabled=$("patrolFields").hidden=!e.target.checked;
  };
  document.querySelector(".twinMode").onchange=e=>{
    const goal=e.target.value==="goal";
    $("namingHint").hidden=$("normalHint").hidden=goal;
    $("goalFields").hidden=$("goalFields").disabled=!goal;
    $("confirm").textContent=goal?"创建并启动 Goal":"创建并对齐";
  };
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
  const agent=data.agents.find(a=>a.sid===sid);
  if(!agent)return;
  show("重命名会话",'<label>新名称<input name="new_name" value="'+esc(agent.name)+'" maxlength="32" required autofocus autocomplete="off"></label>',"保存",v=>
    api({action:"rename",sid,name:agent.name,new_name:v.new_name.trim()}));
  $("modal").elements.new_name.select();
}
