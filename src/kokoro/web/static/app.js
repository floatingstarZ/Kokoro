"use strict";
const $ = id => document.getElementById(id);
const esc = x => String(x ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const time = ts => new Date(ts * 1000).toLocaleTimeString('zh-CN',{hour12:false});
const states = {closed:"已关闭",idle:"空闲",running:"运行中",waiting:"待审批",queued:"排队中",unknown:"待核对",incomplete:"状态未知",completed:"已完成",cancelled:"已取消",failed:"失败",interrupted:"已中断",unconfirmed:"未确认",sending:"发送中"};
const drafts = new Map(), readings = new Map(), narrow = matchMedia("(max-width:740px)");
let data, selected="", seq=0, modalAction, error="", pending=new Map(), timer;
const cli = new NativeView(()=>view(false));
const current = () => data?.bySid.get(selected);
// A fresh #chat needs the roster, but must not select or attach a workbench session.
const inChat = () => location.hash==="#chat" || $("chat").open;
function snapshot(next){
  if(!Array.isArray(next?.agents))throw new Error("未能读取会话状态");
  const bySid=new Map(),colors=new Map(),open=[];
  for(const [i,a] of next.agents.entries()){
    bySid.set(a.sid,a);
    if(!colors.has(a.name))colors.set(a.name,i%5);
    if(!a.closed_at)open.push(a);
  }
  for(const sid of readings.keys())if(!bySid.has(sid))readings.delete(sid);
  return {...next,bySid,colors,open};
}
let inCLI = true;
let replyFocus=0, replyScroll="", inbox, transcript;
function view(native) {
  rememberReading(native);
  resetAttention();
  if(native)resetGoal();
  leaveLog();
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
function openTab(sid,reply=0,native=!reply&&inCLI){
  // A same-origin blank tab inherits a copy of sessionStorage, including
  // the Linux key. Sever the opener before loading any page scripts.
  const tab=window.open("about:blank","_blank");
  if(!tab){
    const msg="请允许此站点打开新标签页后重试。";
    if($("dialog").open)$("error").textContent=msg;
    else {notice(msg);data.state_version=null}
    return;
  }
  tab.opener=null;
  tab.location.replace(location.origin+"/"+agentHash(sid,native,reply));
}
function replace(id,html){
  const el=$(id);
  if(el._html!==html){el.innerHTML=html;el._html=html}
}
const avatar = name => '<span class="avatar c'+(data.colors.get(name)??-1)+'">'+esc(Array.from(name)[0].toUpperCase())+'</span>';
const icon = id => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const terminals={none:"未启动",attached:"已连接",background:"后台",exited:"已退出"};
const duration=seconds=>{
  const s=Math.max(0,Math.floor(seconds)), m=Math.floor(s/60),h=Math.floor(m/60);
  return h>=24?`${Math.floor(h/24)}天 ${h%24}小时`:h?`${h}h ${m%60}m`:m?`${m}m ${s%60}s`:s+"s";
};
const durationSince=t => duration(Date.now()/1000-t);
const stamp=t=>t?new Date(t*1000).toLocaleString("zh-CN",{hour12:false}):"—";
function stateText(a){
  if(a.worker_paused && ["queued","idle"].includes(a.state))return "派工已暂停";
  if(a.state==="queued" && data.running_count>=data.agent_limit)return "等待运行名额";
  if(a.state==="idle" && !a.thread)return "未启动";
  if(a.state==="idle" && a.terminal==="exited")return "终端已退出";
  return states[a.state]||a.state;
}
function statusLabel(a,header){
  const extras=[];
  if(a.worker_paused && a.active_id)extras.push("后续派工已暂停");
  if(a.started)extras.push(durationSince(a.started));
  if(a.queued)extras.push(a.queued+" 条排队");
  if(header && !a.profile && !a.closed_at && a.terminal!=="exited")extras.push("终端"+terminals[a.terminal]);
  else if(!extras.length && a.state==="idle"){
    if(a.terminal==="background")extras.push("后台");
  }
  if(a.naming&&header)extras.push("主 Agent 取名中");
  return stateText(a)+(extras.length?" · "+extras.join(" · "):"");
}
function status(a,header=false){
  const badge=a.decision_sid?`<span class="twinBadge">${header&&a.goal?goalLabel(a,"Goal · "):"Goal 代理"}</span>`:
    a.memory?'<span class="workerBadge">♡ KoKoRo</span>':
    a.patrol_sid?'<span class="patrolBadge">'+icon("clock")+'巡检</span>':
    a.owner_sid&&!header?'<span class="workerBadge">Worker</span>':"";
  const profile=a.profile?`<span class="profileBadge" title="Experiment Profile · ${esc(a.profile.name||"Custom")}">Profile · ${esc(a.profile.name||"Custom")}</span>`:"";
  // Ticks edit text in place. A new start must invalidate replace() even at the same displayed age.
  const clock=a.started?` data-running="${esc(a.sid)}" data-started="${esc(a.started)}"`:"";
  return `<small${clock}>${profile}${badge}<i class="dot ${esc(a.state)}"></i>${esc(statusLabel(a,header))}</small>`;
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
function render(){
  const a=current();
  syncMarks();
  renderWatch();
  $("align").hidden=!data.alignment;
  replace("version",data.web_version?"v"+data.web_version+" · Web":"Web");
  document.title=(a?a.name+" · ":"")+"KoKoRo";
  if(a&&sessionStorage.getItem("agent:"+data.cwd)!==a.sid)sessionStorage.setItem("agent:"+data.cwd,a.sid);
  if(a&&location.hash.startsWith("#agent=")&&new URLSearchParams(location.hash.slice(1)).has("memory")&&!$("dialog").open)openMemory(a);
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
  $("count").textContent=data.open.length;
  if($("runningCount"))$("runningCount").textContent=data.running_count==null?"":"运行中 "+data.running_count+"/"+data.agent_limit;
  const patrols=data.agents.filter(a=>a.patrol_due);
  $("timerCount").textContent=data.timers.length+patrols.length;
  $("rulesBtn").textContent="触发器"+(data.triggers?.rules.length?" · "+data.triggers.rules.length:"");
  $("welcome").hidden=!!a||!!data.agents.length;
  const closed=!!a?.closed_at;
  for(const el of document.querySelectorAll("[data-timer]")) el.disabled=!data.open.length;
  $("details").hidden=!a;
  $("views").hidden=$("closeSession").hidden=!a||closed;
  $("interrupt").hidden=!a?.active_id||closed;
  $("reopen").hidden=!closed;
  $("toCLI").disabled=!!a?.profile;
  $("toCLI").classList.toggle("chosen",inCLI);
  $("toLog").classList.toggle("chosen",!inCLI);
  $("console").hidden=!a||!inCLI;
  $("scroll").hidden=!a||inCLI;
  $("bottom").hidden=!a||inCLI||closed;
  if(!inCLI&&a?.goal)renderGoal(data.goal,closed);
  else resetGoal();
  replace("current",a?parentLink(a)+avatar(a.name)+"<b>"+esc(a.name)+"</b>"+status(a,true):"工作空间");
  agentList();
  syncInbox();
  syncAttention(data.attention);
  const checks=patrols.map(w=>`<button class="watchTimer" data-sid="${w.patrol_sid}" title="查看 Goal · ${esc(w.patrol_name)}">
    ${icon("clock")}<b>${esc(w.patrol_name)}</b>巡检 · ${time(w.patrol_due)}</button>`).join("");
  replace("timers",checks+data.timers.map(t=>'<div class="timer">'+button("cancel","取消",t.id)+"<b>"+esc(t.name)+"</b><p title=\""+esc(t.body)+"\">"+esc(t.body)+"</p><small>每 "+t.seconds+" 秒 · "+(t.remaining==null?"心跳":"剩 "+t.remaining+" 次")+" · "+(t.paused?"已暂停":time(t.due))+"</small></div>").join("")||'<div class="hint">暂无定时消息</div>');
  if((!a||inCLI)&&transcript)leaveLog();
  if(!a) return;
  $("logLabel").textContent=a.state==="unknown"?"核对记录":a.queued?"记录 · "+a.queued:"记录";
  if(inCLI){
    if(!inChat())cli.open(a,data.terminal);
    return;
  }
  if(cli.term)cli.close();
  if(data.messages)renderLog(a);
  renderAttention(a);
  $("prompt").placeholder="给 "+a.name+" 发消息"+(a.state==="running"?"，将在本轮结束后投递":"");
  if(replyScroll==="locate"&&!document.hidden&&!$("dialog").open&&!(narrow.matches&&document.body.classList.contains("collapsed"))){
    const target=$("messages").querySelector(".located .response");
    if(!target)return notice("找不到这条回复，请重新打开最新回复列表。");
    target.scrollIntoView({block:"start"});
    const bounds=$("scroll").getBoundingClientRect(),position=target.getBoundingClientRect();
    if(!bounds.height||position.top>=bounds.bottom||position.bottom<=bounds.top)return;
    replyScroll="reading";
    rememberReading();
    readReply();
  }
}
function selectAgent(sid,forceOpen=false){
  rememberReading();
  resetAttention();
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
  leaveLog();
  $("prompt").value=drafts.get(sid)||"";
  replace("approval","");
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
// Only scheduled reads can reuse the visible snapshot. Navigation, recovery,
// and returning to the foreground must paint a fresh view.
let networkWidth;
function stateRequest(poll){
  const network=!$("network").hidden,reading=!network&&!inCLI;
  const dialog=$("dialog").open,list=dialog&&$("attentionList"),item=list?.item;
  const panel=network?"network":!dialog?(inChat()?"members":""):$("terminalPanel")?"terminals":
    list&&(!item||item.checking)?"attention":$("sharedPanel")?.dataset.tab||"";
  const reuse=poll&&replyScroll!=="locate"&&(!network||networkWidth===innerWidth);
  const focus=reading&&attentionFocus;
  return {
    action:"state",panel,flow:network||panel==="flow",sid:reading?selected:null,
    state_version:reuse&&data?.state_version||null,history_version:inCLI?null:$("messages")._version,
    attention:!network,attention_item:item&&item.detail===undefined?needIdentity(item):undefined,
    review_id:focus?.kind==="review"?focus.id:undefined,
    approval_key:focus?.kind==="approval"?focus.id:undefined,
    reply_version:network?undefined:inbox?.version||null,reply:reading&&replyFocus||undefined,
    subagents:network&&expandedSid||undefined,
    ...watchRequest()
  };
}
// Samples, elapsed times and local PTY readiness change independently of the snapshot.
function renderLive(panel,system){
  data.system=system;
  if(panel==="network")return;
  renderStats(system);
  if(panel==="terminals")renderTerminals();
  for(const el of document.querySelectorAll("small[data-running]")){
    const value=statusLabel(data.bySid.get(el.dataset.running),el.parentElement===$("current"));
    if(el.lastChild.nodeValue!==value)el.lastChild.nodeValue=value;
  }
}
async function refresh(poll=false){
  clearTimeout(timer);
  const n=++seq;
  let retry=true;
  try{
    const request=stateRequest(poll);
    const next=await api(request);
    if(n!==seq)return;
    const links=$("resultLinks");
    if(links?.dataset.message)refreshResult(links);
    if(next.unchanged){
      data.checkedAt=Date.now();
      renderRestartCheck(data);
      return renderLive(request.panel,next.system);
    }
    const initial=!data;
    data=snapshot(next);
    data.checkedAt=Date.now();
    renderRestartCheck(data);
    if(initial){
      restoreDrafts();
      // Honor the latest hash before a busy or closed agent triggers another refresh.
      if(location.hash==="#chat")$("chatBtn").click();
    }
    if(request.panel==="network"){networkWidth=innerWidth;return drawNetwork()}
    if(selected&&!current()){resetAttention();cli.close();inCLI=true}
    if(!selected && data.agents.length && !inChat()){
      const old=sessionStorage.getItem("agent:"+data.cwd);
      selectAgent((data.bySid.get(old)||data.open[0]||data.agents[0]).sid);
      if($("dialog").open&&$("guide"))inCLI=false;
      if(!inCLI)return refresh();
    }
    const a=current();
    // Skip xterm entirely for occupied sessions, including on older runners.
    if(a?.profile||a?.closed_at||(!cli.socket&&a?.terminal==="attached")){
      if(cli.term)cli.close();
      if(inCLI){inCLI=false;return refresh();}
    }
    $("connection").className="dot online";
    $("connectionText").textContent="本地服务已连接";
    const full=inCLI&&!a?.active_id&&data.running_count>=data.agent_limit;
    const hint=selected&&!a?"此会话不存在或已移除，请选择其他 Agent。":
      !inCLI&&a?.terminal==="attached"?"其他窗口正在使用此终端。本页可收发消息。原窗口切到「记录」或断开后，可点「终端」接入。":"";
    notice(error||data.warning||hint||(full?"运行名额已满。请等名额空出后再从终端提交，或切到「记录」排队。":""));
    render();
    if(["#triggers","#flow"].includes(location.hash)&&!$("dialog").open){
      const tab=location.hash==="#flow"?"flow":"rules";
      history.replaceState(null,"",location.pathname+location.search);
      openShared(tab);
    }
  }catch(e){
    if(n!==seq)return;
    if(data)data.state_version=null;
    renderRestartCheck(null);
    if(selected && !inCLI && e.code==="session_missing"){resetAttention();inCLI=true;return refresh()}
    // Polling reads state only. Never replay a submitted action after a disconnect.
    // A truncated JSON body can fail after the 200 headers have arrived.
    retry=e.name==="NetworkError"||e.status===200||e.status>=500;
    if(!$("network").hidden){
      $("netLive").textContent=retry?"离线 · 正在重连":e.message;
      $("netLive").className="lost";
      return;
    }
    $("stats").hidden=true;
    if($("terminalPanel"))replace("terminalPanel",esc(e.message));
    $("connection").className="dot offline";
    $("connectionText").textContent=retry?"重新连接中":"刷新失败";
    watchOffline();
    syncAttention(null);
    if(!inCLI&&current()?.goal)goalUnavailable("Goal 加载失败");
    notice(e.message+(retry?"，正在重试。":""));
  } finally {
    if(n===seq && retry && !document.hidden){
      const busy=data?.agents.some(a=>!a.closed_at && (a.active_id || a.queued));
      timer=setTimeout(refresh,busy || $("dialog").open ? 800 : 2000,true);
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
  if(el.dataset.memory)return openMemory(data.bySid.get(el.dataset.memory));
  if(el.dataset.logTab)return openTab(el.dataset.logTab,0,false);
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
  if(["review","accept","decline"].includes(action))return resolveAttention(el);
  const request={action,sid:selected,name:current()?.name,id};
  if(action==="cancel")request.timer_id=id;
  try{await api(request);error=""}catch(e){error=e.message}
  refresh();
});
// Snapshot at navigation only. A record tab opened from here inherits sessionStorage.
const draftKey="kokoro:drafts";
window.addEventListener("pagehide",()=>{
  if(!data)return;
  const entries=[...drafts].filter(([sid,text])=>
    text&&data.bySid.has(sid)&&pending.get(sid)?.text!==text);
  try{
    if(entries.length)sessionStorage.setItem(draftKey,JSON.stringify({cwd:data.cwd,entries}));
    else sessionStorage.removeItem(draftKey);
  }catch{} // Storage can be disabled or full.
});
function restoreDrafts(){
  try{
    const saved=JSON.parse(sessionStorage.getItem(draftKey));
    sessionStorage.removeItem(draftKey);
    if(saved?.cwd!==data.cwd||!Array.isArray(saved?.entries))return;
    for(const [sid,text] of saved.entries){
      if(data.bySid.has(sid)&&typeof text==="string")drafts.set(sid,text);
    }
    if(drafts.has(selected))$("prompt").value=drafts.get(selected);
  }catch{} // Ignore invalid browser state.
}
window.addEventListener("pageshow",e=>{
  if(e.persisted)try{sessionStorage.removeItem(draftKey)}catch{}
});
function updateComposer(){
  const input=$("prompt");
  if($("tutorialQuestions"))$("tutorialQuestions").disabled=!!input.value;
  $("send").disabled=!input.value.trim()||!!pending.get(selected)?.busy;
  input.style.height="auto";
  input.style.height=input.scrollHeight+"px";
}
// Font sizes belong to this browser. Changing the terminal must not reconnect it.
function fontControl(id,min,defaultSize,apply){
  const panel=$(id),key="kokoro."+id;
  const [less,more]=panel.querySelectorAll("button");
  function set(value,save){
    const size=Number.isInteger(value)&&value>=min&&value<=24?value:defaultSize();
    panel.querySelector("output").textContent=size+" px";
    less.disabled=size===min;
    more.disabled=size===24;
    less.onclick=()=>set(size-1,true);
    more.onclick=()=>set(size+1,true);
    if(save){
      try{
        if(value==null)localStorage.removeItem(key);
        else localStorage.setItem(key,size);
      }catch{} // Private windows may allow only in-memory preferences.
    }
    apply(size);
  }
  let stored;
  try{stored=localStorage.getItem(key)}catch{}
  set(Number(stored));
  window.addEventListener("storage",e=>{
    if(e.key===key||e.key===null)set(Number(e.newValue));
  });
  $("fontReset").addEventListener("click",()=>set(null,true));
}
fontControl("cliFont",10,()=>cli.defaultSize(),size=>cli.setFontSize(size));
fontControl("logFont",12,()=>14,size=>{
  const area=$("scroll"),reading=!inCLI&&area.dataset.current===selected&&area.clientHeight;
  const offsets=reading&&!atBottom(area)?visibleRecords(area):null;
  document.documentElement.style.setProperty("--log-size",size+"px");
  if(!reading)return;
  updateComposer();
  if(offsets)restoreReading(area,offsets,true);
  else area.scrollTop=area.scrollHeight;
  rememberReading();
});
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
  const chat=location.hash==="#chat";
  if(chat&&data&&$("network").hidden&&!$("dialog").open)return $("chatBtn").click();
  if(!chat&&$("chat").open)$("chat").close();
  if(transcript){rememberReading();leaveLog()}
  resetAttention();
  const network=location.hash==="#network";
  if(location.hash.startsWith("#agent=")){
    const params=new URLSearchParams(location.hash.slice(1));
    const sid=params.get("agent");
    if(sid&&sid!==selected)selectAgent(sid);
    inCLI=params.get("view")!=="log"&&!params.has("memory");
    replyFocus=!inCLI&&/^[1-9]\d{0,14}$/.test(params.get("reply"))?Number(params.get("reply")):0;
    replyScroll=replyFocus?"locate":"";
    if(!inCLI)cli.close();
  }
  if($("dialog").open)$("dialog").close();
  document.body.classList.toggle("networkMode",network);
  $("network").hidden=!network;
  if(!network)expandedSid="";
  if(chat&&data)$("chatBtn").click();
  refresh();
}
$("chat").addEventListener("close",()=>{
  if($("chat").open)return;
  if(location.hash==="#chat"){
    const url=current()?agentHash(selected,inCLI,replyFocus):location.pathname+location.search;
    history.replaceState(null,"",url);
  }else if(location.hash&&!location.hash.startsWith("#agent="))return;
  // Resume the normal selection and occupancy checks, including a pending view change.
  if(!selected||current()&&inCLI&&!cli.socket)refresh();
});
window.addEventListener("hashchange",routeView);
document.addEventListener("visibilitychange",()=>{
  if(document.hidden)clearTimeout(timer);
  else {renderInbox();refresh()}
});
document.addEventListener("DOMContentLoaded",routeView);
