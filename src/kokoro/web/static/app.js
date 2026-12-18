"use strict";
const $ = id => document.getElementById(id);
const esc = x => String(x ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const time = ts => new Date(ts * 1000).toLocaleTimeString('zh-CN',{hour12:false});
const states = {closed:"已关闭",idle:"空闲",running:"运行中",waiting:"待审批",queued:"排队中",unknown:"待核对",incomplete:"状态未知",completed:"已完成",cancelled:"已取消",failed:"失败",interrupted:"已中断",unconfirmed:"未确认",sending:"发送中"};
const drafts = new Map(), readings = new Map(), narrow = matchMedia("(max-width:740px)");
let data, selected="", seq=0, modalAction, error="", pending=new Map(), timer;
const cli = new NativeView(()=>view(false));
const current = () => data?.agents.find(a=>a.sid===selected);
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
function openTab(sid,reply=0){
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
function statusLabel(a,header){
  const extras=[];
  if(a.started)extras.push(durationSince(a.started));
  if(a.queued)extras.push(a.queued+" 条排队");
  if(header && !a.closed_at && a.terminal!=="exited")extras.push("终端"+terminals[a.terminal]);
  else if(!extras.length && a.state==="idle"){
    if(a.terminal==="background")extras.push("后台");
  }
  if(a.naming&&header)extras.push("主 Agent 取名中");
  return stateText(a)+(extras.length?" · "+extras.join(" · "):"");
}
function status(a,header=false){
  const badge=a.decision_sid?`<span class="twinBadge">${header&&a.goal?goalLabel(a,"KoKoRo · "):"KoKoRo"}</span>`:
    a.patrol_sid?'<span class="patrolBadge">'+icon("clock")+'巡检</span>':
    a.owner_sid&&!header?'<span class="workerBadge">Worker</span>':"";
  // Ticks edit text in place. A new start must invalidate replace() even at the same displayed age.
  const clock=a.started?` data-running="${esc(a.sid)}" data-started="${esc(a.started)}"`:"";
  return `<small${clock}>${badge}<i class="dot ${esc(a.state)}"></i>${esc(statusLabel(a,header))}</small>`;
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
const reviewButton=id=>button("review","核对并解除阻塞",id);
const unknownResult="连接中断，未确认结果，未自动重发。";
const messageSource=m=>m.timer_id?.startsWith("patrol:")?"Goal 巡检":m.timer_id?"触发器"+(m.sender==="user"?"":" · "+m.sender):m.sender==="user"?"你":(m.reply_to?"回信 · ":"来自 ")+m.sender;
function renderMessage(m,name,focused,early) {
  const src=messageSource(m);
  const actions=m.inherited?"":m.state==="running"?button("interrupt","中断",m.id):m.state==="queued"?button("drop","撤回",m.id):m.state==="unknown"?reviewButton(m.id):"";
  const brief=m.depth===1&&m.sender==="user"&&m.body.startsWith("【KoKoRo · 首次对齐】");
  const body=brief?'<details><summary>首次对齐 · 查看带入的记录</summary>'+esc(m.body)+'</details>':esc(m.body);
  const key=m.record;
  let html='<article data-record="'+esc(key)+'"'+(focused?' class="located"':'')+'><div class="question"><div class="bubble">'+body+'</div><div class="meta">'+(m.inherited?'继承 · ':'')+esc(src)+' · '+time(m.ts)+' · '+esc(states[m.state]||m.state)+actions+'</div></div>';
  if(m.output || m.state==="running" || m.state==="unknown"){
    const fallback=m.state==="unknown"?unknownResult:"正在处理…";
    html+='<div class="response">'+avatar(name)+'<div><b>'+esc(name)+'</b>'+(focused&&m.focus?' <small>已定位 · 最终回复</small>':'')+'<p>'+esc(m.output||fallback)+'</p><small>'+esc(m.activity)+'</small></div></div>';
  }
  return html+(early?'<div class="historyGap">已定位到较早的记录 · 继续向前翻阅可查看中间记录</div>':"")+"</article>";
}
function atBottom(area){
  return area.scrollHeight-area.scrollTop-area.clientHeight<=1;
}
// Any inherited rows in state are a suffix of the immutable fork prefix.
// The history endpoint uses the same keys, even for identical inputs in one turn.
function recordWindow(messages,sid){
  let distance=0;
  for(let i=messages.length-1;i>=0;i--){
    const m=messages[i];
    m.record=m.inherited?"base:"+sid+":"+(++distance):"msg:"+m.id;
  }
  return messages.filter(m=>!m.earlier);
}
function visibleRecords(area){
  const viewport=area.getBoundingClientRect(),offsets=new Map(),rows=$("messages").children;
  // Scrolling a long transcript should only measure the visible rows and a binary search.
  let lo=0,hi=rows.length;
  while(lo<hi){
    const mid=(lo+hi)>>1;
    if(rows[mid].getBoundingClientRect().bottom<=viewport.top)lo=mid+1;
    else hi=mid;
  }
  for(let i=lo;i<rows.length;i++){
    const row=rows[i],rect=row.getBoundingClientRect();
    if(rect.top>=viewport.bottom)break;
    if(!row.dataset.record)continue;
    const y=rect.top-viewport.top;
    // Avoid accumulating fractional-pixel rounding across successive updates.
    const offset=row._anchorY!==undefined&&Math.abs(row._anchorY-y)<1?row._anchorY:y;
    offsets.set(row.dataset.record,offset);
  }
  return offsets;
}
// A tab retains a transcript only while reading away from the end. Pending
// selections have no rendered rows yet and must not erase the last bookmark.
function rememberReading(native=inCLI){
  const area=$("scroll");
  if(!selected)return;
  if(!inCLI&&area.dataset.current===selected&&area.clientHeight){
    const offsets=atBottom(area)?null:visibleRecords(area);
    readings.set(selected,{native,offsets,width:area.clientWidth,height:area.clientHeight,top:area.scrollTop,reply:replyFocus,
      history:offsets?transcript:null});
    $("latest").hidden=!offsets;
  }else if(readings.has(selected)){
    readings.get(selected).native=native;
  }else if(!native){
    readings.set(selected,{native});
  }
}
function locateRecord(key,offset=14){
  const area=$("scroll"),row=$("messages").querySelector('article[data-record="'+CSS.escape(key)+'"]');
  if(!row||area.dataset.current!==selected||!area.clientHeight)return false;
  area.scrollTop+=row.getBoundingClientRect().top-area.getBoundingClientRect().top-offset;
  row._anchorY=offset;
  return true;
}
function restoreReading(area,offsets,reflow=false){
  // After wrapping changes, prefer a visible heading over the previous
  // turn's trailing lines. A tall turn may be the only visible record.
  const heading=reflow&&[...offsets].find(([,y])=>y>=0&&y<area.clientHeight/2);
  for(const [key,y] of offsets){
    if(heading&&key!==heading[0])continue;
    if(locateRecord(key,reflow?Math.max(0,Math.min(y,area.clientHeight/2)):y))return;
  }
  area.scrollTop=0;
}
function leaveLog(){
  transcript?.closeSearch?.();
  if(transcript)transcript.request=null;
  transcript=null;
  delete $("scroll").dataset.current;
  $("messages")._version=null;
  $("messages").replaceChildren();
  $("logNav").hidden=$("older").hidden=$("logArchive").hidden=true;
}
function historyControls(){
  const {more,request,error,gaps}=transcript,older=$("older"),gap=$("logGap");
  older.hidden=more==null;
  older.disabled=!more||!!request||!!gaps.size;
  let label=more?"加载更早记录":"已到最早记录";
  if(!gaps.size&&request)label="正在加载…";
  if(!gaps.size&&error)label="加载失败 · 重试";
  replace("older",label);
  gap.hidden=!gaps.size;
  gap.disabled=!error;
  replace("logGap",error?"中间记录加载失败 · 重试":"正在补齐中间记录…");
  gap.title=older.title=error||"";
}
// Reuse unchanged articles. Prepending a page or updating a running reply
// must not replace a reader's selection or close an expanded <details>.
function paintLog(offsets,reflow=false){
  const area=$("scroll"),list=$("messages"),a=current(),{rows,focus}=transcript;
  // A separately located reply is not the start of the contiguous range.
  // Once its page arrives, keep only the highlighted final answer in place.
  const early=focus?.earlier&&!rows.some(m=>m.record===focus.record);
  const ordered=early?[focus,...rows]:rows;
  const existing=new Map(Array.from(list.children,node=>[node.dataset.record,node]));
  let next=null;
  for(let i=ordered.length-1;i>=0;i--){
    const m=ordered[i].record===focus?.record?focus:ordered[i];
    let node=existing.get(m.record);
    if(m===focus||node?._message!==m||node._name!==a.name){
      const html=renderMessage(m,a.name,m===focus,early&&m===focus);
      if(node?._html!==html){
        node?.remove();
        (next||list).insertAdjacentHTML(next?"beforebegin":"beforeend",html);
        node=next?next.previousElementSibling:list.lastElementChild;
        node._html=html;
      }
      node._message=m;
      node._name=a.name;
    }
    if(node.nextElementSibling!==next)list.insertBefore(node,next);
    next=node;
    existing.delete(m.record);
  }
  for(const node of existing.values())node.remove();
  if(!rows.length)list.innerHTML='<div class="intro">'+avatar(a.name)+'<h1>'+esc(a.name)+'</h1><p>可以直接发任务，或让它联系同一目录的其他 Agent。</p></div>';
  historyControls();
  $("latest").hidden=!offsets;
  if(offsets)restoreReading(area,offsets,reflow);
  else if(!replyScroll)area.scrollTop=area.scrollHeight;
  if(replyScroll!=="locate")rememberReading();
}
async function loadEarlier(){
  const t=transcript;
  if(!t||t.request||(!t.more&&!t.gaps.size))return;
  t.expanded=true;
  const before=t.gaps.values().next().value||t.rows[0].record;
  const request=t.request={action:"history",sid:selected,before};
  t.error="";
  historyControls();
  let page;
  try{
    page=await api(request);
  }catch(e){
    if(t.request!==request)return;
    t.request=null;
    t.error=e.message;
    return historyControls();
  }
  // Leaving the log invalidates the request even if the same SID was reselected.
  if(t.request!==request)return;
  t.request=null;
  const {messages,has_more}=page;
  const index=t.rows.findIndex(m=>m.record===before);
  const overlap=index>0?messages.findIndex(m=>m.record===t.rows[index-1].record):-1;
  if(index<0||(index>0&&overlap<0&&!has_more)){
    t.error="找不到相邻记录";
    return historyControls();
  }
  // Capture after the await: the reader may have kept scrolling during the request.
  const area=$("scroll"),offsets=atBottom(area)?null:visibleRecords(area);
  if(!offsets&&t.gaps.size)return followLatest();
  if(index>0){
    t.gaps.delete(before);
    if(overlap<0)t.gaps.add(messages[0].record);
    // A running reply can finish while an entire window rolls past it.
    for(let i=overlap,j=index-1;i>=0&&t.rows[j]?.record===messages[i].record;i--,j--){
      t.rows[j]=messages[i];
    }
  }else t.more=has_more;
  t.rows.splice(index,0,...messages.slice(overlap+1));
  paintLog(offsets);
  t.syncSearch?.(messages);
  if(t.gaps.size)loadEarlier();
}
$("older").onclick=$("logGap").onclick=loadEarlier;
function resetWindow(t,rows){
  t.request=null;
  t.expanded=false;
  t.error="";
  t.gaps.clear();
  t.rows=rows;
  t.more=rows.length===100?true:null;
}
function followLatest(){
  replyScroll="";
  // A gap is only needed to connect the reader's old position to the tail.
  // Retire the pending request even if no further state change arrives.
  if(transcript.gaps.size){
    resetWindow(transcript,transcript.rows.slice(-100));
    return paintLog(null);
  }
  const area=$("scroll");
  area.scrollTop=area.scrollHeight;
  rememberReading();
}
$("latest").onclick=followLatest;
function renderLog(a){
  const area=$("scroll"),saved=replyScroll==="locate"?null:readings.get(selected);
  const reading=replyScroll!=="locate"&&(replyScroll||!atBottom(area));
  const offsets=transcript?(reading?visibleRecords(area):null):saved?.offsets;
  const t=transcript??=saved?.history??{rows:[],gaps:new Set()};
  const recent=recordWindow(data.messages,selected);
  t.focus=data.messages.find(m=>m.focus||m.earlier);
  // Overlap alone doesn't protect the first visible row, including a saved
  // bookmark. Only slide an unexpanded window if that row will survive.
  const anchor=offsets?.keys().next().value;
  const start=t.rows.findLastIndex(m=>m.record===recent[0]?.record);
  if(!recent.length||!t.rows.length||!offsets||(!t.expanded&&recent.some(m=>m.record===anchor))){
    resetWindow(t,recent);
  }else if(start>=0){
    t.rows.splice(start,Infinity,...recent);
  }else{
    t.gaps.add(recent[0].record);
    t.rows.push(...recent);
  }
  area.dataset.current=selected;
  $("messages")._version=data.history_version;
  $("logNav").hidden=!t.rows.length;
  $("logArchive").hidden=!a.closed_at;
  if(a.closed_at)replace("logArchive",'<div>会话已关闭 · '+stamp(a.closed_at)+'<br>重新打开后继续排队消息和定时器。</div>');
  updateComposer();
  paintLog(offsets,saved?.width!==area.clientWidth);
  t.syncSearch?.(recent);
  if(t.gaps.size&&!t.error)loadEarlier();
}
// Chromium can send a scroll event before the resize notification. In
// either order, use the last position measured at the old width first.
function trackReading(){
  const area=$("scroll");
  if(inCLI||area.dataset.current!==selected||!area.clientHeight||replyScroll==="locate")return;
  const saved=readings.get(selected);
  if(saved?.width&&(saved.width!==area.clientWidth||!saved.offsets&&saved.height!==area.clientHeight)){
    // A manual jump to the end can land before ResizeObserver. Shrinking
    // the content can also clamp to the end, but never increases scrollTop.
    if(saved.offsets){
      if(!atBottom(area)||area.scrollTop<=saved.top)restoreReading(area,saved.offsets,true);
    }else if(area.scrollTop>=saved.top)area.scrollTop=area.scrollHeight;
  }
  if(transcript?.gaps.size&&atBottom(area))return followLatest();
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
  syncAttention(data.attention);
  const checks=patrols.map(w=>`<button class="watchTimer" data-sid="${w.patrol_sid}" title="查看 Goal · ${esc(w.patrol_name)}">
    ${icon("clock")}<b>${esc(w.patrol_name)}</b>巡检 · ${time(w.patrol_due)}</button>`).join("");
  replace("timers",checks+data.timers.map(t=>'<div class="timer">'+button("cancel","取消",t.id)+"<b>"+esc(t.name)+"</b><p title=\""+esc(t.body)+"\">"+esc(t.body)+"</p><small>每 "+t.seconds+" 秒 · 剩 "+t.remaining+" 次 · "+(t.paused?"已暂停":time(t.due))+"</small></div>").join("")||'<div class="hint">暂无定时消息</div>');
  if((!a||inCLI)&&transcript)leaveLog();
  if(!a) return;
  $("logLabel").textContent=a.state==="unknown"?"核对记录":a.queued?"记录 · "+a.queued:"记录";
  if(inCLI){cli.open(a,data.terminal);return;}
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
// Only a scheduled read may reuse this tab's last snapshot. User actions,
// navigation, returning to the foreground and recovery all need a fresh render.
let networkWidth;
async function refresh(poll=false){
  clearTimeout(timer);
  const n=++seq;
  let retry=true;
  try{
    const network=!$("network").hidden;
    const list=$("dialog").open&&$("attentionList"),item=list?.item;
    const panel=network?"network":!$("dialog").open?"":
      $("terminalPanel")?"terminals":list&&(!item||item.checking)?"attention":$("sharedPanel")?.dataset.tab||"";
    const reuse=poll&&replyScroll!=="locate"&&(!network||networkWidth===innerWidth);
    const next=await api({action:"state",panel,flow:network||panel==="flow",sid:network||inCLI?null:selected,
      state_version:reuse&&data?.state_version||null,
      attention:!network,attention_item:item&&item.detail===undefined?{sid:item.sid,kind:item.kind,id:item.id}:undefined,
      review_id:!network&&!inCLI&&attentionFocus?.kind==="review"?attentionFocus.id:undefined,
      approval_key:!network&&!inCLI&&attentionFocus?.kind==="approval"?attentionFocus.id:undefined,
      reply_version:network?undefined:inbox?.version||null,reply:!network&&!inCLI&&replyFocus||undefined,
      subagents:network&&expandedSid||undefined,history_version:inCLI?null:$("messages")._version});
    if(n!==seq)return;
    const links=$("resultLinks");
    if(links?.dataset.message)refreshResult(links);
    if(next.unchanged){
      // Samples, elapsed times and local PTY readiness can still change.
      data.system=next.system;
      if(network)return;
      renderStats(data.system);
      if(panel==="terminals")renderTerminals();
      // Preserve the single text node after the badges and status dot.
      for(const el of document.querySelectorAll("small[data-running]")){
        const agent=data.agents.find(a=>a.sid===el.dataset.running);
        const value=statusLabel(agent,el.parentElement===$("current"));
        if(el.lastChild.nodeValue!==value)el.lastChild.nodeValue=value;
      }
      return;
    }
    if(!Array.isArray(next?.agents))throw new Error("未能读取会话状态");
    data=next;
    if(readings.size){
      const live=new Set(data.agents.map(a=>a.sid));
      for(const sid of readings.keys())if(!live.has(sid))readings.delete(sid);
    }
    if(network){networkWidth=innerWidth;return drawNetwork()}
    if(selected&&!current()){resetAttention();cli.close();inCLI=true}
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
    if(data)data.state_version=null;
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
function updateComposer(){
  const input=$("prompt");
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
  if(transcript){rememberReading();leaveLog()}
  resetAttention();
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
