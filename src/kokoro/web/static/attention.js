"use strict";
// A session may have both an approval and several blocked turns. Keep each identity
// from the locked snapshot; the sidebar tree and the recent log are only views.
let attentionItems=null, attentionFocus=null, attentionProblem="", attentionSupported=false;
let reviewHistory=null;
const pendingNeeds=new Map();
const needIdentity=({sid,kind,id})=>({sid,kind,id});
const needKey=item=>JSON.stringify(needIdentity(item));
const isSubmitting=item=>!!item&&pendingNeeds.has(needKey(item));
const sameNeed=(a,b)=>a&&b&&a.sid===b.sid&&a.kind===b.kind&&a.id===b.id;
const liveNeed=item=>attentionItems?.find(i=>sameNeed(i,item));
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
  const unique=new Map(),waiting=new Set(),blocked=new Set();
  // The same snapshot proves one approval per waiting SID and at least one
  // review per unknown SID. Other work or closure may mask additional reviews.
  for(const a of data.open){
    if(a.state==="waiting")waiting.add(a.sid);
    if(a.state==="unknown")blocked.add(a.sid);
  }
  if(items.length&&data.bySid.size!==data.agents.length)return null;
  for(const i of items){
    const a=data.bySid.get(i?.sid);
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
  return Array.from(unique.values(),i=>({...i,agent:data.bySid.get(i.sid)}));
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
  if(attentionItems&&data.approval&&!matchesApproval(data.approval,selectedApproval()))attentionItems=null;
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
const selectedApproval=()=>attentionItems?.find(i=>i.kind==="approval"&&i.sid===selected);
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
    const live=liveNeed(f),busy=isSubmitting(f);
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
  if(!liveNeed(item))return refresh();
  const {sid}=item;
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
  attentionFocus={...needIdentity(item),locate:true};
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
  const approval=req&&selectedApproval();
  const legacy=!attentionSupported&&data.attention===undefined;
  // A replacement on the same turn must be opened separately, never substituted
  // under an approval button the user was about to press.
  const showRequest=req&&!a.closed_at&&(legacy||matchesApproval(req,approval))&&(!f||sameNeed(f,approval));
  replace("approval",showRequest?approvalControls(req):"");
  lockAttention(!attentionItems&&(!legacy||!!f));
  if(!f||!attentionItems)return;
  const live=liveNeed(f);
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
  const a=box?liveNeed(f)?.agent:current();
  const req=box?f?.detail?.approval:data.approval;
  if(!el.isConnected||el.disabled||!a||!$("connection").classList.contains("online"))return;
  if(box){
    if(!$("dialog").open||!f.detail||!el.closest("#attentionDetail"))return;
  }else if(inCLI||sid!==selected||data.selected!==undefined&&data.selected!==a.name||
           !el.closest(review?"#messages":"#approval"))return;
  if(review?el.closest("[data-record]")?.dataset.record!=="msg:"+id:a.closed_at||id!==req?.token)return;
  const item={sid,kind:review?"review":"approval",id:review?id:req.key||req.token};
  if(isSubmitting(item)||f&&!sameNeed(f,item))return;
  if(attentionSupported&&!liveNeed(item))return refresh();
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
