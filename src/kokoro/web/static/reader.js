"use strict";
const reviewButton=id=>button("review","核对并解除阻塞",id);
const unknownResult="连接中断，未确认结果，未自动重发。";
const messageSource=m=>m.timer_id?.startsWith("heartbeat-")?"心跳":m.timer_id?.startsWith("patrol:")?"Goal 巡检":m.timer_id?"触发器"+(m.sender==="user"?"":" · "+m.sender):m.sender==="user"?"你":(m.reply_to?"回信 · ":"来自 ")+m.sender;
// Older chat deliveries embedded an envelope and operating instructions in the transcript.
function chatText(m){
  if(typeof m.id==="string"&&m.id.startsWith("chat-job-")&&m.body.startsWith("【聊天 #")){
    try{
      const {title,message}=JSON.parse(m.body.split("\n",2)[1]);
      if(typeof title==="string"&&typeof message==="string")return "【"+title+"】\n"+message;
    }catch{}
  }
  return m.body;
}
function renderMessage(m,name,focused,early) {
  const src=m.native_input?"你 · 同轮追加":messageSource(m);
  const actions=m.inherited||m.native_input?"":m.state==="running"?button("interrupt","中断",m.id):m.state==="queued"?button("drop","撤回",m.id):m.state==="unknown"?reviewButton(m.id):"";
  const brief=m.depth===1&&m.sender==="user"&&m.body.startsWith("【KoKoRo · 首次对齐】");
  const body=brief?'<details><summary>首次对齐 · 查看带入的记录</summary>'+esc(m.body)+'</details>':esc(chatText(m));
  const key=m.record;
  let html='<article data-record="'+esc(key)+'"'+(focused?' class="located"':'')+'><div class="question"><div class="bubble">'+body+'</div><div class="meta">'+(m.inherited?'继承 · ':'')+esc(src)+' · '+time(m.ts)+' · '+esc(states[m.state]||m.state)+actions+markStar(m)+'</div></div>';
  if(m.output || ((!m.native_split||m.native_final)&&(m.state==="running" || m.state==="unknown"))){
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
    m.record=m.record||(m.inherited?"base:"+sid+":"+(++distance):"msg:"+m.id);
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
  if(!ordered.length&&!a.closed_at&&a.name==="Tutorial"&&a.profile?.name==="Tutorial"&&
     a.profile.tools==="none"&&a.terminal==="none"){
    renderTutorial(list);
    return historyControls();
  }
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
  if(inCLI||$("tutorial")||area.dataset.current!==selected||!area.clientHeight||replyScroll==="locate")return;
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
