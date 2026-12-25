"use strict";
// One-shot views. Reading a card never acknowledges its room or moves the catch-up cursor.
function openChatFocus({viewer,selected,rooms,title,nickname,stamp,receipts,read,message,closeButton,enter}){
  const panel=$("chFocus"), observer=viewer!=="user";
  const names={inbox:"收件箱",catchup:"补看",topics:"话题",search:"搜索"};
  const categories={todo:"待处理",waiting:"我在等",updates:"新进展",other:"其他"};
  const options=rooms.map(r=>`<option value="${esc(r.id)}">${esc(title(r))}</option>`).join("");
  const people=new Set(rooms.flatMap(r=>r.members).map(nickname));
  panel.innerHTML=`
    <div class="ch-line"><strong>${observer?esc(nickname(viewer))+" · 只读":"我的聊天"}</strong>
      <button id="cfReload" aria-label="刷新收件箱">${icon("refreshIcon")}</button>${closeButton}</div>
    <div id="cfControls">
      <select id="cfRoom" aria-label="聊天范围"><option value="">全部聊天</option>${options}</select>
      <div class="ch-tabs">${Object.entries(names).map(([key,name])=>`<button data-mode="${key}">${name}</button>`).join("")}</div>
      <form id="cfSearch" hidden>
        <input id="cfQuery" type="search" placeholder="搜索原文" aria-label="搜索原文" maxlength="500" autocomplete="off">
        <input id="cfAuthor" list="cfPeople" placeholder="发言人" aria-label="发言时名称" maxlength="32" autocomplete="off">
        <datalist id="cfPeople">${[...people].map(name=>`<option value="${esc(name)}"></option>`).join("")}</datalist>
        <button aria-label="执行搜索">${icon("searchIcon")}</button>
        <label><input type="checkbox" id="cfMine">只看发给我的</label>
        <input id="cfSince" type="number" min="0" max="9007199254740991" placeholder="从编号之后" aria-label="从消息编号之后">
      </form>
      <select id="cfResolved" aria-label="话题状态" hidden>
        <option value="">全部话题</option><option value="open">未解决</option><option value="closed">已解决</option>
      </select>
      <div id="cfSummary"></div>
      <button id="cfGoal" hidden></button>
    </div>
    <div class="ch-line" id="cfThread" hidden>
      <button id="cfBack">返回列表</button><strong>话题原文</strong><button id="cfEnter">打开聊天</button>
    </div>
    <div id="cfInfo" class="ch-line"></div>
    <div id="cfStatusText" role="status"></div>
    <div id="cfItems" tabindex="0"></div>`;
  const area=$("cfItems"),scope=$("cfRoom"),status=$("cfStatusText");
  const valid=()=>panel.open&&area.isConnected;
  const byRoom=new Map(rooms.map(r=>[r.id,r]));
  let mode=selected?"catchup":"inbox", category="", search={}, thread, detail, through, last, serial=0;
  let items=new Map(),saved,goal;
  scope.value=selected||"";
  // A removed/rejoined observer must not retain results outside the new window.
  panel.sync=next=>{
    const windows=new Map(next.map(r=>[r.id,r.joined_after]));
    if(rooms.some(r=>!windows.has(r.id)||windows.get(r.id)!==r.joined_after))panel.close();
  };
  panel.onclose=()=>{
    if(panel.open)return;
    panel.replaceChildren();
    panel.sync=panel.onclick=panel.oncancel=panel.onkeydown=panel.onclose=null;
  };
  function query(){
    if(thread)return {mode:"thread",room:thread.room,post:thread.id};
    const fields={mode,room:scope.value||undefined};
    if(mode==="catchup")fields.include_other=true;
    if(mode==="search")Object.assign(fields,search);
    else if(mode==="topics"){
      const resolved=$("cfResolved").value;
      if(resolved)fields.resolved=resolved==="closed";
    }else if(category)fields.category=category;
    return fields;
  }
  function select(next){
    mode=next;
    category="";
    for(const b of panel.querySelectorAll("[data-mode]"))b.ariaPressed=String(b.dataset.mode===mode);
    const single=mode==="catchup"||mode==="topics";
    scope.options[0].disabled=single;
    if(single&&!scope.value&&rooms.length)scope.value=selected||rooms[0].id;
    $("cfSearch").hidden=mode!=="search";
    $("cfResolved").hidden=mode!=="topics";
    load();
  }
  const roomName=p=>byRoom.has(p.room)?title(byRoom.get(p.room)):p.title||"私聊";
  function heading(result){
    const counts=result.counts;
    const summary=$("cfSummary"),info=$("cfInfo");
    if(thread){
      detail=result.items[0];
      info.innerHTML=detail?`<small>${esc(roomName(detail))} · #${detail.root} · ${detail.resolved?"已解决":"未解决"} · 最新在前</small>${observer?"":`<button id="cfResolve">${detail.resolved?"重开话题":"标为已解决"}</button>`}`:"";
      return;
    }
    through=result.through;
    goal=mode==="catchup"&&result.goal;
    if(goal){
      $("cfGoal").innerHTML=`<b>${["announce","notice"].includes(goal.kind)?"群公告":"目标"} #${goal.id}${goal.change?" · 后续变化 #"+goal.change:""}</b>
        <span>${esc(goal.body)}</span>`;
      $("cfGoal").hidden=false;
    }
    const grouped=mode==="inbox"||mode==="catchup";
    summary.innerHTML=grouped?Object.entries(categories).map(([id,name])=>
      `<button data-cat="${id}" aria-pressed="${category===id}">${name}<b>${counts[id]}</b></button>`).join(""):"";
    const label=mode==="catchup"?"自上次补看以来":mode==="inbox"?"未读与待处理分别计算":
      mode==="topics"?"引用与回复归入同一话题":"按原文或发言时名称查找";
    info.innerHTML=`<small>${grouped?result.unread+" 条未读 · ":""}${label}</small>`+
      (mode==="inbox"&&!category&&counts.other?`<button data-cat="other">另有 ${counts.other} 条其他消息</button>`:"")+
      (mode==="catchup"&&through&&!observer&&(counts.updates||counts.other)?`<button id="cfCaught" title="推进整个聊天的补看位置，保留未读和待处理">全部补看到 #${through}</button>`:"");
  }
  function card(p){
    const state=receipts[p.state]||p.state;
    const fields=[!scope.value&&!thread&&roomName(p),p.sid==="user"?"主人":p.author,stamp(p.ts),"#"+p.id,
      !thread&&mode==="topics"?(p.resolved?"已解决":"未解决"):categories[p.category],
      state,p.change&&"后续变化 #"+p.change,p.kind==="urgent"&&"加急",!thread&&p.count>1&&p.count+" 条"].filter(Boolean);
    const head=`<small>${fields.map(esc).join(" · ")}</small>`;
    if(thread)return `<div class="cf-row ${p.id===thread.id?"cf-target":""}">${head}<div class="cf-text">${esc(p.body)}</div>
      ${observer?"":`<button data-respond="${p.id}">引用回复</button>`}</div>`;
    const subject=mode==="topics"&&p.root!==p.id?`<b>${esc(p.subject)}</b>`:"";
    return `<div class="cf-row"><button data-open="${p.id}">${head}${subject}<span>${esc(p.body)}</span></button>
      ${!observer&&p.category==="todo"?`<button data-done="${p.id}" title="移出我的待处理，保留原消息">略过</button>`:""}</div>`;
  }
  async function load(before){
    const ticket=++serial,active=()=>valid()&&ticket===serial;
    if(!before){
      items=new Map();
      area.replaceChildren();
      $("cfInfo").replaceChildren();
      if(!thread){$("cfSummary").replaceChildren();$("cfGoal").hidden=true}
    }
    status.textContent="正在读取…";
    if(!rooms.length){status.textContent="还没有加入聊天";return}
    const args=query();
    try{
      const result=await read({action:"chat-focus",...args,before});
      if(!active())return;
      if(!before){
        heading(result);
        // The selected hit may be much older than the first page of this thread.
        if(thread&&result.more&&!result.items.some(p=>p.id===thread.id)){
          const original=await read({action:"chat-inbox",room:thread.room,before:thread.id+1,mark:false});
          if(!active())return;
          const p=original.posts.find(p=>p.id===thread.id);
          if(p){items.set(p.id,p);area.innerHTML=card(p)}
        }
      }
      const fresh=result.items.filter(p=>!items.has(p.id));
      for(const p of fresh)items.set(p.id,p);
      last=result.items.at(-1);
      $("cfMore")?.remove();
      area.insertAdjacentHTML("beforeend",fresh.map(card).join("")+
        (result.more&&last?'<button id="cfMore">查看更多</button>':""));
      status.textContent=items.size?"":!thread&&!category&&result.counts?.other&&["catchup","inbox"].includes(mode)?
        "暂无重点，点「其他」查看安静记录。":"暂无匹配消息";
      if(!before){
        area.scrollTop=0;
        area.querySelector(".cf-target")?.scrollIntoView({block:"nearest"});
      }
    }catch(e){
      if(active())status.textContent=message(e)+" · 请刷新重试";
    }
  }
  function open(p){
    saved={items,last,top:area.scrollTop,rows:Array.from(area.childNodes),info:Array.from($("cfInfo").childNodes)};
    thread=p;
    $("cfControls").hidden=true;
    $("cfThread").hidden=false;
    $("cfBack").focus();
    load();
  }
  function back(){
    ++serial;
    const id=thread.id;
    thread=null;
    $("cfControls").hidden=false;
    $("cfThread").hidden=true;
    if(!saved)return load();
    ({items,last}=saved);
    $("cfInfo").replaceChildren(...saved.info);
    area.replaceChildren(...saved.rows);
    area.scrollTop=saved.top;
    area.querySelector(`[data-open="${id}"]`)?.focus({preventScroll:true});
    saved=null;
    status.textContent="";
  }
  async function change(button,args){
    if(observer||button.disabled)return;
    button.disabled=true;
    const ticket=++serial;
    try{
      await api(args);
      if(valid()&&ticket===serial){
        saved=null;
        await load();
      }
    }catch(e){
      if(valid()&&ticket===serial){
        status.textContent=message(e)+" · 请刷新核对";
        button.disabled=false;
      }
    }
  }
  panel.onclick=e=>{
    const b=e.target.closest("button");
    if(!b||b.disabled)return;
    const d=b.dataset;
    if(d.mode)return select(d.mode);
    if(d.cat){category=category===d.cat?"":d.cat;return load()}
    if(d.open)return open(items.get(+d.open));
    if(d.done)return change(b,{action:"chat-done",room:items.get(+d.done).room,post:+d.done});
    if(d.respond||b.id==="cfEnter"){
      panel.close();
      return enter(thread.room,d.respond&&!observer?items.get(+d.respond):null);
    }
    if(b.id==="cfReload"){saved=null;return load()}
    if(b.id==="cfGoal")return open(goal);
    if(b.id==="cfBack")return back();
    if(b.id==="cfMore")return load(last.id);
    if(b.id==="cfCaught")return change(b,{action:"chat-caught",room:scope.value,through});
    if(b.id==="cfResolve")return change(b,{action:"chat-topic",room:thread.room,post:thread.id,
      resolved:!detail.resolved,through:detail.latest});
  };
  panel.oncancel=e=>{if(thread){e.preventDefault();back()}};
  panel.onkeydown=e=>{
    if(thread&&e.key==="Escape"&&!e.isComposing){
      e.preventDefault();e.stopPropagation();if(!e.repeat)back();
    }
  };
  scope.onchange=()=>select(mode);
  $("cfResolved").onchange=()=>load();
  $("cfSearch").onsubmit=e=>{
    e.preventDefault();
    const author=$("cfAuthor").value.trim();
    search={q:$("cfQuery").value.trim()||undefined,author:author==="主人"?"user":author||undefined,
      since:$("cfSince").value?$("cfSince").valueAsNumber:undefined,mine:$("cfMine").checked};
    load();
  };
  panel.showModal();
  select(selected?"catchup":"inbox");
}
