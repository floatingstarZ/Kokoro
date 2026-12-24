"use strict";
let expandedGoal="";
const goalMembers=root=>teamMembers(data.open,root);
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
  if(!data.bySid.get(sid)?.goal)return notice("此 Goal 已移除。");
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
  const patrol=g.patrol&&data.bySid.get(g.patrol.sid);
  const w=patrol?.patrol_sid===selected?patrol:null;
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
    ${w?`<small>每 ${g.patrol.minutes} 分钟巡检 · ${g.patrol.search?"按需联网调研":"不联网调研"} · 由 Goal 代理决策</small>`:""}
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
      const worker=data.bySid.get(m.target_sid);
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
  show("创建 Goal 代理",`<div class="twinIntro">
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
        <label><input type="checkbox" name="watch">${icon("clock")}独立巡检</label>
        <fieldset id="patrolFields" hidden disabled>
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
