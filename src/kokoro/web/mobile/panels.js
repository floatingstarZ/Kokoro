"use strict";
window.mobilePanels=(()=>{
  const esc=value=>window.mobileUI.esc(value);
  const status=state=>window.mobileUI.status(state);
  const role=a=>window.mobileUI.role(a);
  const parent=a=>window.mobileUI.parent(a);
  const avatar=a=>window.mobileUI.av(a);
  const active=a=>a.state==="running"||a.state==="waiting"||a.state==="queued";
  const recent=(a,b)=>Number(active(b))-Number(active(a))||(b.updated||0)-(a.updated||0);
  function group(agents,sid){
    const source=parent(agents.find(a=>a.sid===sid)||{});
    const members=agents.filter(a=>parent(a)===sid).sort(recent);
    const leader=agents.find(a=>a.sid===source);
    return leader?[leader,...members]:members;
  }
  let watch,focus,goal,selected;
  function request(tab,agents,sid){
    if(sid!==selected){selected=sid;focus=goal=null}
    if(tab===1){
      if(!watch)watch=[...new Set([sid,...group(agents,sid).map(a=>a.sid),...agents.slice().sort(recent).map(a=>a.sid)])].slice(0,4);
      watch=watch.filter(id=>agents.some(a=>a.sid===id));
      return {watch};
    }
    if(tab===2)return {panel:"network"};
    if(tab===3){
      const goals=agents.filter(a=>a.goal),source=parent(agents.find(a=>a.sid===sid)||{});
      goal=goals.find(a=>a.sid===goal)?.sid||goals.find(a=>a.sid===sid)?.sid||
        goals.find(a=>a.sid===source)?.sid||goals.sort(recent)[0]?.sid;
      if(goal)return {sid:goal};
    }
    return {};
  }
  function picker(agents,id,label){
    return `<label class="mpPicker">${label}<select aria-label="${label}">${agents.map(a=>
      `<option value="${esc(a.sid)}" ${a.sid===id?"selected":""}>${esc(a.name)}</option>`).join("")}</select></label>`;
  }
  const jump=a=>`data-jump="${esc(a.sid)}"`;
  function watchCard(a,m){
    const text=m===null?"还没有独立消息":!m?"等待读取…":m.output||m.activity||status(m.state);
    return `<button class="card" ${jump(a)}>
      <span class="cardTop">${avatar(a)}<b>${esc(a.name)}</b><small>${status(a.state)} ›</small></span>
      ${m?.body?`<span class="mpText lav">${esc(m.body)}</span>`:""}
      <span class="mpText">${esc(text)}</span></button>`;
  }
  function watchView(root,state,agents,refresh){
    const picker=root.firstElementChild;
    const open=picker.querySelector("details")?.open;
    update(picker,`<details class="mpChoose"><summary>选择会话</summary>
      <input type="search" placeholder="搜索会话" aria-label="搜索会话">
      <div>${agents.map(a=>`<label><input type="checkbox" value="${esc(a.sid)}">${esc(a.name)}</label>`).join("")}</div></details>`);
    const options=picker.querySelector("details"),filter=options.querySelector("input");
    if(open)options.open=true;
    filter.oninput=()=>{
      const q=filter.value.trim().toLowerCase();
      for(const label of options.querySelectorAll("label"))label.hidden=!label.textContent.toLowerCase().includes(q);
    };
    function sync(){
      options.querySelector("summary").textContent="选择会话　"+watch.length+" / 4";
      for(const entry of options.querySelectorAll("[type=checkbox]")){
        entry.checked=watch.includes(entry.value);
        entry.disabled=!entry.checked&&watch.length>=4;
      }
    }
    sync();
    options.onchange=e=>{
      const input=e.target;
      if(input.type!=="checkbox")return;
      watch=input.checked?[...watch,input.value]:watch.filter(id=>id!==input.value);
      sync();
      refresh();
    };
    return watch.map(id=>agents.find(a=>a.sid===id)).filter(Boolean).map(a=>watchCard(a,state.watch?.[a.sid])).join("")||
      '<p class="muted">展开「选择会话」，最多同时看四位 Agent。</p>';
  }
  function mapView(root,state,agents){
    const byId=new Map(agents.map(a=>[a.sid,a]));
    const flow=state.flow||[];
    const connected=new Set(agents.filter(a=>byId.has(parent(a))).map(parent));
    const current=byId.get(selected);
    const related=connected.has(selected)||byId.has(parent(current||{}));
    const here=byId.get(focus)||(related?current:agents.filter(a=>connected.has(a.sid)).sort(recent)[0])||current||agents[0];
    if(!here)return '<p class="muted">暂无会话</p>';
    focus=here.sid;
    update(root.firstElementChild,picker(agents,focus,"聚焦"));
    const up=byId.get(parent(here)),children=agents.filter(a=>parent(a)===focus).sort(recent);
    const nodes=[[here,50,50]];
    if(up)nodes.push([up,50,16]);
    children.slice(0,3).forEach((a,i)=>nodes.push([a,50+(i-(Math.min(3,children.length)-1)/2)*33,83]));
    const chart=nodes.map(([a,x,y])=>`<button ${jump(a)} class="node ${active(a)?"live":""}" style="left:${x}%;top:${y}%" aria-label="${esc(a.name)}">${avatar(a)}<span>${esc(a.name)}</span></button>`).join("");
    const edges=nodes.slice(1).map(([a,x,y])=>{
      const end=`${x*3} ${y*3}`,line=`Q150 ${(150+y*3)/2}`,path=`M150 150 ${line} ${end}`;
      const pending=flow.find(m=>["running","queued","sending"].includes(m.state)&&
        (m.sender_sid===a.sid&&m.target_sid===focus||m.target_sid===a.sid&&m.sender_sid===focus));
      const direction=pending?.sender_sid===a.sid?`M${end} ${line} 150 150`:path;
      return `<path d="${path}" fill="none" stroke="${a===up?"#d487ad":"#68c5ae"}" stroke-width="1.5"/>
        ${pending?`<circle r="3" fill="#a9ffdc"><animateMotion dur="3s" repeatCount="indefinite" path="${direction}"/></circle>`:""}`;
    }).join("");
    const events=flow.filter(m=>m.sender_sid===focus||m.target_sid===focus).slice(0,8);
    return `<small>上方为来源，下方为子会话。点头像进入对话。</small>
      <div class="map"><svg viewBox="0 0 300 300" preserveAspectRatio="none">${edges}</svg>${chart}</div>
      ${children.length?`<details class="mpChoose"><summary>全部子会话 · ${children.length}</summary>${children.map(a=>`<button class="option" ${jump(a)}>${esc(a.name)}<small>${role(a)}</small></button>`).join("")}</details>`:""}
      <h3>消息动态</h3>${events.map(m=>`<div class="card"><div class="cardTop"><b>${esc(m.sender)} → ${esc(m.name)}</b><small>${status(m.state)}</small></div>
      <div class="muted">${esc(m.preview)}</div></div>`).join("")||'<small>近期没有相关委托与回信</small>'}`;
  }
  function goalView(root,state,agents){
    const goals=agents.filter(a=>a.goal),a=goals.find(a=>a.sid===goal);
    update(root.firstElementChild,a?picker(goals,goal,"负责人"):"");
    if(!a)return '<p class="muted">当前没有开放的 Goal。请先从电脑端创建 Goal 分身。</p>';
    const g=state.goal,s=a.goal;
    if(!g||!Number.isInteger(s.count)||s.count<1||s.count>100||g.count!==s.count||s.incomplete||!Array.isArray(g.accepted)||g.accepted.length!==s.done||s.done>s.count||
       g.accepted.some(m=>!m?.title||!m.evidence||!m.id)||state.selected&&state.selected!==a.name)
      return '<p class="muted">验收信息不完整，等待刷新。</p>';
    const done=s.done===s.count;
    return `<div class="card"><small class="lav">${done?"已达成":s.paused?"已暂停":"推进中"}</small>
      <h3>${esc(g.objective)}</h3>${g.focus?`<div class="muted">重点 · ${esc(g.focus)}</div>`:""}
      <p>已验收 ${s.done} / ${s.count}</p><progress value="${s.done}" max="${s.count}"></progress></div>
      <div class="line">${done||state.writable===false?"":`<button class="action" data-toggle="${s.paused?"resume":"pause"}" data-sid="${esc(a.sid)}">${s.paused?"恢复":"暂停"}派工</button>`}
      <button class="action" ${jump(a)}>和${esc(a.name)}聊聊</button></div>
      <h3>验收依据</h3>${g.accepted.map(m=>`<div class="card"><b>${esc(m.title)}</b><p>${esc(m.evidence)}</p></div>`).join("")||"<small>尚无已验收成果</small>"}`;
  }
  function update(node,html){
    if(node.lastHTML!==html){node.innerHTML=html;node.lastHTML=html}
  }
  function render(tab,state,{select,refresh,api}){
    const main=document.getElementById("main"),agents=state.agents;
    if(!main.querySelector("#mp"+tab)){
      main.innerHTML=`<section class="mp" id="mp${tab}"><div></div><div></div></section>`;
      main.scrollTop=0;
    }
    const root=main.firstElementChild;
    root.onchange=e=>{
      if(e.target.tagName!=="SELECT")return;
      if(tab===2)focus=e.target.value;
      if(tab===3)goal=e.target.value;
      root.lastElementChild.textContent="正在读取…";
      root.lastElementChild.lastHTML=null;
      refresh();
    };
    root.onclick=async e=>{
      const btn=e.target.closest("button");
      if(!btn)return;
      if(btn.dataset.jump)return select(btn.dataset.jump);
      if(!btn.dataset.toggle||btn.disabled)return;
      const a=agents.find(a=>a.sid===btn.dataset.sid);
      const hint=btn.dataset.toggle==="pause"?"已派任务会继续执行。":"会向负责人发送一条继续推进的消息。";
      if(!a||!confirm(`确定${btn.textContent}「${a.name}」？\n${hint}`))return;
      btn.disabled=true;
      try{await api({action:"goal-"+btn.dataset.toggle,sid:a.sid})}
      catch(err){alert(err.message)}
      finally{btn.disabled=false;refresh()}
    };
    const html=[null,watchView,mapView,goalView][tab](root,state,agents,refresh);
    const body=root.lastElementChild;
    const opened=body.querySelector("details")?.open;
    update(body,html);
    if(opened&&body.querySelector("details"))body.querySelector("details").open=true;
  }
  return {request,render};
})();
