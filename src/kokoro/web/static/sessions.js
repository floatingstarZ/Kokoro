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
      <small><span>记忆助手</span>Luna · low</small></span>${icon("chevron")}</button>
  </div></div>`;
}

function memoryEntry(entry,first){
  const done=entry.status==="ok";
  const local=entry.status==="TimeoutError"&&entry.hits.length>0;
  const label=local?"联想超时 · 本地检索 "+entry.hits.length+" 条":
    done?(entry.hits.length?"联想 "+entry.hits.length+" 条":"没有相关记忆"):
    ({running:"联想中",unknown:"无结果记录",TimeoutError:"联想超时"}[entry.status]||"联想未完成");
  const duration=Number.isFinite(entry.ms)?" · "+(entry.ms/1000).toFixed(2)+" 秒":"";
  return `<details class="recallEvent" ${first?"open":""}>
    <summary><span><time>#${esc(entry.id)} · ${stamp(entry.ts)}</time><b>${esc(label)}${duration}</b></span>
      <span class="stimulus">${esc(entry.body)}${entry.clipped?"…（节选）":""}</span></summary>
    <div class="recallHits">${entry.hits.map(n=>`<div><strong>#${esc(n.id)} · ${esc(n.kind)} · ${esc(n.source)}</strong>
      <div>${esc(n.body)}${n.clipped?"…（节选）":""}</div></div>`).join("")||
      `<p>${done?"本轮没有向本体提示旧记录。":"本轮没有可展示的联想结果。"}</p>`}</div>
  </details>`;
}

function openMemory(a){
  if(!a?.memory)return;
  show(a.name+"-记忆",`<section id="memoryPanel">
    <div class="memHead">${icon("memoryIcon")}<strong>记忆助手</strong> Luna · low <span>只读</span>
      <button type="button">刷新</button></div>
    <div class="memBody" aria-live="polite"></div></section>`,"");
  const panel=$("memoryPanel"),body=panel.querySelector(".memBody"),button=panel.querySelector("button");
  async function load(){
    button.disabled=true;
    body.textContent="正在读取记忆…";
    try{
      const {counts,events,usage}=await api({action:"memory-view",sid:a.sid});
      const cost=chatUsage.line(chatUsage.estimate(usage));
      panel.querySelector(".memHead span").textContent="只读 · "+(events[0]?.status==="running"?"联想中":"按需唤醒");
      body.innerHTML=`<div class="memStats">${[["E","经历"],["B","认知"],["I","意向"]].map(([k,label])=>
        `<div><span>${k} · ${label}</span><b>${esc(counts[k]||0)}</b></div>`).join("")}</div>
        ${cost?`<div class="memCost">记忆线程累计 · ${esc(cost)}（API 估算）</div>`:""}
        <h3>最近联想</h3><p>最多显示最近 20 次输入。提示给本体的记忆不一定被采用。</p>
        ${events.map((e,i)=>memoryEntry(e,!i)).join("")||"<p>还没有联想记录。首次直接向本体提问时会唤醒记忆助手。</p>"}`;
    }catch(e){body.textContent=e.message}
    finally{button.disabled=false}
  }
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
    node.memory=node.a.memory&&(match||(node.a.name+"-记忆 记忆助手 luna").toLowerCase().includes(q));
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
    fields["记忆助手"]="Luna · low，按需唤醒";
    fields["执行 Worker"]=data.agents.filter(x=>x.owner_sid===a.sid&&!x.closed_at)
      .map(x=>x.name+(x.worker_model?" · "+x.worker_model+" · "+x.worker_effort:"")).join("、")||"暂无";
    fields["继承记录"]=(a.memory.count||0)+" 轮 · 快照";
    fields["心跳"]=a.memory.heartbeat?(a.memory.heartbeat%60?a.memory.heartbeat+" 秒":a.memory.heartbeat/60+" 分钟"):"关闭";
  }
  if(a.worker_model)fields["派工模型"]=a.worker_model+" · "+a.worker_effort;
  if(a.profile){
    fields["原生终端"]="实验仅用记录模式";
    fields["工作目录"]="独立临时目录";
    fields["实验记录"]=data.shared+"/agents/"+a.name+"/experiment.jsonl";
    fields["实验配置"]=a.profile.name||"自定义";
    links.push(`<button type="button" data-profile="${esc(a.sid)}">查看实验配置 · ${esc(a.profile.name||"自定义")}</button>`);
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
function profileView(a){
  const p=a.profile;
  show("实验配置 · "+a.name,`<div class="profileSummary"><b>${esc(p.name||"自定义")}</b>
    ${profileRows(p,a.memory)}</div>`,"");
}
function profileRows(p,memory){
  const fields={长期记忆:memory?"开启":"关闭",提示词:p.prompt||"（空）",偏好:p.preferences?"开启":"关闭",技能:(p.skills||[]).join("、")||"无",
    MCP:(p.mcp||[]).join("、")||"无",项目文档:p.project_docs?"开启":"关闭",聊天:p.chat?"开启":"关闭",
    网页搜索:p.web_search?"开启":"关闭",模型:p.model||"默认",推理强度:p.effort||"默认"};
  return values(fields);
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

function profileEditor(presets){
  return `<section class="profileOptions"><label>实验配置<select name="profile_choice">
    <option value="daily">Daily · 使用 Space 默认配置</option>
    ${presets.map((p,i)=>`<option value="${i}">${esc(p.name)}</option>`).join("")}
  </select></label><p class="hint">Clean 每题独立。Researcher 默认允许搜索。实验仅用记录模式。</p>
  <div id="profileFields" hidden>
    <p class="hint" id="trialMode"></p>
    <label>提示词<textarea name="profile_prompt" rows="4" maxlength="8000"></textarea></label>
    <div class="profileChecks">
      <label><input type="checkbox" name="profile_preferences">偏好</label>
      <label><input type="checkbox" name="profile_project_docs">项目文档</label>
      <label><input type="checkbox" name="profile_chat">接收聊天</label>
      <label><input type="checkbox" name="profile_web_search">允许网页搜索</label>
    </div>
    <label>技能（逗号分隔）<input name="profile_skills" placeholder="kokoro, kokoro-space"></label>
    <p class="hint">仅支持 kokoro 和 kokoro-space。群聊发言需要 kokoro-space。</p>
    <label>MCP（逗号分隔）<input name="profile_mcp" placeholder="例如 browser, filesystem"></label>
    <p class="hint">填写 Space 配置中已启用的服务名。启用技能或 MCP 后，工具可能访问外部数据。</p>
    <div class="profilePair"><label>模型<input name="profile_model" maxlength="100" required></label>
      <label>推理强度<select name="profile_effort" required><option>none</option><option>minimal</option><option>low</option>
        <option>medium</option><option>high</option><option>xhigh</option><option>max</option><option>ultra</option><option>persistent</option></select></label></div>
    <label><input type="checkbox" name="save_profile">另存为新预设（长期记忆单独选择）</label>
    <label hidden>预设名称<input name="profile_name" maxlength="32" autocomplete="off" required></label>
  </div></section>`;
}

function profileSubmission(presets){
  const m=$("modal").elements;
  if(!m.profile_choice||m.profile_choice.value==="daily")return {};
  const base=presets[Number(m.profile_choice.value)];
  if(!base)throw Error("实验预设不存在，请刷新后重试");
  const list=field=>m[field].value.split(",").map(x=>x.trim()).filter(Boolean);
  const save=m.save_profile.checked;
  const profile={
    name:save?m.profile_name.value.trim():base.name,
    prompt:m.profile_prompt.value,model:m.profile_model.value.trim(),effort:m.profile_effort.value,
    preferences:m.profile_preferences.checked,skills:list("profile_skills"),mcp:list("profile_mcp"),
    project_docs:m.profile_project_docs.checked,chat:m.profile_chat.checked,web_search:m.profile_web_search.checked
  };
  return {profile,save_profile:save};
}

function bindProfileEditor(presets){
  const m=$("modal").elements, choice=m.profile_choice;
  const render=()=>{
    const fields=$("profileFields"),p=presets[Number(choice.value)];
    const active=choice.value!=="daily";
    fields.hidden=!active;
    fields.querySelectorAll("input,textarea,select").forEach(el=>el.disabled=!active);
    if(m.withMemory){
      const clean=p?.name==="Clean";
      m.withMemory.checked=false;
      m.withMemory.onchange();
      m.withMemory.disabled=clean;
      $("memoryFields").querySelectorAll("label,#inheritNote").forEach(el=>el.hidden=active);
      if(!active){m.withHeartbeat.onchange();m.source.onchange()}
      $("memoryFields").querySelector(".hint").textContent=active?
        "为本次实验创建空白私有记忆。不会继承旧对话、创建 Worker 或启动心跳。":
        "记忆由独立的 Luna · Low 管理。直接提问时会额外调用，可按需查阅旧记录。";
    }
    m.save_profile.checked=false;
    if(!p)return;
    m.profile_name.value="";m.profile_prompt.value=p.prompt||"";
    m.profile_preferences.checked=!!p.preferences;m.profile_project_docs.checked=!!p.project_docs;
    m.profile_chat.checked=!!p.chat;m.profile_web_search.checked=!!p.web_search;
    m.profile_skills.value=(p.skills||[]).join(", ");m.profile_mcp.value=(p.mcp||[]).join(", ");
    m.profile_model.value=p.model||"";m.profile_effort.value=p.effort||"high";
    m.save_profile.onchange();
  };
  const describe=()=>{
    const keep=m.profile_preferences.checked||m.profile_chat.checked||m.profile_web_search.checked||
      m.profile_skills.value.trim()||m.profile_mcp.value.trim()||m.withMemory?.checked;
    $("trialMode").textContent=keep?"当前配置会保留本会话的上下文，Codex 可能提供内置工具。":
      "每题从空白开始，不带工具。可在记录页回看历史。";
  };
  choice.onchange=()=>{render();describe()};
  $("profileFields").oninput=describe;
  if(m.withMemory)m.withMemory.addEventListener("change",describe);
  m.save_profile.onchange=()=>{
    m.profile_name.parentElement.hidden=m.profile_name.disabled=!m.save_profile.checked;
    if(m.save_profile.checked)m.profile_name.focus();
  };
  render();
}

function create(owner){
  const title=owner?"为「"+owner.name+"」新建 Worker":"新建 Agent";
  const note=owner?'<p class="hint">独立保存对话，首次接入或收到任务时启动。负责人可以持续派发任务。</p>':"";
  const presets=data.supports_profiles?data.profiles:null;
  const editor=presets?profileEditor(presets):"";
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
        <label><input type="checkbox" name="withWorker" checked>持久执行 Worker · Luna xhigh</label>
        <label><input type="checkbox" name="withHeartbeat">空闲时定期唤醒</label>
        <label hidden id="heartField">间隔（分钟）<input name="interval" type="number" min="1" max="525600" value="30" disabled required></label>
      </fieldset>
    </section>`:"";
  show(title,'<label>名称<input name="name" placeholder="例如 dev、设计、测试" maxlength="32" required autofocus autocomplete="off"></label>'+note+editor+memory,"创建",async v=>{
    const name=v.name.trim();
    if(data.agents.some(a=>a.name===name))throw Error("此名称已存在");
    const config=profileSubmission(presets);
    if(v.withMemory&&!owner){
      config.memory=config.profile?{worker:false}:{
        worker:!!v.withWorker,source:v.source||null,identity:v.identity,effort:v.effort,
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
  if(presets)bindProfileEditor(presets);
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
