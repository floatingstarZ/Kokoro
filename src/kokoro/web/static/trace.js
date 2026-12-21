"use strict";
// Only a click or a manual refresh reads message details. Each request owns
// its panel, even when the same ID is opened again before an old reply arrives.
let mailTrace,returnNotice;
// Keep the notice across state refreshes until the next selection or navigation.
function clearReturnNotice(){
  if(!returnNotice)return;
  $("netHint").textContent=returnNotice.previous;
  returnNotice=null;
}
// Unix seconds only, before year 10000. Do not infer a unit for invalid dates.
const traceDate=t=>Number.isFinite(t)&&t>0&&t<253402300800;
function closeMailTrace(back=false){
  clearReturnNotice();
  if(!mailTrace)return;
  const anchor=mailTrace;
  mailTrace=null;
  $("netTrace").hidden=true;
  $("traceSteps").replaceChildren();
  traceRelation(null);
  updateReturn();
  if(back&&!restoreResult($("traffic"),anchor)){
    returnNotice={id:anchor.id,previous:$("netHint").textContent};
    $("netHint").textContent="原消息已移出当前列表";
    $(dueOnly?"dueMail":"allMail").focus({preventScroll:true});
  }
}
// A trace must still describe the same message, roster and team.
function validateMailTrace(rows,byId,members){
  const t=mailTrace,route=mailRoutes.get(t.id);
  if(data.cwd!==t.cwd||expandedSid||showRelations||(route===null)!==t.disputed)return closeMailTrace();
  const changed=sid=>t.open.has(sid)!==byId.has(sid);
  // Until both endpoints are known, even a failed lookup belongs to the old roster.
  if((!t.from||!t.to)&&(t.open.size!==byId.size||[...t.open].some(changed)))return closeMailTrace();
  const m=rows.find(r=>r.id===t.id);
  if(m&&m.reply_to!==t.replyTo)return closeMailTrace();
  for(const [i,sid] of [t.from,t.to].entries()){
    if(!sid)continue;
    if(changed(sid)||members&&!members.has(byId.get(sid))||m&&sid!==route?.pair[i])return closeMailTrace();
  }
}
// Compare with the map's existing feed only. Never fetch details on a state tick.
function checkTraceUpdate(rows){
  const snapshot=mailTrace?.snapshot;
  if(!snapshot)return;
  const {root,cards,replies,path}=snapshot;
  let changed=false;
  for(const m of rows){
    if(m.reply_to===root&&!replies.has(m.id)||m.id===root&&m.answered&&!replies.size)changed=true;
    const card=cards.get(m.id);
    if(!card)continue;
    const {record,slot}=card;
    if(record&&record.state!==m.state)changed=true;
    const conflict=mailRoutes.get(m.id)===null||record&&routeConflict(routeIds(m),routeIds(record));
    if(!conflict&&(m.reply_to===undefined||m.reply_to===(record?record.reply_to??null:root)))continue;
    // Revoke evidence even if its request is still in flight. If the path
    // back to the original breaks, only the selected reply stands on its own.
    if(!slot||path.has(m.id)){
      const selected=path.get(mailTrace.id);
      if(!selected||m.id===mailTrace.id)return closeMailTrace();
      cards.clear();
      mailTrace.snapshot=null;
      $("traceUpdate").hidden=true;
      $("traceSteps").innerHTML=traceNotice(m.id,"原单关联或身份已变化，请手动刷新")+traceRecord(selected,null,true);
      return;
    }
    cards.delete(m.id);
    const issue=card.linkIssue?" · "+card.linkIssue:"";
    slot.innerHTML=traceNotice(m.id,conflict?"回信查询失败 · 消息身份冲突"+issue+" · 请单独重查该回信":"回信关联已变化，请手动刷新");
  }
  const hint=$("traceUpdate");
  const text=changed?"状态或回信已变化，请手动刷新":
    !rows.some(m=>m.id===root)?"原单不在近期列表，需手动刷新":"";
  if(hint.textContent!==text)hint.textContent=text;
  hint.hidden=!text;
}
function traceNotice(id,text){
  return `<div class="traceNotice">${id?`<code>ID ${esc(id)}</code>`:""}${esc(text)}</div>`;
}
function requestsReply({return_result:value}){
  if(value===1||value===true)return true;
  if(value===0||value===false)return false;
  return null;
}
function absentReply(m){
  const requested=requestsReply(m);
  if(requested===false)return "未要求自动回传 · 暂无回信";
  if(m.state==="cancelled")return "委托已取消 · 未见回信";
  if(m.state==="failed"||m.state==="interrupted")return "执行"+states[m.state]+" · 未见回信";
  if(requested===null)return "回传要求未知 · 暂无回信";
  if(liveMail(m))return states[m.state]+" · 等待回信";
  return m.state==="completed"?"执行已完成 · 未见回信，原因未知":"投递情况未知 · 未见回信";
}
const knownPeers=m=>validStarId(m.sender_sid)&&validStarId(m.target_sid);
function traceRecord(m,root,selected=false,number=""){
  const reply=!!m.reply_to,direct=reply&&m.reply_to===root?.id;
  const identified=knownPeers(m)&&(!direct||knownPeers(root));
  const from=esc(m.sender||"未知"),to=esc(m.name||"未知");
  const stampOf=t=>traceDate(t)?stamp(t):"未知";
  const text=value=>typeof value==="string"&&value.trim()?resultText(value):"";
  const requested=requestsReply(m);
  const policy=requested===null?"回传要求未知":requested?"要求回传":"未要求自动回传";
  const phase=Object.hasOwn(states,m.state)?states[m.state]:"未知";
  const output=text(m.output);
  const missing=({queued:"等待开始",sending:"等待投递确认",running:"等待结果",cancelled:"取消原因未知",
    failed:"失败原因未知",interrupted:"中断原因未知",unknown:"投递情况未知",unconfirmed:"未确认投递结果"})[m.state]||"结果未知";
  return `<div class="traceRecord${reply?" traceReply":""}" data-message="${esc(m.id)}">
    <div class="tracePoint">
      <div class="traceHeading"><b>${reply?"回信"+number:m.return_result?"委托":"消息"}</b><span>${from} → ${to}</span>
        <em>${reply?(selected?"所选回信":""):policy}</em></div>
      <small>入队 ${stampOf(m.ts)}</small><code>ID ${esc(m.id)}</code>
      ${identified?"":"<small>双方身份未核实 · SID 不完整</small>"}
      ${reply&&root&&!direct?`<code>回复 ${esc(m.reply_to)}</code>`:""}
      ${text(m.body)||"<small>正文未知</small>"}
    </div>
    <div class="tracePoint" data-state="${esc(m.state)}">
      <div class="traceHeading"><b>${direct&&identified?"负责人处理":reply?"接收方处理":"执行"}</b><span>${to}</span><em>${esc(phase)}</em></div>
      <details class="traceProof">
        <summary title="查看轮次和双方身份">开始 ${stampOf(m.started)}${m.state==="completed"?" · 完成时间未知":""}</summary>
        <code>轮次 ID ${esc(m.turn||"未知")}</code>
        <code>发件方 SID ${validStarId(m.sender_sid)?esc(m.sender_sid):"未知"}</code><code>收件方 SID ${validStarId(m.target_sid)?esc(m.target_sid):"未知"}</code>
        ${reply?`<code>回复 ID ${esc(m.reply_to)}</code>`:""}
      </details>
      ${output||`<small>${esc(missing)}</small>`}
      ${direct&&m.state==="completed"?"<small>验收结果未知</small>":""}
    </div></div>`;
}
const currentTrace=request=>mailTrace===request&&!$("network").hidden&&location.hash==="#network";
const traceSummary=id=>data.flow?.find(m=>m.id===id);
async function readTraceMessage(id,path){
  if(!validStarId(id)||path.has(id))throw Error("原单关联异常");
  const before=traceSummary(id);
  if(before&&!peerMail(before))throw Error("不展示非协作来源");
  const record=await resultStatus(id);
  const after=traceSummary(id);
  if(!peerMail(record)||after&&!peerMail(after))throw Error("不展示非协作来源");
  for(const row of [before,after]){
    if(row?.reply_to!==undefined&&row.reply_to!==(record.reply_to??null))throw Error("消息关联不一致");
  }
  return record;
}
// A disputed ID needs a manual retry. Both summaries and the detail must agree.
function uniqueTraceSummary(id){
  const matches=(data.flow||[]).filter(m=>m.id===id);
  return matches.length===1?matches[0]:null;
}
function acceptTraceRoute(request,m,retry){
  if(request.replyTo&&request.replyTo!==m.reply_to)throw Error("消息关联不一致");
  if(!mailRoutes.has(m.id))return;
  if(retry&&mailRoutes.get(m.id)===null){
    const now=uniqueTraceSummary(m.id);
    if(["sender_sid","target_sid"].every(k=>validStarId(retry[k])&&retry[k]===m[k]&&now?.[k]===m[k])){
      mailRoutes.delete(m.id);
      request.disputed=false;
      return drawNetwork();
    }
  }
  const changed=noteRoute(m);
  request.disputed=mailRoutes.get(m.id)===null;
  if(request.disputed)request.from=request.to="";
  if(changed)drawNetwork();
  if(request.disputed)throw Error("消息身份冲突 · 请核对双方 SID 后重查");
}
// Only a current, ID-checked result with matching links in both directions
// may change a route. A missing list still permits reading partial evidence.
function acceptTraceLink(parent,child,received){
  const listed=Array.isArray(parent.replies);
  const issue="回信关联不一致";
  if(child.reply_to!==parent.id||listed&&!parent.replies.includes(child.id))throw Error(issue);
  const route=mailRoutes.get(received.id);
  if(route===null)throw Error("消息身份冲突 · 请单独重查");
  if(routeConflict(routeIds(received),route?.pair)){
    if(listed){
      const card=mailTrace.snapshot?.cards.get(received.id);
      if(card)card.linkIssue=issue;
      noteRoute(received);
      drawNetwork();
    }
    throw Error(issue+" · 消息身份冲突");
  }
  const endpoints=m=>routeIds(m,mailRoutes.get(m.id)?.pair);
  if(routeConflict(endpoints(parent),endpoints(child).reverse()))throw Error(issue);
  if(listed&&route&&noteRoute(received))drawNetwork();
}
async function loadMailTrace(request){
  mailTrace=request;
  request.snapshot=null;
  request.disputed=mailRoutes.get(request.id)===null;
  const retry=request.disputed&&uniqueTraceSummary(request.id);
  const target=$("traceSteps"),path=new Map();
  $("traceUpdate").hidden=true;
  target.scrollTop=0;
  target.innerHTML=traceNotice(request.id,"正在查询…");
  let root;
  try{
    const m=await readTraceMessage(request.id,path);
    if(!currentTrace(request))return;
    acceptTraceRoute(request,m,retry);
    if(!currentTrace(request))return;
    request.state=m.state;
    [request.from,request.to]=mailRoutes.get(m.id)?.pair||[request.from,request.to];
    traceRelation(null);
    root=m;
    // Follow only explicit parent links. A patrol report's source is private.
    while(root.reply_to){
      path.set(root.id,root);
      const sender=root.sender_sid||mailRoutes.get(root.id)?.pair[0];
      if(data.bySid.get(sender)?.patrol_sid)throw Error("巡检报告不追溯定时输入");
      if(!validStarId(sender)&&!traceSummary(root.reply_to))
        throw Error("回信发送方身份未知，无法核实原单来源");
      if(path.size===1)target.innerHTML=traceNotice(root.reply_to,"正在查询原单…")+traceRecord(root,null,true);
      const parent=await readTraceMessage(root.reply_to,path);
      if(!currentTrace(request))return;
      acceptTraceLink(parent,root,parent);
      if(!currentTrace(request))return;
      root=parent;
    }
  }catch(e){
    if(currentTrace(request))target.innerHTML=traceNotice(root?.reply_to||request.id,
      (root?"原单未知 · ":"查询失败 · ")+e.message)+[...path.values()].reverse().map(m=>traceRecord(m,null,m.id===request.id)).join("");
    return;
  }
  drawTraceReplies(request,root,path);
}
// Preserve the server's order from either entry. A missing list is not an empty list.
function drawTraceReplies(request,root,path){
  const target=$("traceSteps");
  const list=Array.isArray(root.replies)?root.replies:null;
  const visible=(data.flow||[]).filter(m=>m.reply_to===root.id&&peerMail(m));
  const ids=new Set((list||visible.map(m=>m.id)).filter(id=>validStarId(id)&&id!==root.id));
  for(const id of [...path.keys()].reverse())ids.add(id);
  const partial=!list||list.some(id=>!validStarId(id)||id===root.id)||visible.some(m=>!ids.has(m.id))||
    !ids.size&&data.flow?.some(m=>m.id===root.id&&m.answered);
  const note=partial?"回信清单不完整 · 总数未知":ids.size?"":absentReply(root);
  const cards=new Map([[root.id,{record:root}]]);
  request.snapshot={root:root.id,cards,replies:ids,path};
  target.innerHTML=traceRecord(root)+(note?traceNotice("",note):"");
  let index=0;
  for(const id of ids){
    const number=!partial&&ids.size>1&&path.size<=1?" "+(++index)+"/"+ids.size:"";
    const slot=document.createElement("div");
    target.append(slot);
    const card={slot,record:path.get(id)};
    cards.set(id,card);
    if(card.record){
      slot.innerHTML=traceRecord(card.record,root,id===request.id,number);
      continue;
    }
    slot.innerHTML=traceNotice(id,"正在查询回信…");
    const active=()=>currentTrace(request)&&cards.has(id);
    readTraceMessage(id,path).then(reply=>{
      if(!active())return;
      acceptTraceLink(root,reply,reply);
      if(!active())return;
      card.record=reply;
      slot.innerHTML=traceRecord(reply,root,false,number);
    }).catch(e=>{
      if(active())slot.innerHTML=traceNotice(id,"回信查询失败 · "+e.message);
    });
  }
  checkTraceUpdate(data.flow||[]);
}
function openMailTrace(button){
  const {result:id}=button.dataset;
  const mail=traceSummary(id);
  if(!peerMail(mail)||!validStarId(id))return;
  clearReturnNotice();
  const [from,to]=mailRoutes.get(id)?.pair||[];
  const open=new Set(data.agents.filter(openStar).map(a=>a.sid));
  const offset=button.getBoundingClientRect().top-$("traffic").getBoundingClientRect().top;
  $("netTrace").hidden=false;
  $("traceBack").focus({preventScroll:true});
  loadMailTrace({id,from,to,state:mail.state,replyTo:mail.reply_to,open,offset,cwd:data.cwd});
  updateReturn();
  traceRelation(null);
}
$("traceBack").onclick=()=>closeMailTrace(true);
$("traceRefresh").onclick=()=>{if(mailTrace)loadMailTrace({...mailTrace})};
for(const event of ["hashchange","pagehide"])window.addEventListener(event,()=>closeMailTrace());
document.addEventListener("keydown",e=>{
  if(e.key==="Escape"&&!e.defaultPrevented&&mailTrace)closeMailTrace(true);
});
