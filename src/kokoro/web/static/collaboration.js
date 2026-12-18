"use strict";
const eventLabels={"worker.released":"解除 Worker 关联","agent.forked":"创建分叉","agent.deleted":"删除会话","space.started":"服务启动","space.stopped":"服务停止","agent.imported":"已导入","agent.created":"已创建","agent.started":"启动会话","agent.resumed":"恢复会话","agent.renamed":"已改名","agent.closed":"已关闭","agent.reopened":"重新打开","agent.pin_changed":"置顶状态更新","turn.started":"开始工作","turn.completed":"工作完成","turn.failed":"执行失败","turn.interrupted":"已中断","trigger.created":"新增规则","trigger.updated":"规则更新","trigger.removed":"移除规则","trigger.cancelled":"取消规则","trigger.fired":"规则触发","trigger.failed":"触发失败","message.queued":"消息入队","agent.crashed":"异常退出","app_server.disconnected":"服务断开"};
const ruleLabels={enabled:"监听中",scheduled:"定时中",paused:"目标已关闭",disabled:"已停用",completed:"已投递完"};
const ruleTime=iso=>new Date(iso).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false});
function condition(w){
  if(w.file)return "workspace/"+w.file;
  if(w.event)return w.agent+" · "+eventLabels[w.event];
  return "每 "+(typeof w.every==="number"?w.every+" 秒":w.every);
}
function ruleCard(r){
  const {when:w,then:t,last}=r;
  const state=r.status,failed=last && ["failed","unknown","interrupted"].includes(last.state);
  const extra=w.every?"剩 "+r.remaining+" 次"+(r.next?" · 下次 "+ruleTime(r.next):""):w.file?"文件变化 · 一次":"事件";
  const result=last?ruleTime(last.time)+" · "+(last.error||states[last.state]||last.state):"尚未触发";
  const view=last?.message_id?`<button type="button" data-result="${esc(last.message_id)}">查看记录</button>`:"";
  const control=state==="completed"&&w.file?"再次监听":r.remaining===0?"":state==="disabled"?"启用":"停用";
  const toggle=control&&r.file?`<button type="button" data-rule="${esc(r.id)}" data-enable="${control!=="停用"}">${control}</button>`:"";
  return `<section class="ruleCard" data-state="${state}" title="${esc(r.file)}">
    <div class="ruleHead"><span>${ruleLabels[state]}</span>${esc(extra)}${toggle}</div>
    <div class="route"><b>${esc(condition(w))}</b><i>→</i><strong>${t.restart?"重启 ":""}${esc(t.send||t.restart)}</strong></div>
    <div class="ruleText">${esc(t.message||"恢复原终端，保留未确认任务")}</div>
    <div class="ruleFoot ${failed?"bad":""}">${esc(result)}${view}</div>
  </section>`;
}
function sharedView(tab){
  const rules=data.triggers?.rules||[],errors=Object.entries(data.triggers?.errors||{});
  const tabs={...(data.rule_editor?{flow:"协作"}:{}),rules:"触发器",events:"事件",members:"会话"};
  replace("sharedTabs",Object.entries(tabs).map(([key,label])=>`<button type="button" data-tab="${key}" aria-pressed="${key===tab}">${label}</button>`).join("")+
    (tab==="rules"&&data.rule_editor?'<button type="button" class="primary" id="newRule" '+(data.agents.some(a=>!a.closed_at)?"":"disabled")+'>新建规则</button>':""));
  const row=(label,detail,extra,warning=false)=>`<div class="sharedRow"><i class="dot ${warning?"failed":"idle"}"></i>
    <div><b>${esc(label)}</b><small>${esc(detail)}</small></div><time>${esc(extra)}</time></div>`;
  let html="";
  if(tab==="flow")html=(data.flow||[]).map(m=>{
    const rule=m.timer_id&&rules.find(r=>r.id===m.timer_id);
    const from=m.timer_id?(rule?condition(rule.when):"触发器"):m.sender==="user"?"你":m.sender;
    const type=m.timer_id?"触发":m.reply_to?"回信":m.return_result?"委托 · 要求回传":m.sender==="user"?"直接任务":"委托";
    return `<button type="button" class="flowRow" data-result="${esc(m.id)}">
      <span class="flowMeta">${time(m.ts)} · ${type}</span>
      <span class="route"><b>${esc(from)}</b><i>→</i><strong>${esc(m.name)}</strong></span>
      <span class="flowState"><i class="dot ${esc(m.state)}"></i>${esc(states[m.state]||m.state)}</span>
      <span class="flowText">${esc(m.preview)}</span></button>`;
  }).join("");
  if(tab==="events")html=(data.events||[]).map(e=>{
    const label=eventLabels[e.type]||e.type;
    const rule=e.trigger&&rules.find(r=>r.id===e.trigger);
    const hint=e.error || (rule?condition(rule.when)+" → "+(rule.then.send||rule.then.restart):e.sender?"来自 "+e.sender:e.previous?(e.type==="agent.forked"?"来自 ":"原名 ")+e.previous:e.type);
    return row((e.agent?e.agent+" · ":"")+label,hint,new Date(e.time).toLocaleTimeString("zh-CN",{hour12:false}),/failed|crashed|disconnected/.test(e.type));
  }).join("");
  if(tab==="rules"){
    if(!data.rule_editor)html='<div class="hint">后台仍为旧版本。任务结束后重启 KoKoRo Web 即可使用规则编辑和协作视图。</div>';
    html+=errors.map(([file,error])=>row(file,error,"无效",true)).join("");
    html+=[...rules].reverse().map(ruleCard).join("")||(!errors.length?'<div class="hint">暂无规则 · 可按时间、文件变化或会话事件发送消息</div>':"");
  }
  if(tab==="members")html=data.agents.map(a=>{
    const info=data.activity?.[a.name];
    const facts=[info?.model,info?.statistics?.turns!=null?info.statistics.turns+" 轮":"",info?.usage?.total_tokens?info.usage.total_tokens.toLocaleString()+" tokens":""];
    return row(a.name,facts.filter(Boolean).join(" · ")||"agents/"+a.name,stateText(a),a.state==="failed");
  }).join("");
  replace("sharedList",html||'<div class="hint">暂无记录</div>');
  const list=$("sharedList");
  if(list.returnTo){
    if(tab==="flow"&&!restoreResult(list,list.returnTo))$("error").textContent="原消息已不在最近记录中";
    delete list.returnTo;
  }
}
$("sharedBtn").onclick=()=>openShared("flow");

function preferenceRow(line){
  const match=line.match(/^- \*\*([^*]+)\*\* (.*)$/);
  if(!match)return `<div class="prefRow">${esc(line)}</div>`;
  const [,topic,text]=match, date=text.match(/ （(\d{4}-\d\d-\d\d)）$/);
  const kind=text.match(/^(明确|观察|推测|待确认)[：:]/);
  return `<div class="prefRow"><div><b>${esc(topic)}</b><time>${date?.[1]||""}</time></div>
    ${kind?`<span data-kind="${kind[1]}">${kind[1]}</span>`:""}${esc(text.slice(kind?.[0].length||0,date?.index))}</div>`;
}

$("preferencesBtn").onclick=()=>{
  if(!data)return;
  show("共享偏好",`<div class="prefTools">
      <input id="prefQuery" type="search" placeholder="搜索主题、内容或 Agent" aria-label="搜索偏好" autocomplete="off">
      <select id="prefAuthor" aria-label="按 Agent 筛选"></select>
      <button type="button" id="prefRefresh">刷新</button>
    </div><small id="prefSummary" role="status">正在读取偏好…</small><div id="prefList"></div>`,"");
  const query=$("prefQuery"), author=$("prefAuthor"), list=$("prefList"), button=$("prefRefresh");
  let notes=[], skipped=0;
  function render(){
    const term=query.value.trim().toLowerCase();
    let agents=0,count=0;
    list.innerHTML=notes.map(({name,sid,lines,label})=>{
      if(author.value && author.value!==sid)return "";
      const rows=lines.filter(line=>(label+" "+name+" "+line).toLowerCase().includes(term));
      if(!rows.length)return "";
      agents++;
      count+=rows.length;
      return `<section class="prefGroup"><h3>${avatar(label)}${esc(label)}<small title="${esc(name)}--${sid}.md">${sid.slice(0,8)}</small></h3>
        ${rows.map(preferenceRow).join("")}</section>`;
    }).join("") || `<p class="hint">${notes.length?"没有匹配的偏好，试试其他关键词或 Agent。":"暂无记录。可以告诉 Agent「请记住我偏好的工作方式」。"}</p>`;
    $("prefSummary").textContent=`跨项目 · ${agents} 位 Agent · ${count} 条记录`+(skipped?` · 已跳过 ${skipped} 份不可读的文件`:"");
    list.scrollTop=0;
  }
  button.onclick=async()=>{
    button.disabled=true;
    $("error").textContent="";
    try{
      const result=await api({action:"preferences"});
      if(!list.isConnected)return;
      notes=result.notes;
      skipped=result.skipped;
      const previous=author.value;
      author.replaceChildren(new Option("全部 Agent",""));
      for(const note of notes){
        note.label=data.agents.find(a=>a.sid===note.sid)?.name||note.name;
        author.add(new Option(note.label+" · "+note.sid.slice(0,8),note.sid,false,note.sid===previous));
      }
      query.oninput=author.onchange=render;
      render();
    }catch(e){
      if(!list.isConnected)return;
      $("prefSummary").textContent=notes.length?"刷新失败，仍显示上次读取的偏好。":"读取失败，请重试。";
      $("error").textContent=e.message==="未知操作"?"请重启 KoKoRo Web 后台以加载共享偏好。":e.message;
    }finally{button.disabled=false}
  };
  button.click();
};
$("rulesBtn").onclick=()=>openShared("rules");
const resultTitle=m=>m.name+" · "+(states[m.state]||m.state);
const resultOutput=m=>m.output||"暂无最终答复";
async function resultStatus(id,goal,source){
  const m=await api({action:"status",id});
  if(m.id!==id)throw Error("消息 ID 不一致");
  if(goal){
    checkGoalRecord(m,goal,source);
    if(m.state==="running")return {...m,state:goalJobState(m,data.agents.find(a=>a.sid===m.target_sid))};
  }
  return m;
}
// Show both ends of long reports, including conclusions at the bottom.
function resultText(value,current=false){
  const lines=value.trim().split(/\n+/);
  const chars=Array.from(lines.join(" ").replace(/\s+/g," "));
  const text=current?`<p id="resultOutput" style="margin:0">${esc(value)}</p>`:
    `<div style="white-space:pre-wrap">${esc(value)}</div>`;
  if(chars.length<=44 && value.split("\n").length<=2)return text;
  const head=lines.length>1?Array.from(lines[0]):chars;
  const tail=lines.length>1?Array.from(lines.at(-1)):chars;
  const excerpt=chars.length<=44?chars.join(""):head.slice(0,22).join("")+" … "+tail.slice(-16).join("");
  return `<details><summary style="cursor:pointer">${esc(excerpt)} <small>全文</small></summary>${text}</details>`;
}
function resultCard(el,m,reply,original){
  // Reuse expanded reports across polls, without reformatting long answers.
  // Only deduplicate text after matching IDs.
  const same=reply&&m.body===original?.output;
  if(el.record&&el.same===same&&["id","state","sender","name","body","output"].every(k=>el.record[k]===m[k]))return;
  const state=states[m.state]||m.state;
  const route=reply?"":`<div class="route"><b>${esc(m.sender)}</b><i>→</i><strong>${esc(m.name)}</strong></div>`;
  const body=same?"":(reply?"<small>回信内容</small>":"")+resultText(m.body||"");
  el.innerHTML=route+body+`<div style="margin-top:8px"><small>${esc(m.name)}${reply?" 处理回信":" 执行"} · ${esc(state)}</small>
    ${resultText(resultOutput(m),el.id==="resultMain")}</div>`;
  el.record=m;
  el.same=same;
}
async function refreshResult(links,m){
  const visible=()=>links.isConnected&&$("dialog").open&&!document.hidden;
  if(links.loading||!visible())return;
  links.loading=true;
  try{
    if(!m){
      m=await resultStatus(links.dataset.message,links.goal,links.source);
      if(!visible())return;
      const title=resultTitle(m);
      if($("title").textContent!==title)$("title").textContent=title;
    }
    if(links.goal)links.source=m;
    if(links.goal?.item)$("resultAcceptance").hidden=false;
    $("resultFailure").textContent="";
    const link=(label,id)=>`<section><button type="button" data-result="${esc(id)}">${label} · <span>查询中…</span><small>${esc(id)}</small></button><div></div></section>`;
    const parent=$("resultParent"),main=$("resultMain");
    replace("resultParent",m.reply_to?link("原委托",m.reply_to):"");
    if(links.dataset.message)resultCard(main,m,!!m.reply_to,parent.querySelector("section > div")?.record);
    const replies=(m.replies||[]).map(id=>link("回信",id)).join("");
    replace("resultReplies",replies||(!m.reply_to&&links.dataset.message?"<small>暂无回信</small>":""));
    await Promise.all([...links.querySelectorAll("button")].map(async b=>{
      const status=b.querySelector("span"),card=b.nextElementSibling;
      const original=parent.contains(b),id=b.dataset.result;
      try{
        const r=await resultStatus(id,links.goal,m);
        if(!visible())return;
        if(original ? r.replies&&!r.replies.includes(m.id) : r.reply_to!==m.id)throw Error("关联已变化");
        const state=states[r.state]||r.state;
        if(status.textContent!==state)status.textContent=state;
        resultCard(card,r,!original,m);
        if(original)resultCard(main,m,true,r);
      }catch(e){
        if(!visible())return;
        status.textContent="查询失败 · "+e.message;
        card.replaceChildren();
        card.record=null;
        if(original)resultCard(main,m,true);
      }
    }));
  }catch(e){
    if(visible()){
      if(links.goal){
        $("title").textContent="团队记录读取失败";
        if(links.goal.item)$("resultAcceptance").hidden=true;
        replace("resultParent","");
        replace("resultReplies","");
        $("resultMain").replaceChildren();
        $("resultMain").record=null;
      }
      $("resultFailure").textContent="回信查询失败 · "+e.message;
    }
  }finally{links.loading=false}
}
// Keep the entry row, even after following links or receiving new messages.
function restoreResult(list,anchor){
  const row=list.querySelector(`[data-result="${CSS.escape(anchor.id)}"]`);
  if(!row)return false;
  list.scrollTop+=row.getBoundingClientRect().top-list.getBoundingClientRect().top-anchor.offset;
  row.focus({preventScroll:true});
  return true;
}
async function openResult(button,back,anchor){
  if(!anchor&&(back==="flow"||back==="network")){
    const list=$(back==="flow"?"sharedList":"traffic"),id=button.dataset.result;
    const row=list.querySelector(`[data-result="${CSS.escape(id)}"]`);
    if(row)anchor={id,offset:row.getBoundingClientRect().top-list.getBoundingClientRect().top};
  }
  const dialog=$("dialog"),request=Symbol();
  dialog.openingResult=request;
  const valid=()=>button.isConnected&&dialog.open&&dialog.openingResult===request;
  button.disabled=true;
  $("error").textContent="";
  try{
    const goal=back==="goal"?anchor:null;
    const m=await resultStatus(button.dataset.result,goal,button.closest("#resultLinks")?.source);
    if(!valid())return;
    const type=m.timer_id?"触发消息":m.reply_to?"回信":m.sender==="user"?"输入":"委托";
    const trace=back!=="rules"&&(type==="委托"||type==="回信");
    show(resultTitle(m),`<div class="ruleDetail${goal?" goalDetail":""}">
      ${goal?.item?`<section id="resultAcceptance"><strong>${esc(goal.item.title)}</strong><p>验收依据 · ${esc(goal.item.evidence)}</p></section>`:""}
      ${goal?`<small>${esc(current().name)} · ${stamp(m.ts)}</small>`:""}
      <small>${type} · ${esc(m.id)}</small>
      <div id="resultLinks"><small id="resultFailure" role="alert"></small><div id="resultParent"></div>
        <div id="resultMain">${trace?"":`<p>${esc(m.body)}</p><small>执行结果</small><p id="resultOutput">${esc(resultOutput(m))}</p>`}</div>
        <div id="resultReplies"></div></div>
      </div><button type="button" id="backRules">← 返回${goal?"团队进展":back==="network"?"星图":back==="rules"?"触发器":"协作"}</button>`,"");
    $("backRules").onclick=()=>{
      if(goal){
        dialog.close();
        if(selected===goal.sid)$("goalProgress")?.querySelector(`[data-result="${CSS.escape(goal.id)}"]`)?.focus();
        return;
      }
      if(back!=="network")return openShared(back,anchor);
      $("dialog").close();
      if(anchor)restoreResult($("traffic"),anchor);
    };
    const links=$("resultLinks");
    if(goal)links.goal=goal;
    if(trace)links.dataset.message=m.id;
    links.onclick=e=>{
      const b=e.target.closest("button");
      if(b)openResult(b,back,anchor);
    };
    refreshResult(links,m);
  }catch(err){
    if(valid()){
      if(button.id==="openingMessage")button.textContent="无法读取这条记录";
      $("error").textContent=err.message;
    }
  }finally{button.disabled=false}
}
function openShared(tab,anchor){
  if(!data?.shared)return;
  if(tab==="flow"&&!data.rule_editor)tab="events";
  show("共享空间",`<div id="sharedPanel"><div class="sharedPath"><code>${esc(data.shared)}</code><button type="button" id="copyDir">复制路径</button></div>
    <div id="sharedTabs"></div><div id="sharedList"></div>
    <small>${data.capture?"已启用请求采集":"模型直连"} · 原生会话和精简对话保存在 agents/</small></div>`,"");
  $("copyDir").onclick=async()=>{
    try{await navigator.clipboard.writeText(data.shared);$("copyDir").textContent="已复制"}catch{$("copyDir").textContent="请手动复制"}
  };
  $("sharedTabs").onclick=e=>{
    if(e.target.id==="newRule")return schedule(true);
    const key=e.target.closest("button")?.dataset.tab;
    if(key){$("sharedPanel").dataset.tab=key;sharedView(key);$("sharedList").scrollTop=0;refresh();}
  };
  $("sharedList").onclick=async e=>{
    const b=e.target.closest("button");
    if(!b)return;
    if(b.dataset.result)return openResult(b,$("sharedPanel").dataset.tab);
    b.disabled=true;
    $("error").textContent="";
    try{
      const r=data.triggers.rules.find(r=>r.id===b.dataset.rule);
      await api({action:"toggle",id:r.id,enabled:b.dataset.enable==="true",rearm:r.status==="completed"?r.last?.message_id:null});
      await refresh();
    }catch(err){$("error").textContent=err.message}
    finally{b.disabled=false}
  };
  $("sharedPanel").dataset.tab=tab;
  sharedView(tab);
  $("sharedList").returnTo=anchor;
  refresh();
}

// The first visible snapshot is the baseline. Independent keys keep two tabs
// opening different answers from overwriting each other's read marks.
function syncInbox(){
  const next=data.replies;
  $("repliesBtn").hidden=!next;
  if(!next){inbox=null;$("toggle").classList.remove("hasReplies");return}
  if(document.hidden)return;
  if(next.items){
    inbox={...next,key:"kokoro:replies:"+next.scope};
    try{
      if(localStorage.getItem(inbox.key)===null)localStorage.setItem(inbox.key,next.items[0]?.seq||0);
      const baseline=Number(localStorage.getItem(inbox.key)),latest=next.items[0]?.seq||0;
      const agents=new Set(data.agents.map(a=>a.sid));
      for(const k of Object.keys(localStorage)){
        if(!k.startsWith(inbox.key+":"))continue;
        const [sid,seq]=k.slice(inbox.key.length+1).split(":");
        // A stale tab cannot know about Agents created after its snapshot.
        if(seq<=baseline||(!agents.has(sid)&&seq<=latest))localStorage.removeItem(k);
      }
    }catch{inbox.unavailable=true}
  }else{
    if(!$("dialog").open||!$("replyList"))return;
    // Labels follow renames and closure even when the answers haven't changed.
    const labels=JSON.stringify(data.agents.map(a=>[a.sid,a.name,a.closed_at]));
    if(inbox.labels===labels)return;
    inbox.labels=labels;
  }
  renderInbox();
}
const readKey=r=>inbox.key+":"+r.sid+":"+r.seq;
function readReply(){
  const item=inbox?.items.find(r=>r.sid===selected&&r.seq===replyFocus);
  if(!item)return;
  try{
    if(item.seq>Number(localStorage.getItem(inbox.key))){
      localStorage.setItem(readKey(item),"1");
      // Deleting another Agent can bring an answer back into the latest 50.
      // Only 50 newer reads from this same SID rule out its return.
      const prefix=inbox.key+":"+item.sid+":";
      const marks=Object.keys(localStorage).filter(k=>k.startsWith(prefix));
      if(marks.length>50){
        marks.sort((a,b)=>Number(b.slice(prefix.length))-Number(a.slice(prefix.length)));
        for(const k of marks.slice(50))localStorage.removeItem(k);
      }
    }
  }catch{inbox.unavailable=true}
  renderInbox();
}
function renderInbox(){
  if(!inbox||document.hidden)return;
  let unread=new Set();
  try{
    const baseline=localStorage.getItem(inbox.key);
    if(baseline!==null)unread=new Set(inbox.items.filter(r=>r.seq>Number(baseline)&&!localStorage.getItem(readKey(r))));
  }catch{inbox.unavailable=true}
  $("replyCount").hidden=!unread.size;
  $("replyCount").textContent=unread.size;
  $("toggle").classList.toggle("hasReplies",!!unread.size);
  if(!$("dialog").open||!$("replyList"))return;
  $("readAll").hidden=!unread.size;
  $("replyHint").textContent=inbox.unavailable?"浏览器无法保存已读标记":"最近 50 条最终回复 · 在新标签页定位后标为已读";
  const source={user:"回复你",timer:"触发任务",peer:"处理委托",reply:"处理回信"};
  replace("replyList",inbox.items.map(r=>{
    const a=data.agents.find(a=>a.sid===r.sid);
    if(!a)return "";
    const preview=Array.from(r.preview.trim().replace(/\s+/g," "));
    return `<button type="button" data-reply="${r.seq}">
      ${avatar(a.name)}<span><span class="replyHead"><b>${esc(a.name)}</b>
      ${unread.has(r)?'<em>新</em>':""}<time>${stamp(r.finished)}</time></span>
      <small>${source[r.source]}${a.closed_at?" · 已关闭":""}</small>
      <span class="replyText">${esc(preview.slice(0,160).join(""))}${preview.length>160?"…":""}</span></span>
      ${icon("openTab")}</button>`;
  }).join("")||'<p class="hint">还没有最终回复。Agent 完成任务后会出现在这里。</p>');
}
$("repliesBtn").onclick=()=>{
  show("最新回复",'<div class="replyTools"><small id="replyHint"></small><button type="button" id="readAll">全部标为已读</button></div><div id="replyList"></div>',"");
  renderInbox();
  $("replyList").onclick=e=>{
    const seq=Number(e.target.closest("button")?.dataset.reply);
    const item=inbox.items.find(r=>r.seq===seq);
    if(item)openTab(item.sid,seq);
  };
  $("readAll").onclick=()=>{
    try{
      const last=Number(localStorage.getItem(inbox.key));
      if(inbox.items[0].seq>last)localStorage.setItem(inbox.key,inbox.items[0].seq);
    }catch{inbox.unavailable=true}
    renderInbox();
  };
};
window.addEventListener("storage",e=>{
  if(inbox&&(!e.key||e.key.startsWith(inbox.key)))renderInbox();
});

function schedule(fromRules=false){
  const key=crypto.randomUUID();
  const agents=data.agents.filter(a=>!a.closed_at);
  const options=agents.map(a=>`<option value="${a.sid}" ${a.sid===selected?"selected":""}>${esc(a.name)}</option>`).join("");
  show("新建触发器",`<label>触发条件<select name="kind">
    <option value="every">定时消息</option><option value="file">文件出现或更新一次</option>
    <option value="turn.completed">用户任务完成</option><option value="turn.failed">用户任务失败</option>
    <option value="agent.crashed">异常退出时通知</option><option value="restart">异常退出时重启</option></select></label>
    <div id="period"><label>间隔（秒）<input name="seconds" type="number" min="1" max="31536000" value="10" required></label>
    <label>次数<input name="count" type="number" min="1" max="1000" value="5" required></label></div>
    <label>共享 workspace 下的文件<input name="file" placeholder="reports/result.json" required></label>
    <label>监听会话<select name="source">${options}</select></label>
    <label>发送给<select name="sid">${options}</select></label>
    <label>消息<textarea name="text" rows="3" required maxlength="50000"></textarea></label>
    <small id="ruleHint"></small>`,"创建",async v=>{
      const name=sid=>{
        const a=data.agents.find(a=>a.sid===sid&&!a.closed_at);
        if(!a)throw Error("会话已关闭");
        return a.name;
      };
      if(v.kind==="every")await api({action:"timer",sid:v.sid,name:name(v.sid),text:v.text,seconds:+v.seconds,count:+v.count,request_id:key});
      else {
        const restart=v.kind==="restart";
        const when=v.kind==="file"?{file:v.file.trim()}:{event:restart?"agent.crashed":v.kind,agent:name(v.source)};
        const then=restart?{restart:when.agent}:{send:name(v.sid),message:v.text};
        await api({action:"rule",when,then,request_id:key});
      }
      return fromRules||v.kind!=="every";
    });
  const f=$("modal").elements;
  if(!data.rule_editor)f.kind.parentElement.hidden=true;
  f.kind.onchange=()=>{
    const k=f.kind.value,period=k==="every",file=k==="file",restart=k==="restart";
    $("period").hidden=!period;
    for(const [field,visible] of Object.entries({seconds:period,count:period,file,source:!file&&!period,sid:!restart,text:!restart})){
      f[field].disabled=f[field].parentElement.hidden=!visible;
    }
    f.text.placeholder=file?"请检查 $KOKORO_SPACE/workspace/ 中的文件":period?"请报告当前时间":"请查看来源会话的最新记录";
    $("ruleHint").textContent=file?"只响应下一次变化，投递时会自动附上相对路径。":restart?"每分钟最多重启一次，未确认任务不会重发。":k.startsWith("turn.")?"只监听用户直接发起的任务。":"";
  };
  f.kind.onchange();
}
