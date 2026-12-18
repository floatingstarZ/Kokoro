"use strict";
const folded=new Set(), searchFolded=new Set();
const visibleDepth=3;
let reveal=false;
const sourceSid=a=>a.decision_sid||a.patrol_sid||a.owner_sid||a.parent_sid;
const sourceIcon=a=>a.decision_sid?"decisionIcon":a.patrol_sid?"clock":a.owner_sid?"workerIcon":"forkIcon";
function agentRow(a,count,expanded,nested,blocked,partial){
  const label=esc(a.name);
  const origin=a.decision_sid?(a.decision_name?"主 Agent · "+a.decision_name:"主 Agent 已移除"):
    a.patrol_sid?(a.patrol_name?"巡检 · "+a.patrol_name:"KoKoRo 已移除"):
    a.owner_sid?(a.owner_name?"负责人 · "+a.owner_name:"负责人已移除"):
    a.parent_sid?(a.parent_name?"分叉自 "+a.parent_name:"来源已移除"):"";
  const warning=goalBlockCount(blocked,partial);
  const toggle=(expanded?"收起":"展开")+"「"+label+"」的 "+count+" 个子会话";
  return `<div class="agent-row ${selected===a.sid?"active":""}">
    <button class="agent" data-sid="${a.sid}" title="${label}${origin?" · "+esc(origin):""}">${avatar(a.name)}
      <span class="identity"><b>${label}</b>${status(a)}
      ${!nested&&origin?`<span class="origin">${icon(sourceIcon(a))}${esc(origin)}</span>`:""}</span></button>
    ${a.pinned?'<span class="pinmark">'+icon("pin")+'</span>':""}
    ${count?`<button class="fold" data-fold="${a.sid}" aria-expanded="${expanded}" aria-label="${toggle}" title="${toggle}">${count}${icon("chevron")}</button>`:""}
    <button class="icon more" data-menu="${a.sid}" title="会话操作" aria-label="会话操作 ${label}">${icon("more")}</button>
    ${a.goal?`<button class="goalJump" data-goal="${esc(a.sid)}" aria-label="查看${label}的团队进展">
      ${goalLabel(a,a.goal.paused?"已暂停 ":"进展 ")}${warning?`<span>阻塞 ${warning}</span>`:""}${icon("chevron")}</button>`:""}</div>`;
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
    return list.sort((a,b)=>b.pinned-a.pinned).map(({a,children,containsSelection,blocked,partial})=>{
      const visible=children.filter(n=>n.visible);
      const expanded=!hidden.has(a.sid);
      const row=agentRow(a,visible.length,expanded,depth>0 && depth<=visibleDepth,blocked,partial);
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
// A session may have both an approval and several blocked turns. Keep each identity
// from the locked snapshot; the sidebar tree and the recent log are only views.
let attentionItems=null, attentionFocus=null, attentionProblem="", attentionSupported=false;
let reviewHistory=null;
const pendingNeeds=new Map();
const needKey=({sid,kind,id})=>JSON.stringify([sid,kind,id]);
const isSubmitting=item=>!!item&&pendingNeeds.has(needKey(item));
const sameNeed=(a,b)=>a&&b&&a.sid===b.sid&&a.kind===b.kind&&a.id===b.id;
const needAttrs=item=>`data-need="${esc(item.id)}" data-owner="${esc(item.sid)}" data-kind="${item.kind}"`;
const approvalLabel=method=>method==="item/commandExecution/requestApproval"?"执行命令":
  method==="item/fileChange/requestApproval"?"修改文件":method;

function resetAttention(){
  if(attentionFocus){
    $("messages")._version=null;
    $("messages").querySelector("article.located")?.classList.remove("located");
  }
  attentionFocus=null;
  $("attentionBar").hidden=true;
}
function checkedNeeds(items,reviews){
  const agents=new Map(),unique=new Map(),waiting=new Set(),blocked=new Set();
  // The same snapshot proves one approval per waiting SID and at least one
  // review per unknown SID. Other work or closure may mask additional reviews.
  for(const a of data.agents){
    if(items.length)agents.set(a.sid,a);
    if(a.closed_at)continue;
    if(a.state==="waiting")waiting.add(a.sid);
    if(a.state==="unknown")blocked.add(a.sid);
  }
  if(items.length&&agents.size!==data.agents.length)return null;
  for(const i of items){
    const a=agents.get(i?.sid);
    if(!a||typeof i.id!=="string"||!i.id||!(i.kind==="review"&&Number.isFinite(i.ts)||
        i.kind==="approval"&&i.method))return null;
    // Message ids and request fingerprints are unique across sessions. Never
    // pick between conflicting owners, payloads or two requests for one SID.
    const key=i.kind+":"+i.id,old=unique.get(key);
    if(old){
      if(JSON.stringify(i)!==JSON.stringify(old))return null;
      continue;
    }
    if(i.kind==="approval"){
      if(!waiting.delete(i.sid))return null;
    }else{
      if(!a.closed_at&&!["unknown","waiting","running","sending"].includes(a.state))return null;
      blocked.delete(i.sid);
    }
    unique.set(key,i);
  }
  if(waiting.size||blocked.size)return null;
  if(reviews?.some(id=>unique.get("review:"+id)?.sid!==selected))return null;
  return Array.from(unique.values(),i=>({...i,agent:agents.get(i.sid)}));
}
function syncAttention(items){
  // A version hit omits the log. Keep just the known local review IDs, never
  // infer that a record outside this window has been resolved.
  let reviews;
  if(!inCLI&&data?.selected){
    if(data.messages){
      reviews=data.messages.filter(m=>!m.inherited&&m.state==="unknown").map(m=>m.id);
      reviewHistory={sid:selected,version:data.history_version,ids:reviews};
    }else if(data.history_version&&reviewHistory?.sid===selected&&reviewHistory.version===data.history_version){
      reviews=reviewHistory.ids;
    }
  }
  attentionSupported ||= Array.isArray(items)||!!data?.approval?.key||!!data?.attention_error;
  attentionItems=Array.isArray(items)?checkedNeeds(items,reviews):null;
  if(attentionItems&&data.approval&&!matchesApproval(data.approval,
      attentionItems.find(i=>i.kind==="approval"&&i.sid===selected)))attentionItems=null;
  attentionProblem=data?.attention_error||(!attentionItems&&Array.isArray(items)?"待办记录存在冲突，请重新核实":"");
  // Re-read a locally rejected list on the next scheduled poll.
  if(!attentionItems&&Array.isArray(items))data.state_version=null;
  // refresh() supersedes all pre-response reads. A failed read cannot unlock a submission.
  if(attentionItems||items===undefined&&!attentionSupported){
    for(const [key,op] of pendingNeeds)if(op.done)pendingNeeds.delete(key);
  }
  const count=attentionItems?.length;
  $("attentionCount").textContent=count??"—";
  $("attentionBtn").classList.toggle("due",!!count);
  $("toggle").classList.toggle("hasAttention",!!count);
  if($("dialog").open&&$("attentionList"))renderAttentionList();
  if(!attentionItems){
    lockAttention(true);
    if(attentionFocus)attentionBar("无法读取待办",null,true);
    if(attentionProblem)notice(attentionProblem);
  }
}
function matchesApproval(req,item){
  return item&&req?.key===item.id&&req.kind===item.method&&req.details?.threadId===item.agent.thread&&req.message_id&&req.token;
}
function approvalControls(req){
  const {command,grantRoot,cwd,reason}=req.details||{};
  const details={command,grantRoot,cwd,reason,...req.details};
  return "<b>需要你审批 · "+esc(approvalLabel(req.kind))+"</b><pre>"+esc(JSON.stringify(details,null,2))+"</pre>"+
    button("decline","拒绝",req.token)+button("accept","允许这一次",req.token);
}
const nextNeed=sid=>attentionItems.find(i=>i.sid===sid)||attentionItems[0];
function attentionNav(){
  return '<div class="needNav"><button type="button" data-back>← 全部 '+attentionItems.length+
    '</button><button type="button" data-open>打开原会话'+icon("chevron")+'</button></div>';
}
function renderAttentionList(){
  const box=$("attentionList"),f=box.item;
  const reason=attentionProblem||"未能读取待办，请检查连接和后台版本。";
  const unavailable='<p role="alert">'+esc(reason)+'</p><button type="button" data-retry>重试</button>';
  if(!attentionItems){
    if(f)delete f.detail;
    return replace("attentionList",unavailable);
  }
  if(f){
    const live=attentionItems.find(i=>sameNeed(i,f)),busy=isSubmitting(f);
    if(!live&&busy)return replace("attentionList",'<button type="button" data-back>← 全部</button><p role="status">正在核实…</p>');
    if(live){
      // Cache only this selection. Every poll must still include its exact identity.
      f.checking=false;
      f.detail=live.detail||f.detail||null;
      const {record:m,approval:req}=f.detail||{},a=live.agent;
      if(!m||m.name!==a.name||(f.kind==="review"?m.id!==f.id||m.state!=="unknown"||req:
          !matchesApproval(req,live)||m.id!==req.message_id||m.state!=="running"||m.turn!==req.details.turnId))
        return replace("attentionList",attentionNav()+unavailable);
      const status=!busy&&f.feedback?`<p role="alert">${esc(f.feedback)}</p>`:"";
      const content=req?approvalControls(req):
        `<p class="needResult">${esc(m.output||unknownResult)}</p>`+reviewButton(m.id);
      replace("attentionList",attentionNav()+`<div id="attentionDetail" data-record="msg:${esc(m.id)}">
        <strong>${esc(a.name)}</strong> · ${a.closed_at?"已关闭 · ":""}${req?"待审批":"待核对"}${busy?'<span role="status"> · 正在核实…</span>':""}
        <small>${esc(messageSource(m))} · ${stamp(m.ts)}</small>
        <p class="needBody">${esc(m.body)}</p>${status}${content}</div>`);
      for(const b of box.querySelectorAll("[data-action]"))b.disabled=busy;
      return;
    }
    box.item=null;
    box.next=f.sid;
    box.scrollTop=0;
  }
  const next=box.next&&nextNeed(box.next);
  const items=next?[next,...attentionItems.filter(i=>i!==next)]:attentionItems;
  const rows=items.map(item=>{
    const {agent:a,kind,method,ts,preview}=item, review=kind==="review";
    const short=preview&&Array.from(preview.trim().replace(/\s+/g," "));
    const detail=review?(short?.length?short.slice(0,64).join("")+(short.length>64?"…":""):"结果未确认，请核对记录"):approvalLabel(method);
    return `<button type="button" ${needAttrs(item)}>${avatar(a.name)}
      <span><b>${next===item?"下一项 · ":""}${esc(a.name)}</b><small>${a.closed_at?"已关闭 · ":""}${esc(detail)}</small></span>
      <span>${review?"待核对":"待审批"}${ts?`<time title="${stamp(ts)}">${time(ts)}</time>`:""}</span>${icon("chevron")}</button>`;
  });
  replace("attentionList",rows.join("")||'<p class="hint">暂无需要处理的事项。</p>');
}
$("attentionBtn").onclick=()=>{
  if(narrow.matches)document.body.classList.remove("collapsed");
  show("需要我处理",'<div id="attentionList"></div>',"");
  $("attentionList").onclick=attentionClick;
  renderAttentionList();
  refresh();
};
$("dialog").addEventListener("close",()=>{
  if(!$("dialog").open)$("attentionList")?.remove();
});
$("attentionBar").onclick=attentionClick;
function attentionClick(e){
  const b=e.target.closest("button"),box=e.currentTarget;
  if(!b||!b.isConnected||b.dataset.action||box===$("attentionBar")&&narrow.matches&&document.body.classList.contains("collapsed"))return;
  if(b.hasAttribute("data-retry")){
    if(box.item)delete box.item.detail;
    if(attentionFocus)$("messages")._version=null;
    return refresh();
  }
  if(b.hasAttribute("data-back")){
    box.item=box.next=null;
    renderAttentionList();
    return refresh();
  }
  if(b.hasAttribute("data-list"))return $("attentionBtn").click();
  if(b.hasAttribute("data-end")){resetAttention();return refresh()}
  const item=b.hasAttribute("data-open")?box.item:{id:b.dataset.need,sid:b.dataset.owner,kind:b.dataset.kind};
  if(!attentionItems?.some(i=>sameNeed(i,item)))return refresh();
  const {sid,kind,id}=item;
  if(box===$("attentionList")&&!b.hasAttribute("data-open")){
    box.item=item;
    box.scrollTop=0;
    replace("attentionList",attentionNav()+'<p role="status">正在读取原记录…</p>');
    return refresh();
  }
  $("dialog").close();
  $("search").value="";
  if(selected===sid&&inCLI)cli.close();
  selectAgent(sid);
  inCLI=false;
  replyFocus=0;
  attentionFocus={sid,kind,id,locate:true};
  attentionBar("正在定位…");
  refresh();
}
function attentionBar(label,next,retry=false){
  $("attentionBar").hidden=false;
  const more=next?`<button ${needAttrs(next)}>下一项 · <b>${esc(next.agent.name)}</b>${icon("chevron")}</button>`:
    retry?'<button data-retry>重试</button>':`<button data-list>全部 ${attentionItems?.length??""}</button>`;
  replace("attentionBar",`<span role="status">${esc(label)}</span>${more}
    <button class="icon" data-end aria-label="退出待办定位">${icon("close")}</button>`);
}
function lockAttention(disabled){
  const req=data?.approval;
  const busy=req&&isSubmitting({sid:selected,kind:"approval",id:req.key||req.token});
  for(const b of $("approval").querySelectorAll("button"))b.disabled=disabled||!!busy;
  for(const b of $("messages").querySelectorAll('[data-action="review"]')){
    b.disabled=disabled||isSubmitting({sid:selected,kind:"review",id:b.dataset.id})||
      !!attentionFocus&&(attentionFocus.kind!=="review"||attentionFocus.id!==b.dataset.id);
  }
}
function renderAttention(a){
  const f=attentionFocus,req=data.approval;
  const approval=req&&attentionItems?.find(i=>i.kind==="approval"&&i.sid===a.sid);
  const legacy=!attentionSupported&&data.attention===undefined;
  // A replacement on the same turn must be opened separately, never substituted
  // under an approval button the user was about to press.
  const showRequest=req&&!a.closed_at&&(legacy||matchesApproval(req,approval))&&(!f||sameNeed(f,approval));
  replace("approval",showRequest?approvalControls(req):"");
  lockAttention(!attentionItems&&(!legacy||!!f));
  if(!f||!attentionItems)return;
  const live=attentionItems.find(i=>sameNeed(i,f));
  if(!live){
    $("messages").querySelector("article.located")?.classList.remove("located");
    if(isSubmitting(f))return attentionBar("正在核实…");
    const next=nextNeed(f.sid);
    return attentionBar(next?"还剩 "+attentionItems.length+" 项":"暂无需要处理的事项",next);
  }
  const review=f.kind==="review";
  const target=review?$("messages").querySelector(`[data-action="review"][data-id="${CSS.escape(f.id)}"]`):
    showRequest&&$("messages").querySelector(`article[data-record="msg:${CSS.escape(req.message_id)}"] .bubble`);
  if(!target){
    lockAttention(true);
    return attentionBar("未能定位原记录",null,true);
  }
  attentionBar(isSubmitting(f)?"正在核实…":f.feedback||(review?"待核对 · "+time(live.ts):"待审批 · "+approvalLabel(live.method)));
  target.closest("article").classList.add("located");
  if(f.locate){
    target.scrollIntoView({block:review?"center":"start"});
    if(review)target.focus({preventScroll:true});
    else $("approval").scrollTop=0;
    f.locate=false;
  }
}

async function resolveAttention(el){
  const {action,id}=el.dataset,review=action==="review",box=el.closest("#attentionList");
  const f=box?box.item:attentionFocus;
  const sid=box?f?.sid:$("scroll").dataset.current;
  const a=box?attentionItems?.find(i=>sameNeed(i,f))?.agent:current();
  const req=box?f?.detail?.approval:data.approval;
  if(!el.isConnected||el.disabled||!a||!$("connection").classList.contains("online"))return;
  if(box){
    if(!$("dialog").open||!f.detail||!el.closest("#attentionDetail"))return;
  }else if(inCLI||sid!==selected||data.selected!==undefined&&data.selected!==a.name||
           !el.closest(review?"#messages":"#approval"))return;
  if(review?el.closest("[data-record]")?.dataset.record!=="msg:"+id:a.closed_at||id!==req?.token)return;
  const item={sid,kind:review?"review":"approval",id:review?id:req.key||req.token};
  if(isSubmitting(item)||f&&!sameNeed(f,item))return;
  if(attentionSupported&&!attentionItems?.some(i=>sameNeed(i,item)))return refresh();
  if(review){
    const release=a.closed_at?"，会话保持关闭，重新打开后才会":"并";
    const source="「"+a.name+"」"+(box?" · "+stamp(f.detail.record.ts):"")+"\n";
    if(!confirm(source+"请先核对历史和实际工作结果。确认后保留这条未确认记录"+release+"放行队列，不会重发。"))return;
  }
  // A dialog, view or selection can disappear while the same operation is still in flight.
  pendingNeeds.set(needKey(item),item);
  lockAttention(false);
  if(box){
    for(const b of box.querySelectorAll("[data-action]"))b.disabled=true;
    el.textContent="正在核实…";
    box._html=null;
  }else if(f)attentionBar("正在核实…");
  let failure="";
  try{
    await api(review?{action:"review",sid,id,name:a.name,expected_closed_at:a.closed_at??null}:
      {action:"approval",sid,token:id,allow:action==="accept"});
  }catch(e){failure=e.message}
  item.done=true;
  // A stale review can return 200 {}. Advance only on a fresh snapshot without this item.
  const open=$("dialog").open&&$("attentionList")?.item;
  if(sameNeed(open,item)){
    open.checking=true;
    if(failure)delete open.detail;
    open.feedback=failure||"状态未变，请重新核实";
  }
  if(sameNeed(attentionFocus,item)||!box&&!inCLI&&selected===sid&&el.isConnected){
    error=failure;
    if(attentionFocus)attentionFocus.feedback=failure?"请重新核实":"状态未变，请重新核实";
  }
  refresh();
}

let expandedGoal="";
const goalMembers=root=>teamMembers(data.agents.filter(a=>!a.closed_at),root);
const goalIssue=a=>a.state==="unknown"||a.state==="waiting";
const missingGoalState=a=>!a||!Object.hasOwn(states,a.state)||a.state==="incomplete";
const goalBlockCount=(n,partial)=>partial?(n?n+"+":"未知"):n;
// A running message can be waiting for approval. Its target must confirm it.
function goalJobState(m,target){
  if(m.state!=="running")return m.state;
  if(missingGoalState(target))return "incomplete";
  return target.state==="waiting"&&target.active_id===m.id?"waiting":m.state;
}
const goalField=v=>typeof v==="string"&&v.trim()&&(v.length<=500||v.length<=1000&&Array.from(v).length<=500);
// The snapshot can be partial even when its aggregate looks plausible.
// Keep intact historical rows without requiring a recent team message.
function goalRows(g,summary){
  if(!Array.isArray(g?.accepted)||!Number.isInteger(g.count)||g.count<1||g.count>100||
      g.count!==summary?.count||g.accepted.length>g.count)return null;
  const complete=g.accepted.filter(i=>["id","title","evidence"].every(k=>goalField(i?.[k])));
  const rows=complete.filter(i=>!complete.some(j=>j!==i&&(i.id===j.id||i.title===j.title)));
  // Partial summaries count only complete rows. Reject conflicting snapshots.
  return (summary.incomplete?rows.length:g.accepted.length)===summary.done?rows:null;
}
function goalLabel(a,prefix){
  const {done,count,incomplete}=a.goal;
  if(incomplete||!Number.isInteger(done)||!Number.isInteger(count)||count<1||count>100||done<0||done>count)
    return "验收不完整";
  if(a.sid===selected&&!inCLI){
    if(goalRows(data.goal,a.goal)?.length!==done)return "验收不完整";
  }else if(done===count&&incomplete!==false)return "验收待核实"; // Older servers only reported a length.
  return prefix+done+"/"+count;
}
function resetGoal(){
  expandedGoal="";
  $("goalBar").hidden=true;
  replace("goalBar","");
}
function showGoal(sid){
  if(!data.agents.some(a=>a.sid===sid&&a.goal))return notice("此 Goal 已移除。");
  if(selected!==sid||inCLI){
    if(selected===sid)cli.close();
    selectAgent(sid);
    inCLI=false;
  }
  if(narrow.matches)document.body.classList.remove("collapsed");
  expandedGoal=sid;
  $("goalBar").scrollTop=0;
  return refresh();
}
function goalUnavailable(reason){
  $("goalBar").hidden=false;
  replace("goalBar",`<div role="alert">${reason}<button data-retry>重试</button></div>`);
  if($("dialog").open&&$("resultLinks")?.goal)$("resultFailure").textContent=reason+"，记录可能已过期。";
}
function renderGoal(g,closed){
  $("goalBar").hidden=false;
  const summary=current().goal,rows=goalRows(g,summary);
  if(!rows)return goalUnavailable("Goal 验收数据缺失或已变化");
  const n=rows.length,partial=summary.incomplete||n!==summary.done,done=!partial&&n===g.count;
  const control=partial||done||closed?"":g.paused?button("goal-resume","继续",""):button("goal-pause","暂停","");
  const label=partial?"验收不完整":(done?"已达成":g.paused?"已暂停":"已验收")+` ${n}/${g.count}`;
  const reason=g.accepted.some(i=>goalField(i?.title)&&!goalField(i.evidence))?"缺少验收依据":"验收数据缺失、无效或重复";
  const warning=partial?`<span role="alert">${reason}，仅列出完整记录。<button data-retry="state">重试</button></span>`:"";
  const items=rows.map(i=>`<li>
    <span class="goalLine"><strong>${esc(i.title)}</strong>
      <button data-result="${esc(i.id)}" aria-label="查看${esc(i.title)}的原委托">原委托${icon("chevron")}</button></span>
    <span class="goalEvidence">${esc(i.evidence)}</span></li>`).join("");
  // A missing row without an explicit partial summary can be a torn snapshot.
  const missing=!summary.incomplete&&g.accepted.some(i=>!i||typeof i!=="object"||Array.isArray(i));
  const list=items?`<ol>${items}</ol>`:partial?"":"暂无已验收成果";
  const evidence=missing&&n?`<details><summary>查看其余 ${n} 条完整记录</summary>${list}</details>`:list;
  const w=g.patrol&&data.agents.find(a=>a.sid===g.patrol.sid&&a.patrol_sid===selected);
  const busy=w&&(w.queued||w.active_id||["unknown","sending"].includes(w.state));
  const next=!w?"已移除":w.closed_at?"已关闭":!w.patrol_due?"已停止":busy?(w.state==="unknown"?"待核对":w.queued?"巡检排队中":"巡检中"):
    "下次 "+new Date(w.patrol_due*1000).toLocaleTimeString("zh-CN",{hour12:false,hour:"2-digit",minute:"2-digit"});
  const watch=g.patrol?`<div class="watch">
    ${w?`<button data-sid="${w.sid}" title="查看巡检记录">${icon("clock")}${esc(w.name)}</button>`:"目标巡检"}
    <span title="${stamp(w?.patrol_due)}">${next}</span>
    ${w?.patrol_due&&!busy&&!partial?button("goal-check","立即巡检",""):""}</div>`:"";
  replace("goalBar",`<div><b>${icon("decisionIcon")}Goal · ${label}</b>
    ${partial?"":`<progress value="${n}" max="${g.count}"></progress>`}
    <button id="goalCounts" hidden title="跳到分工和阻塞" aria-controls="goalJobs"></button>${control}</div>${watch}
    <details><summary>团队进展 · ${esc(g.objective)}</summary>
    ${g.focus?"<p>重点 · "+esc(g.focus)+"</p>":""}
    <section id="goalProgress">
      <section id="goalAccepted"><h3>验收依据 · ${partial?`完整 ${n} 条`:`${n}/${g.count}`}</h3>
        ${warning}${evidence}</section>
      <section id="goalJobs" aria-live="polite"></section>
    </section>
    ${w?`<small>每 ${g.patrol.minutes} 分钟巡检 · ${g.patrol.search?"按需联网调研":"不联网调研"} · 由 KoKoRo 决策</small>`:""}
    ${control?"<small>暂停后停止新派工，已派任务会继续。</small>":""}</details>`);
  const details=$("goalBar").querySelector("details");
  details.open=expandedGoal===selected;
  details.ontoggle=()=>{
    if(!details.isConnected)return;
    expandedGoal=details.open?selected:"";
    if(details.open)loadGoalTeam();
    else clearGoalTeam("");
  };
  if(details.open)loadGoalTeam();
}
function clearGoalTeam(message){
  $("goalJobs").request=null;
  $("goalCounts").hidden=true;
  replace("goalJobs",message);
}

// Reuse the team snapshot. Only changes to the open team's membership or work
// invalidate it; elapsed times and activity elsewhere do not issue requests.
async function loadGoalTeam(){
  const panel=$("goalJobs"),root=current();
  if(root.closed_at)return clearGoalTeam("Goal 已关闭，无法读取在途分工。已派任务可能仍在执行。");
  const members=goalMembers(root);
  const bySid=new Map(members.map(a=>[a.sid,a]));
  const key=JSON.stringify(members.map(a=>[a.sid,a.name,a.owner_sid,a.patrol_sid,a.state,a.active_id,a.queued,a.updated]));
  if(panel.request?.key===key)return;
  clearGoalTeam("正在读取团队分工…");
  const request=panel.request={key};
  const valid=()=>panel.isConnected&&panel.request===request&&expandedGoal===root.sid&&!inCLI;
  try{
    const team=await api({action:"team",sid:root.sid});
    if(!valid())return;
    if(!Array.isArray(team.messages)||!Array.isArray(team.members)||new Set(team.members.map(a=>a.sid)).size!==members.length||
        team.members.some(m=>!bySid.has(m.sid)||bySid.get(m.sid).owner_sid!==m.owner_sid||bySid.get(m.sid).patrol_sid!==m.patrol_sid))
      throw Error("团队数据缺失或关联已变化");
    const jobs=team.messages.filter(m=>["queued","sending","running","unknown"].includes(m.state));
    if(jobs.some(m=>!m.id||!bySid.has(m.sender_sid)||!bySid.has(m.target_sid)))
      throw Error("在途记录缺少有效的团队关联");
    panel.jobs=jobs;
    const missing=members.filter(missingGoalState);
    const blocked=[],active=[],uncertain=[];
    const log=(a,id)=>`<button data-member="${esc(a.sid)}" data-message="${esc(id)}" aria-label="查看${esc(a.name)}的会话记录">会话记录</button>`;
    for(const m of jobs){
      const a=bySid.get(m.target_sid),from=bySid.get(m.sender_sid);
      const state=goalJobState(m,a);
      const kind=m.reply_to?from.patrol_sid===a.sid&&data.goal.patrol?.sid===from.sid?"巡检报告":"回信":"";
      const issue=state==="waiting"||state==="unknown";
      const route=from.name+" → "+a.name;
      const who=from.sid===root.sid?a.name:a.sid===root.sid&&kind?from.name:route;
      const rows=issue?blocked:state==="incomplete"?uncertain:active;
      rows.push(`<li><button data-result="${esc(m.id)}" data-state="${state}" title="${esc(route+" · "+m.preview)}">
        <span>${esc(who)}</span><strong>${kind}${states[state]}</strong><span>${esc(m.preview||"查看记录")}</span>${icon("chevron")}
        </button>${issue?log(a,m.id):""}</li>`);
    }
    // A native or user turn can also hold up a member. Never attach that
    // session-level warning to an arbitrary queued assignment.
    for(const a of members){
      if(!goalIssue(a)||jobs.some(m=>m.target_sid===a.sid&&
          (a.state==="unknown"?m.state==="unknown":m.id===a.active_id)))continue;
      blocked.push(`<li>${esc(a.name)} · ${states[a.state]} · 未关联组内委托${log(a,a.active_id)}</li>`);
    }
    const count=goalBlockCount(blocked.length,missing.length);
    const list=(rows,empty)=>rows.length?"<ul>"+rows.join("")+"</ul>":missing.length?"":empty;
    const warning=missing.length?`<section><span role="alert">「${esc(missing.map(a=>a.name).join("」「"))}」状态缺失，部分分工与阻塞未知。
      <button data-retry="state">重试</button></span>${list(uncertain,"")}</section>`:"";
    replace("goalJobs",`<section class="goalBlocked"><h3>阻塞 · ${count}</h3>
      ${list(blocked,"未见待审批或待核对的记录")}</section>${warning}
      <h3>在途分工 · ${active.length}</h3>${list(active,"暂无组内在途委托或回信")}`);
    $("goalCounts").textContent=`${missing.length?"已知":""}在途 ${active.length} · 阻塞 ${count}`;
    $("goalCounts").hidden=false;
  }catch(e){
    if(valid())replace("goalJobs",`<span role="alert">团队分工加载失败 · ${esc(e.message)}</span><button data-retry>重试</button>`);
  }
}
// Acceptance stores the original task ID, even after it leaves the recent
// window. Check both ends again on every linked record and after refreshes.
function checkGoalRecord(m,goal,source){
  const {sid,item,job}=goal;
  const changed=()=>{throw Error("记录缺失或与本 Goal 的关联已变化")};
  if(selected!==sid||!Array.isArray(data.goal?.accepted)||!m.target_sid)return changed();
  if(item){
    if(!goalRows(data.goal,current()?.goal)?.some(i=>i.id===item.id&&i.title===item.title&&i.evidence===item.evidence))return changed();
    if(m.id===item.id){
      const worker=data.agents.find(a=>a.sid===m.target_sid);
      if(m.sender_sid!==sid||m.reply_to||m.state!=="completed"||!m.return_result||m.rework||
          !worker||worker.sid===sid||worker.patrol_sid||worker.owner_sid&&worker.owner_sid!==sid)return changed();
    }
  }else{
    const team=goalMembers(current());
    if(!job||current().closed_at||!team.some(a=>a.sid===job.sender_sid)||!team.some(a=>a.sid===job.target_sid))return changed();
  }
  const ref=source||job;
  if(!ref)return;
  if(m.id===ref.id){
    if(m.sender_sid!==ref.sender_sid||m.target_sid!==ref.target_sid||m.reply_to!==ref.reply_to)return changed();
  }else{
    const [task,reply]=m.reply_to===ref.id?[ref,m]:[m,ref];
    const patrol=task.timer_id==="patrol:"+reply.sender_sid&&data.goal.patrol?.sid===reply.sender_sid&&reply.target_sid===sid;
    if(reply.reply_to!==task.id||!task.replies?.includes(reply.id)||task.target_sid!==reply.sender_sid||
        (!patrol&&task.sender_sid!==reply.target_sid))return changed();
  }
}
$("goalBar").onclick=async e=>{
  const b=e.target.closest("button");
  if(!b||inCLI||!current()?.goal||narrow.matches&&document.body.classList.contains("collapsed"))return;
  if(b.id==="goalCounts")return $("goalJobs").scrollIntoView({block:"start"});
  if(b.hasAttribute("data-retry")){
    if(!$("goalJobs")||b.dataset.retry==="state")return refresh();
    $("goalJobs").request=null;
    return loadGoalTeam();
  }
  if(b.dataset.member){
    const {member,message}=b.dataset;
    selectAgent(member);
    inCLI=false;
    replyFocus=0;
    await refresh();
    if(selected!==member||inCLI||!message)return;
    const row=$("messages").querySelector(`[data-record="msg:${CSS.escape(message)}"]`);
    if(!row)return notice("这条消息已不在最近记录中，请从团队进展查看原委托。");
    row.scrollIntoView({block:"center"});
    row.classList.add("goalLocated");
  }
  if(b.dataset.result){
    const id=b.dataset.result;
    const item=b.closest("#goalAccepted")&&goalRows(data.goal,current().goal)?.find(i=>i.id===id);
    const job=$("goalJobs").jobs?.find(m=>m.id===id);
    const context={sid:selected,id,item,job};
    show("团队记录",'<span id="openingMessage">读取中…</span>',"");
    const source=$("openingMessage");
    source.dataset.result=id;
    openResult(source,"goal",context);
  }
};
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
