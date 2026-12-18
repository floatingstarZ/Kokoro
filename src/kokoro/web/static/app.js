"use strict";
const $ = id => document.getElementById(id);
const esc = x => String(x ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const time = ts => new Date(ts * 1000).toLocaleTimeString('zh-CN',{hour12:false});
const states = {closed:"已关闭",idle:"空闲",running:"运行中",waiting:"待审批",queued:"排队中",unknown:"待核对",completed:"已完成",cancelled:"已取消",failed:"失败",interrupted:"已中断",unconfirmed:"未确认",sending:"发送中"};
const drafts = new Map(), readings = new Map(), narrow = matchMedia("(max-width:740px)");
let data, selected="", seq=0, modalAction, error="", pending=new Map(), timer;
const cli = new NativeView(()=>view(false));
const current = () => data?.agents.find(a=>a.sid===selected);
let inCLI = true;
let replyFocus=0, replyScroll="", inbox;
function view(native) {
  rememberReading(native);
  if(native)resetGoal();
  replyFocus=0;
  replyScroll="";
  inCLI = native;
  $("toCLI").classList.toggle("chosen",native);
  $("toLog").classList.toggle("chosen",!native);
  if (!native) cli.close();
  refresh().then(()=>cli.focus());
}
$("toCLI").onclick=()=>view(true);
$("toLog").onclick=()=>view(false);
// Keep the Linux access key in tab storage, never in an HTTP request URL.
function acceptKey() {
  if (!location.hash.startsWith("#key=")) return false;
  sessionStorage.setItem("space-key", location.hash.slice(5));
  history.replaceState(null, "", location.pathname);
  return true;
}
acceptKey();
window.addEventListener("hashchange", () => { if (acceptKey()) location.reload(); });
function agentHash(sid,native,reply=0){
  return "#agent="+encodeURIComponent(sid)+(native?"":"&view=log")+(reply?"&reply="+reply:"");
}
function openTab(sid,reply=0){
  // A same-origin blank tab inherits a copy of sessionStorage, including
  // the Linux key. Sever the opener before loading any page scripts.
  const tab=window.open("about:blank","_blank");
  if(!tab){
    const msg="请允许此站点打开新标签页后重试。";
    if($("dialog").open)$("error").textContent=msg;
    else notice(msg);
    return;
  }
  tab.opener=null;
  tab.location.replace(location.origin+"/"+agentHash(sid,!reply&&inCLI,reply));
}
function replace(id,html){
  const el=$(id);
  if(el._html!==html){el.innerHTML=html;el._html=html}
}
const avatar = name => '<span class="avatar c'+(data.agents.findIndex(a=>a.name===name)%5)+'">'+esc(Array.from(name)[0].toUpperCase())+'</span>';
const icon = id => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const terminals={none:"未启动",attached:"已连接",background:"后台",exited:"已退出"};
const duration=seconds=>{
  const s=Math.max(0,Math.floor(seconds)), m=Math.floor(s/60),h=Math.floor(m/60);
  return h>=24?`${Math.floor(h/24)}天 ${h%24}小时`:h?`${h}h ${m%60}m`:m?`${m}m ${s%60}s`:s+"s";
};
const durationSince=t => duration(Date.now()/1000-t);
const stamp=t=>t?new Date(t*1000).toLocaleString("zh-CN",{hour12:false}):"—";
function stateText(a){
  if(a.state==="queued" && data.running_count>=data.agent_limit)return "等待运行名额";
  if(a.state==="idle" && !a.thread)return "未启动";
  if(a.state==="idle" && a.terminal==="exited")return "终端已退出";
  return states[a.state]||a.state;
}
function status(a,header=false){
  const extras=[];
  if(a.started)extras.push(durationSince(a.started));
  if(a.queued)extras.push(a.queued+" 条排队");
  if(header && !a.closed_at && a.terminal!=="exited")extras.push("终端"+terminals[a.terminal]);
  else if(!extras.length && a.state==="idle"){
    if(a.terminal==="background")extras.push("后台");
  }
  if(a.naming&&header)extras.push("主 Agent 取名中");
  const badge=a.decision_sid?`<span class="twinBadge">KoKoRo${header&&a.goal?" · "+a.goal.done+"/"+a.goal.count:""}</span>`:
    a.patrol_sid?'<span class="patrolBadge">'+icon("clock")+'巡检</span>':
    a.owner_sid&&!header?'<span class="workerBadge">Worker</span>':"";
  return `<small>${badge}<i class="dot ${esc(a.state)}"></i>${esc(stateText(a))}${extras.length?" · "+extras.join(" · "):""}</small>`;
}
const bytes=n=>n>=1e12?(n/1e12).toFixed(2)+" TB":n>=1e9?(n/1e9).toFixed(1)+" GB":Math.round(n/1e6)+" MB";
function sparkline(samples){
  if(samples.length<2)return "";
  const points=samples.map((value,i)=>`${(36-samples.length+i)*2},${(19-value*.18).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 70 20" class="spark"><polyline points="${points}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}
function meter(percent){
  return `<span class="meter"><i style="width:${percent}%"></i></span>`;
}
function renderStats(s){
  $("stats").hidden=!s;
  if(!s)return;
  const cpu=s.cpu.at(-1),mem=s.memory,disk=s.disk;
  replace("stats",`<span class="metric cpu">${icon("cpuIcon")}CPU <b>${cpu==null?"—":Math.round(cpu)+"%"}</b>${sparkline(s.cpu)}</span>
    <span class="metric ram">${icon("ramIcon")}RAM <b>${Math.round(mem.percent)}%</b>${meter(mem.percent)}</span>
    <span class="metric disk ${disk?.percent>90?"low":""}">${icon("diskIcon")}Disk <b>${disk?bytes(disk.free):"—"} <span class="free">可用</span></b>${disk?meter(disk.percent):""}</span>
    <span class="metric uptime">${icon("clock")}开机 <b>${duration(s.time-s.boot)}</b></span>`);
  if($("systemDetail"))replace("systemDetail",values({
    "系统":s.system,"逻辑核心":s.cores,"CPU 占用":cpu==null?"采样中":cpu+"%",
    "平均负载（1 / 5 / 15 分钟）":s.load.join(" / "),
    "内存（可用 / 总量）":bytes(mem.available)+" / "+bytes(mem.total),
    "工作目录":data.cwd,"磁盘（可用 / 总量）":disk?bytes(disk.free)+" / "+bytes(disk.total):"无法读取",
    "开机时间":stamp(s.boot),"采样时间":stamp(s.time)
  }));
}
$("stats").onclick=()=>{
  show("本机状态",'<div id="systemDetail"></div>',"");
  renderStats(data.system);
};

const button=(action,text,id)=>'<button type="button" data-action="'+action+'" data-id="'+esc(id)+'">'+text+'</button>';
function renderMessage(m,name) {
  const src=m.timer_id?.startsWith("patrol:")?"Goal 巡检":m.timer_id?"触发器"+(m.sender==="user"?"":" · "+m.sender):m.sender==="user"?"你":(m.reply_to?"回信 · ":"来自 ")+m.sender;
  const actions=m.inherited?"":m.state==="running"?button("interrupt","中断",m.id):m.state==="queued"?button("drop","撤回",m.id):m.state==="unknown"?button("review","核对并解除阻塞",m.id):"";
  const brief=m.depth===1&&m.sender==="user"&&m.body.startsWith("【KoKoRo · 首次对齐】");
  const body=brief?'<details><summary>首次对齐 · 查看带入的记录</summary>'+esc(m.body)+'</details>':esc(m.body);
  const key=m.inherited?`base:${m.source_thread}:${m.turn}:${m.ts}`:"msg:"+m.id;
  let html='<article data-record="'+esc(key)+'"'+(m.focus?' class="located"':'')+'><div class="question"><div class="bubble">'+body+'</div><div class="meta">'+(m.inherited?'继承 · ':'')+esc(src)+' · '+time(m.ts)+' · '+esc(states[m.state]||m.state)+actions+'</div></div>';
  if(m.output || m.state==="running" || m.state==="unknown"){
    const fallback=m.state==="unknown"?"连接中断，未确认结果，未自动重发。":"正在处理…";
    html+='<div class="response">'+avatar(name)+'<div><b>'+esc(name)+'</b>'+(m.focus?' <small>已定位 · 最终回复</small>':'')+'<p>'+esc(m.output||fallback)+'</p><small>'+esc(m.activity)+'</small></div></div>';
  }
  return html+"</article>"+(m.earlier?'<div class="hint">以上为早期回复 · 以下为最近 100 条记录</div>':"");
}
function atBottom(area){
  return area.scrollHeight-area.scrollTop-area.clientHeight<=1;
}
// Dropping a tall first turn can clamp scrollTop. Track what's in view even
// after the reader has scrolled away from the original reply.
function visibleRecords(area){
  const viewport=area.getBoundingClientRect(),offsets=new Map();
  for(const row of $("messages").querySelectorAll("article")){
    const rect=row.getBoundingClientRect();
    if(rect.top>=viewport.bottom)break;
    if(rect.bottom<=viewport.top)continue;
    const y=rect.top-viewport.top;
    // Avoid accumulating fractional-pixel rounding across successive updates.
    const offset=row._anchorY!==undefined&&Math.abs(row._anchorY-y)<1?row._anchorY:y;
    offsets.set(row.dataset.record,offset);
  }
  return offsets;
}
// Keep only record keys and viewport coordinates in this tab. A pending
// switch has no rendered rows yet and must not erase a previous bookmark.
function rememberReading(native=inCLI){
  const area=$("scroll");
  if(!selected)return;
  if(!inCLI&&area.dataset.current===selected&&area.clientHeight){
    const offsets=atBottom(area)?null:visibleRecords(area);
    readings.set(selected,{native,offsets,width:area.clientWidth,top:area.scrollTop,reply:replyFocus});
  }else if(readings.has(selected)){
    readings.get(selected).native=native;
  }else if(!native){
    readings.set(selected,{native});
  }
}
function restoreReading(area,offsets,reflow=false){
  // After wrapping changes, prefer a visible heading over the previous
  // turn's trailing lines. A tall turn may be the only visible record.
  const heading=reflow&&[...offsets].find(([,y])=>y>=0&&y<area.clientHeight/2);
  for(const row of $("messages").querySelectorAll("article")){
    if(heading&&row.dataset.record!==heading[0])continue;
    let offset=offsets.get(row.dataset.record);
    if(offset===undefined)continue;
    if(reflow)offset=Math.max(0,Math.min(offset,area.clientHeight/2));
    area.scrollTop+=row.getBoundingClientRect().top-area.getBoundingClientRect().top-offset;
    row._anchorY=offset;
    return;
  }
  // All visible turns expired. Show the oldest available record.
  area.scrollTop=0;
}
// Chromium can send a scroll event before the resize notification. In
// either order, use the last position measured at the old width first.
function trackReading(){
  const area=$("scroll");
  if(inCLI||area.dataset.current!==selected||!area.clientHeight||replyScroll==="locate")return;
  const saved=readings.get(selected);
  if(saved?.width&&saved.width!==area.clientWidth){
    // A manual jump to the end can land before ResizeObserver. Shrinking
    // the content can also clamp to the end, but never increases scrollTop.
    if(saved.offsets){
      if(!atBottom(area)||area.scrollTop<=saved.top)restoreReading(area,saved.offsets,true);
    }else if(area.scrollTop>=saved.top)area.scrollTop=area.scrollHeight;
  }
  rememberReading();
}
$("scroll").addEventListener("scroll",trackReading);
new ResizeObserver(trackReading).observe($("scroll"));
function render(){
  const a=current();
  $("align").hidden=!data.alignment;
  replace("version",data.web_version?"v"+data.web_version+" · Web":"Web");
  document.title=(a?a.name+" · ":"")+"KoKoRo";
  if(a&&sessionStorage.getItem("agent:"+data.cwd)!==a.sid)sessionStorage.setItem("agent:"+data.cwd,a.sid);
  if(a&&(!location.hash||location.hash.startsWith("#agent="))){
    const hash=agentHash(a.sid,inCLI,replyFocus);
    if(location.hash!==hash)history.replaceState(null,"",hash);
  }
  const board=data.board;
  $("projectLinks").hidden=!board;
  if(board){
    $("board").href=board;
    $("features").href=board+"#features";
  }
  renderTerminals();
  $("cwd").title=data.cwd;
  const shortPath=data.cwd.replace(/^\/(Users|home)\/[^/]+/,"~");
  $("cwd").textContent=shortPath.length>25?"…"+shortPath.slice(-24):shortPath;
  renderStats(data.system);
  if($("sharedPanel") && $("dialog").open)sharedView($("sharedPanel").dataset.tab||"events");
  $("count").textContent=data.agents.filter(x=>!x.closed_at).length;
  if($("runningCount"))$("runningCount").textContent=data.running_count==null?"":"运行中 "+data.running_count+"/"+data.agent_limit;
  const patrols=data.agents.filter(a=>a.patrol_due);
  $("timerCount").textContent=data.timers.length+patrols.length;
  $("rulesBtn").textContent="触发器"+(data.triggers?.rules.length?" · "+data.triggers.rules.length:"");
  $("welcome").hidden=!!a||!!data.agents.length;
  const closed=!!a?.closed_at;
  for(const el of document.querySelectorAll("[data-timer]")) el.disabled=!data.agents.some(x=>!x.closed_at);
  $("details").hidden=!a;
  $("views").hidden=$("closeSession").hidden=!a||closed;
  $("interrupt").hidden=!a?.active_id||closed;
  $("reopen").hidden=!closed;
  $("toCLI").classList.toggle("chosen",inCLI);
  $("toLog").classList.toggle("chosen",!inCLI);
  $("console").hidden=!a||!inCLI;
  $("scroll").hidden=!a||inCLI;
  $("bottom").hidden=!a||inCLI||closed;
  if(!inCLI&&a?.goal)renderGoal(data.goal,closed);
  else resetGoal();
  const parent=a?.decision_name||a?.patrol_name||a?.owner_name||a?.parent_name;
  const source=parent
    ? `<button class="parentLink${a.decision_sid?" twinLink":a.patrol_sid?" patrolLink":a.owner_sid?" owner":""}" data-sid="${sourceSid(a)}" title="${a.decision_sid?"主 Agent":a.patrol_sid?"巡检对象":a.owner_sid?"负责人":"回到来源"} · ${esc(parent)}">${icon(sourceIcon(a))}<span>${esc(parent)}</span>${icon("chevron")}</button>`:"";
  replace("current",a?source+avatar(a.name)+"<b>"+esc(a.name)+"</b>"+status(a,true):"工作空间");
  agentList();
  syncInbox();
  const checks=patrols.map(w=>`<button class="watchTimer" data-sid="${w.patrol_sid}" title="查看 Goal · ${esc(w.patrol_name)}">
    ${icon("clock")}<b>${esc(w.patrol_name)}</b>巡检 · ${time(w.patrol_due)}</button>`).join("");
  replace("timers",checks+data.timers.map(t=>'<div class="timer">'+button("cancel","取消",t.id)+"<b>"+esc(t.name)+"</b><p title=\""+esc(t.body)+"\">"+esc(t.body)+"</p><small>每 "+t.seconds+" 秒 · 剩 "+t.remaining+" 次 · "+(t.paused?"已暂停":time(t.due))+"</small></div>").join("")||'<div class="hint">暂无定时消息</div>');
  if(!a) return;
  $("logLabel").textContent=a.state==="unknown"?"核对记录":a.queued?"记录 · "+a.queued:"记录";
  if(inCLI){cli.open(a,data.terminal);return;}
  if(cli.term)cli.close();
  if(data.messages){
    const area=$("scroll"), same=area.dataset.current===selected;
    const saved=same||replyScroll==="locate"?null:readings.get(selected);
    const follow=!replyScroll&&(same?atBottom(area):!saved?.offsets);
    area.dataset.current=selected;
    const archived=closed?'<div class="archived">会话已关闭 · '+stamp(a.closed_at)+'<br>重新打开后继续排队消息和定时器。</div>':"";
    const html=archived+data.messages.map(m=>renderMessage(m,a.name)).join("")||'<div class="intro">'+avatar(a.name)+'<h1>'+esc(a.name)+'</h1><p>可以直接发任务，或让它联系同一目录的其他 Agent。</p></div>';
    const offsets=same&&!follow&&replyScroll!=="locate"&&$("messages")._html!==html&&visibleRecords(area);
    replace("messages",html);
    $("messages")._version=data.history_version;
    updateComposer();
    if(follow)area.scrollTop=area.scrollHeight;
    else if(saved?.offsets)restoreReading(area,saved.offsets,saved.width!==area.clientWidth);
    else if(offsets)restoreReading(area,offsets);
    if(!same)rememberReading();
  }
  const req=data.approval;
  replace("approval",req?"<b>需要你审批 · "+esc(req.kind)+"</b><pre>"+esc(JSON.stringify(req.details,null,2))+"</pre>"+button("decline","拒绝",req.token)+button("accept","允许这一次",req.token):"");
  $("prompt").placeholder="给 "+a.name+" 发消息"+(a.state==="running"?"，将在本轮结束后投递":"");
  if(replyScroll==="locate"&&!document.hidden&&!$("dialog").open&&!(narrow.matches&&document.body.classList.contains("collapsed"))){
    const target=$("messages").querySelector(".located .response");
    if(!target)return notice("找不到这条回复，请重新打开最新回复列表。");
    target.scrollIntoView({block:"start"});
    const bounds=$("scroll").getBoundingClientRect(),position=target.getBoundingClientRect();
    if(!bounds.height||position.top>=bounds.bottom||position.bottom<=bounds.top)return;
    replyScroll="reading";
    readReply();
  }
}
function selectAgent(sid,forceOpen=false){
  rememberReading();
  resetGoal();
  const saved=readings.get(sid);
  if(selected!==sid)cli.close();
  selected=sid;
  inCLI=forceOpen||(!current()?.closed_at&&(saved?.native??true));
  replyFocus=inCLI?0:saved?.reply||0;
  replyScroll="";
  reveal=true;
  $("console").hidden=true;
  $("views").hidden=true;
  delete $("scroll").dataset.current;
  $("prompt").value=drafts.get(sid)||"";
  $("messages")._html=$("messages")._version=null;
  $("messages").replaceChildren();
  $("bottom").hidden=true;
  $("details").hidden=true;
  $("welcome").hidden=true;
  if(narrow.matches)document.body.classList.remove("collapsed");
  error="";
}
function choose(sid,forceOpen=false){
  selectAgent(sid,forceOpen);
  return refresh().then(()=>cli.focus());
}
async function refresh(){
  clearTimeout(timer);
  const n=++seq;
  let retry=true;
  try{
    const network=!$("network").hidden;
    const panel=network?"network":!$("dialog").open?"":
      $("terminalPanel")?"terminals":$("sharedPanel")?.dataset.tab||"";
    const next=await api({action:"state",panel,flow:network||panel==="flow",sid:network||inCLI?null:selected,
      reply_version:network?undefined:inbox?.version||null,reply:!network&&!inCLI&&replyFocus||undefined,
      subagents:network&&expandedSid||undefined,history_version:inCLI?null:$("messages")._version});
    if(n!==seq)return;
    data=next;
    if(readings.size){
      const live=new Set(data.agents.map(a=>a.sid));
      for(const sid of readings.keys())if(!live.has(sid))readings.delete(sid);
    }
    const links=$("resultLinks");
    if(links?.dataset.message)refreshResult(links);
    if(network)return drawNetwork();
    if(selected&&!current()){cli.close();inCLI=true}
    if(!selected && data.agents.length){
      const old=sessionStorage.getItem("agent:"+data.cwd);
      selectAgent((data.agents.find(a=>a.sid===old)||data.agents.find(a=>!a.closed_at)||data.agents[0]).sid);
      if(!inCLI)return refresh();
    }
    // Skip xterm entirely for occupied sessions, including on older runners.
    if(current()?.closed_at||(!cli.socket&&current()?.terminal==="attached")){
      if(cli.term)cli.close();
      if(inCLI){inCLI=false;return refresh();}
    }
    $("connection").className="dot online";
    $("connectionText").textContent="本地服务已连接";
    const full=inCLI&&!current()?.active_id&&data.running_count>=data.agent_limit;
    const hint=selected&&!current()?"此会话不存在或已移除，请选择其他 Agent。":
      !inCLI&&current()?.terminal==="attached"?"其他窗口正在使用此终端。本页可收发消息。原窗口切到「记录」或断开后，可点「终端」接入。":"";
    notice(error||data.warning||hint||(full?"运行名额已满。请等名额空出后再从终端提交，或切到「记录」排队。":""));
    render();
    if(["#triggers","#flow"].includes(location.hash)&&!$("dialog").open){
      const tab=location.hash==="#flow"?"flow":"rules";
      history.replaceState(null,"",location.pathname+location.search);
      openShared(tab);
    }
  }catch(e){
    if(n!==seq)return;
    if(selected && !inCLI && e.code==="session_missing"){inCLI=true;return refresh()}
    // Polling reads state only. Never replay a submitted action after a disconnect.
    retry=e.name==="NetworkError"||e.status>=500;
    if(!$("network").hidden){
      $("netLive").textContent=retry?"离线 · 正在重连":e.message;
      $("netLive").className="lost";
      return;
    }
    $("stats").hidden=true;
    if($("terminalPanel"))replace("terminalPanel",esc(e.message));
    $("connection").className="dot offline";
    $("connectionText").textContent=retry?"重新连接中":"刷新失败";
    if(!inCLI&&current()?.goal)goalUnavailable("Goal 加载失败");
    notice(e.message+(retry?"，正在重试。":""));
  } finally {
    if(n===seq && retry && !document.hidden){
      const busy=data?.agents.some(a=>!a.closed_at && (a.active_id || a.queued));
      timer=setTimeout(refresh,busy || $("dialog").open ? 800 : 2000);
    }
  }
}
function show(title,html,submit,fn){
  $("confirm").classList.remove("destructive");
  $("title").textContent=title;
  $("fields").innerHTML=html;
  $("confirm").textContent=submit;
  $("confirm").hidden=!submit;
  $("cancel").textContent=submit?"取消":"关闭";
  $("error").textContent="";
  modalAction=fn;
  $("dialog").showModal();
}
$("modal").onsubmit=async e=>{
  e.preventDefault();
  $("confirm").disabled=true;
  try{
    if(!modalAction)return;
    const rules=await modalAction(Object.fromEntries(new FormData(e.target)));
    $("dialog").close();
    error="";
    await refresh();
    if(rules===true)openShared("rules");
  }catch(e){$("error").textContent=e.message}
  finally{$("confirm").disabled=false}
};
$("cancel").onclick=()=>$("dialog").close();
$("toggle").onclick=()=>document.body.classList.toggle("collapsed");
document.addEventListener("click",async e=>{
  if(narrow.matches && e.target.closest("main") && !e.target.closest("#toggle") && document.body.classList.contains("collapsed")){
    document.body.classList.remove("collapsed");return;
  }
  const el=e.target.closest("button");
  if(!el||!data)return;
  const {sid,action,id}=el.dataset;
  const fold=el.dataset.fold;
  if(fold){
    const hidden=$("search").value.trim()?searchFolded:folded;
    if(hidden.has(fold))hidden.delete(fold);else hidden.add(fold);
    agentList();
    document.querySelector(`[data-fold="${fold}"]`)?.focus({preventScroll:true});
    return;
  }
  if(el.dataset.menu)return openMenu(el);
  if(el.dataset.goal)return showGoal(el.dataset.goal);
  if(sid){
    if(e.ctrlKey||e.metaKey)return openTab(sid);
    if(el.classList.contains("parentLink"))$("search").value="";
    if(el.closest(".watch,.watchTimer,.node.patrol>.agent-row")||el.classList.contains("patrolLink")){
      selectAgent(sid);
      inCLI=false;
      return refresh();
    }
    return choose(sid);
  }
  if(el.hasAttribute("data-new"))return create();
  if(el.hasAttribute("data-timer"))return schedule();
  if(!action)return;
  if(action==="interrupt")return manage({...current(),active_id:id},action);
  if(action==="review" && !confirm("请先核对历史和实际工作结果。确认后保留这条未确认记录并放行队列，不会重发。"))return;
  const request={action,sid:selected,name:current()?.name,id};
  if(action==="cancel")request.timer_id=id;
  if(action==="accept"||action==="decline")Object.assign(request,{action:"approval",token:id,allow:action==="accept"});
  try{await api(request);error=""}catch(e){error=e.message}
  refresh();
});
function updateComposer(){
  const input=$("prompt");
  $("send").disabled=!input.value.trim()||!!pending.get(selected)?.busy;
  input.style.height="auto";
  input.style.height=input.scrollHeight+"px";
}
$("prompt").oninput=e=>{
  const area=$("scroll"),end=replyFocus&&atBottom(area);
  drafts.set(selected,e.target.value);
  updateComposer();
  if(end)area.scrollTop=area.scrollHeight;
};
$("prompt").onkeydown=e=>{
  if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
    e.preventDefault();
    if(!$("send").disabled)$("composer").requestSubmit();
  }
};
$("composer").onsubmit=async e=>{
  e.preventDefault();
  const sid=selected,text=$("prompt").value;
  if(!text.trim()||pending.get(sid)?.busy)return;
  // Resume ordinary bottom following, but keep the link and highlight for reload.
  if(replyScroll==="reading"&&atBottom($("scroll")))replyScroll="";
  const request_id=pending.get(sid)?.text===text?pending.get(sid).request_id:crypto.randomUUID();
  pending.set(sid,{text,request_id,busy:true});
  updateComposer();
  try{
    await api({action:"send",sid,name:current()?.name,text,request_id});
    error="";
    pending.delete(sid);
    if(drafts.get(sid)===text){
      drafts.delete(sid);
      if(selected===sid)$("prompt").value="";
    }
  }catch(e){pending.get(sid).busy=false;error=e.message}
  updateComposer();
  refresh();
};
function routeView(){
  const network=location.hash==="#network";
  if(location.hash.startsWith("#agent=")){
    const params=new URLSearchParams(location.hash.slice(1));
    const sid=params.get("agent");
    if(sid&&sid!==selected)selectAgent(sid);
    inCLI=params.get("view")!=="log";
    replyFocus=!inCLI&&/^[1-9]\d{0,14}$/.test(params.get("reply"))?Number(params.get("reply")):0;
    replyScroll=replyFocus?"locate":"";
    if(!inCLI)cli.close();
  }
  if($("dialog").open)$("dialog").close();
  document.body.classList.toggle("networkMode",network);
  $("network").hidden=!network;
  if(!network)expandedSid="";
  refresh();
}
window.addEventListener("hashchange",routeView);
document.addEventListener("visibilitychange",()=>{
  if(document.hidden)clearTimeout(timer);
  else {renderInbox();refresh()}
});
document.addEventListener("DOMContentLoaded",routeView);
