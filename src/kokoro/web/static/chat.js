"use strict";
(()=>{
  const box=$("chat");
  if(!box)return;
  const drafts=new Map(), receipts={...states,accepted:"已插入",answered:"已回复",unanswered:"未单独回复",removed:"已移除"};
  let rooms=[],room=null,trace=false,timer,generation=0,before=[],loading=false;
  let viewer="user", keepRoom, contacts=false;
  const nickname=sid=>sid==="user"?"主人":data.bySid.get(sid)?.name||"已移除";
  const statusOf=sid=>sid==="user"?"离线":states[data.bySid.get(sid)?.state]||"未知";
  const members=r=>r.members.filter(s=>s!=="user");
  const available=r=>members(r).filter(s=>data.bySid.has(s)&&!data.bySid.get(s).closed_at);
  const other=r=>r.members.find(s=>s!==viewer);
  const title=r=>r.title||nickname(other(r));
  const observing=()=>viewer!=="user";
  const read=fields=>api({...fields,as_sid:observing()?viewer:undefined});
  const clock=ts=>new Date(ts*1000).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false});
  const person=name=>{
    let tone=0;
    for(const c of name)tone=(tone*31+c.codePointAt(0))%6;
    return `<i class="ch-face tone${tone}">${esc(Array.from(name)[0])}</i>`;
  };
  function avatar(r){
    if(!r.title)return person(title(r));
    const tiles=r.members.slice(0,4).map(s=>person(nickname(s)));
    return '<i class="ch-group">'+tiles.join("")+'</i>';
  }
  const empty=t=>`<div class="ch-empty">${esc(t)}</div>`;
  const tell=msg=>{$("chError").textContent=msg||""};
  const run=async fn=>{try{await fn()}catch(e){tell(e.message)}};
  const short=t=>t.length>180?`<details><summary>${esc(t.slice(0,96))}… <b>查看原文</b></summary>${esc(t)}</details>`:esc(t);
  box.innerHTML=`
    <div class="ch-list">
      <div class="ch-line"><strong>聊天</strong><button id="chCreate" title="发起群聊">＋ 建群</button><button data-exit aria-label="关闭聊天">×</button></div>
      <label class="ch-view">视角<select aria-label="聊天视角" id="chWho"></select></label>
      <div class="ch-tabs"><button id="chGroups">群聊</button><button id="chContacts">联系人</button></div>
      <input type="search" id="chFind" aria-label="搜索聊天">
      <div id="chRooms"></div>
    </div>
    <div class="ch-main">
      <div class="ch-line">
        <button id="chBack" aria-label="返回聊天列表">‹</button>
        <button id="chTitle" title="查看成员与公告">KoKoRo</button>
        <button id="chMore" hidden></button><button id="chTrace" hidden>协作记录</button><button data-exit aria-label="关闭聊天窗口">×</button>
      </div>
      <div id="chPresence" hidden></div>
      <div id="chReadOnly" hidden></div>
      <button id="chNotice" hidden></button>
      <div id="chFeed">${empty("从左侧选择 Agent 私聊，或创建一个群")}</div>
      <div id="chWrite" hidden>
        <div id="chPicker" hidden></div>
        <textarea id="chText" rows="2" maxlength="8000" aria-label="聊天消息"></textarea>
        <div class="ch-line"><button id="chAt" title="提及成员">@</button>
          <label><input type="checkbox" id="chUrgent"> 加急</label>
          <small id="chHint"></small><button class="primary" id="chSend">发送</button></div>
      </div>
    </div>
    <div id="chError" role="alert"></div><dialog id="chManage" aria-label="群聊信息"></dialog><dialog id="chChoose" aria-label="选择成员"></dialog>`;
  function sidebar(){
    const q=$("chFind").value.trim().toLowerCase(),match=t=>t.toLowerCase().includes(q);
    $("chGroups").setAttribute("aria-pressed",!contacts);
    $("chContacts").setAttribute("aria-pressed",contacts);
    $("chFind").placeholder=contacts?"搜索联系人":"搜索群名或群成员";
    const listed=new Set();
    const recent=rooms.map(r=>{
      if(contacts===Boolean(r.title))return "";
      if(!r.title)listed.add(other(r));
      if(!match(title(r))&&(!r.title||!r.members.some(s=>match(nickname(s)))))return "";
      return `<button class="ch-row ${r.id===room?.id?"chosen":""}" data-room="${esc(r.id)}">
        ${avatar(r)}<span><b>${esc(title(r))}</b><small>${esc((r.title&&r.author?(r.author==="user"?"主人":r.author)+" · ":"")+(r.preview|| (r.title?r.members.length+" 位成员":"开始私聊")))}</small></span>
        ${r.unread?`<em>${r.unread}</em>`:""}</button>`;
    }).join("");
    const people=!contacts||observing()?"":data.open.filter(a=>!a.patrol_sid&&!listed.has(a.sid)&&match(a.name)).map(a=>
      `<button class="ch-row" data-dm="${esc(a.sid)}">${person(a.name)}<span><b>${esc(a.name)}</b><small>${esc(states[a.state]||"")}</small></span></button>`).join("");
    replace("chRooms",(contacts&&recent?'<div class="ch-label">最近私聊</div>':"")+recent+(people?'<div class="ch-label">联系人</div>'+people:"")||empty(q?"没有匹配的会话":contacts?"暂无私聊":observing()?"还没有加入群聊":"还没有群聊，点上方「＋ 建群」"));
  }
  function bubble(p){
    if(p.kind==="membership")return `<div class="ch-system">${short(p.body)}</div>`;
    const self=p.sid===viewer, a=p.sid==="user"?"主人":p.author;
    const meta=p.targets.map(t=>nickname(t.sid)+" · "+(receipts[t.state]||t.state)).join("　");
    const badge={urgent:"加急",notice:"群公告",announce:"群公告 · 通知全员"}[p.kind];
    return `<div class="ch-post ${self?"mine":""}" data-post="${p.id}">
      <button data-at="${esc(p.sid)}" ${observing()||self||!room.title?"disabled":""} aria-label="提及 ${esc(a)}">${person(a)}</button>
      <div><small title="消息 #${p.id}">${self?"":esc(a)+"　"}${clock(p.ts)}</small>
      <div class="ch-bubble">${badge?`<b>${badge}</b>　`:""}${p.reply?`<button data-ref="${p.reply}">回复 #${p.reply}</button>`:""}${short(p.body)}</div>
      ${meta?`<small>${esc(meta)}</small>`:""}</div></div>`;
  }
  function eventRow(e){
    return `<details class="ch-event" data-refid="${esc(e.id)}"><summary><small>${clock(e.ts)} · ${esc(states[e.state]||e.state)} · ${e.reply_to?"回信":"消息"}</small>
      <b>${esc(e.sender)} → ${esc(e.name)}</b><span>${esc(e.body.slice(0,85))}${e.body.length>85?"…":""}</span></summary>
      ${e.reply_to?`<button data-link="${esc(e.reply_to)}">查看委托 ↑</button>`:""}<div>${esc(e.body)}</div></details>`;
  }
  function paint(result,scroll){
    const feed=$("chFeed"),first=!before.length;
    const near=feed.scrollHeight-feed.scrollTop-feed.clientHeight<45;
    const open=[...feed.querySelectorAll("details[open]")].map(x=>x.dataset.refid||x.closest("[data-post]").dataset.post);
    const rows=trace?result.events:result.posts;
    const html=(before.length||result.more?`<div class="ch-pages">${result.more?'<button id="chOlder">更早消息</button>':""}${first?"":'<button id="chNewer">更新消息</button><button id="chLatest">回到最新</button>'}</div>`:"")+
      (rows.map(trace?eventRow:bubble).join("")||empty(trace?"成员之间还没有正式委托或回信":room.title?"从这里开始讨论，输入 @ 邀请成员回复":"发一条消息开始对话"));
    replace("chFeed",html);
    for(const d of feed.querySelectorAll("details"))if(open.includes(d.dataset.refid||d.closest("[data-post]").dataset.post))d.open=true;
    if(result.more)$("chOlder").onclick=()=>{before.push(rows[0][trace?"seq":"id"]);refreshChat(true)};
    if(scroll||near&&first&&!trace)feed.scrollTop=feed.scrollHeight;
    $("chNotice").hidden=trace||!result.notice;
    $("chNotice").textContent=result.notice?"群公告　"+result.notice:"";
  }
  async function refreshChat(scroll=false){
    clearTimeout(timer);
    if(!box.open||document.hidden)return;
    const gen=++generation;
    try{
      const id=room?.id;
      const [index,detail]=await Promise.all([read({action:"chat-inbox"}),id&&read({
        action:trace?"chat-trace":"chat-inbox",room:id,before:before.at(-1),mark:!trace&&!before.length
      })]);
      if(gen!==generation||!box.open)return;
      rooms=index.rooms;
      if(keepRoom){
        const shared=rooms.find(r=>r.id===keepRoom);
        keepRoom=null;
        if(shared)return select(shared);
      }
      if(id){
        room=rooms.find(r=>r.id===id);
        if(!room)throw Error("房间已不可用");
        $("chTitle").textContent=title(room)+(room.title?" ("+room.members.length+") ›":"");
        $("chPresence").hidden=false;
        replace("chPresence",room.members.map(s=>`<span class="${s==="user"?"offline":data.bySid.get(s)?.state==="running"?"busy":""}">${esc(s===viewer?"我":nickname(s))} · ${esc(statusOf(s))}</span>`).join(""));
        roster();
        if(!observing()&&!trace&&!before.length)room.unread=0;
        paint(detail,scroll);
      }
      for(const el of $("chChoose").querySelectorAll("[data-state]"))el.textContent=statusOf(el.dataset.state);
      sidebar();
    }catch(e){if(gen===generation)tell(e.message)}
    finally{if(box.open&&gen===generation)timer=setTimeout(refreshChat,3000)}
  }
  function setup(){
    $("chTrace").hidden=observing()||!room.title;
    $("chTrace").textContent=trace?"返回聊天":"协作记录";
    $("chWrite").hidden=trace||observing();
    $("chAt").hidden=!room.title;
    $("chText").placeholder=room.title?"输入消息，@ 成员请他回复":"输入消息…";
    $("chHint").textContent=room.title?"只唤醒 @ 的成员":"Enter 发送";
    $("chTitle").disabled=!room.title||trace;
    $("chMore").hidden=trace||(!room.title&&observing());
    $("chMore").textContent=room.title?"•••":"＋ 建群";
    $("chMore").setAttribute("aria-label",room.title?"群聊信息":"和该联系人建群");
    $("chPresence").hidden=$("chNotice").hidden=$("chPicker").hidden=true;
    replace("chFeed","");
    before=[];tell("");
  }
  function select(r){
    if(contacts===Boolean(r.title))$("chFind").value="";
    contacts=!r.title;
    room=r;keepRoom=null;trace=false;box.classList.add("ch-selected");setup();
    const draft=!observing()&&drafts.get(r.id);
    $("chText").value=draft?.text||"";$("chUrgent").checked=!!draft?.urgent;
    $("chTitle").textContent=title(r);sidebar();refreshChat(true);
  }
  function compose(){
    if(!room)return;
    const text=$("chText").value,urgent=$("chUrgent").checked;
    drafts.set(room.id,{text,urgent,key:crypto.randomUUID()});
    const input=$("chText"),hit=input.value.slice(0,input.selectionStart).match(/(?:^|\s)@([\p{L}\p{N}_.-]*)$/u);
    $("chPicker").hidden=!room.title||!hit;
    if(room.title&&hit){
      const options=available(room).filter(s=>nickname(s).toLowerCase().includes(hit[1].toLowerCase()));
      $("chPicker").innerHTML=(!hit[1]?'<button data-at="all">@所有人</button>':"")+options.map(s=>`<button data-at="${esc(s)}">${person(nickname(s))}${esc(nickname(s))}</button>`).join("")||empty("没有匹配的成员");
    }
  }
  function mention(name){
    const el=$("chText"),prefix=el.value.slice(0,el.selectionStart);
    const at=prefix.match(/(?:^|\s)(@[\p{L}\p{N}_.-]*)$/u);
    el.setRangeText((at||!prefix||/\s$/.test(prefix)?"":" ")+"@"+(name?name+" ":""),el.selectionStart-(at?.[1].length||0),el.selectionEnd,"end");
    el.focus();compose();
  }
  const closeButton='<button type="button" data-hide aria-label="关闭">×</button>';
  function choose(mode,initial=[]){
    const panel=$("chChoose"),create=mode==="create",remove=mode==="remove";
    const id=create?null:room.id,selected=new Set(initial);
    const options=remove?members(room):data.open.filter(a=>!a.patrol_sid).map(a=>a.sid);
    const label=create?"发起群聊":remove?"移出成员":"添加成员";
    panel.innerHTML=`<form>
      <div class="ch-line"><strong>${label}</strong>${closeButton}</div>
      ${create?'<input name="title" maxlength="48" placeholder="群名称（选填，默认使用成员名）" aria-label="群名称">':""}
      <input type="search" id="chSearch" placeholder="搜索 Agent 名称" aria-label="搜索 Agent 名称" autofocus>
      <div id="chChips"></div>
      <div class="ch-line"><small id="chTotal"></small><button type="button" id="chBatch">全选结果</button></div>
      <div class="ch-members" id="chOptions"></div>
      <small>${create?"你自动加入群聊，始终显示离线。":remove?"移出后无法再访问本群，已有发言保留。":"新成员能看当前公告和加入后的消息。"}</small>
      <div role="alert"></div>
      <div class="ch-line"><button type="button" id="chClear">清空已选</button>
      <button class="primary ${remove?"danger":""}"></button></div>
    </form>`;
    const form=panel.querySelector("form"),submit=form.querySelector(".primary"),search=$("chSearch");
    function draw(){
      const query=search.value.trim().toLowerCase();
      const matches=options.filter(s=>nickname(s).toLowerCase().includes(query));
      const existing=new Set(mode==="add"?room.members:[]);
      const available=matches.filter(s=>!existing.has(s));
      $("chTotal").textContent=`${matches.length} 位联系人`;
      const all=available.every(s=>selected.has(s));
      $("chBatch").hidden=remove||!available.length;
      $("chBatch").textContent=all?"取消全选":query?"全选结果":"全选";
      $("chBatch").onclick=()=>{
        for(const s of available)all?selected.delete(s):selected.add(s);
        draw();
      };
      $("chChips").innerHTML=[...selected].map(s=>`<button type="button" data-drop="${esc(s)}" aria-label="取消选择 ${esc(nickname(s))}">${esc(nickname(s))} ×</button>`).join("");
      $("chOptions").innerHTML=matches.map(s=>`<label>
        <input type="checkbox" value="${esc(s)}" ${existing.has(s)?"disabled checked":selected.has(s)?"checked":""}>
        ${person(nickname(s))}<span>${esc(nickname(s))}</span>
        ${existing.has(s)?"<small>已在群内</small>":`<small data-state="${esc(s)}">${esc(statusOf(s))}</small>`}
      </label>`).join("")||empty("没有匹配的联系人");
      $("chClear").disabled=!selected.size;
      submit.disabled=!selected.size;
      submit.textContent=`${create?"创建群聊":remove?"移出":"添加"}（${selected.size}）`;
    }
    $("chClear").onclick=()=>{selected.clear();draw()};
    $("chOptions").onchange=e=>{
      const el=e.target;
      el.checked?selected.add(el.value):selected.delete(el.value);
      draw();
      [...$("chOptions").querySelectorAll("input")].find(x=>x.value===el.value)?.focus({preventScroll:true});
      $("chChips").scrollTop=$("chChips").scrollHeight;
    };
    $("chChips").onclick=e=>{
      const sid=e.target.closest("button")?.dataset.drop;
      if(sid){selected.delete(sid);draw()}
    };
    search.oninput=()=>{draw();$("chOptions").scrollTop=0};
    search.onkeydown=e=>{
      if(e.key==="Enter"&&!e.isComposing){
        e.preventDefault();
        const hits=$("chOptions").querySelectorAll("input:enabled");
        if(hits.length===1)hits[0].click();
      }
    };
    form.onsubmit=async e=>{
      e.preventDefault();
      if(!selected.size||submit.disabled)return;
      submit.disabled=true;form.inert=true;
      try{
        const res=await api({action:"chat-"+mode,room:id,members:[...selected],title:form.elements.title?.value.trim()});
        panel.close();
        if(create){
          rooms=(await read({action:"chat-inbox"})).rooms;
          $("chFind").value="";
          select(rooms.find(r=>r.id===res.room));
        }else await refreshChat();
      }catch(err){
        if(panel.open)form.querySelector('[role="alert"]').textContent=err.message;
        else tell(err.message);
      }finally{submit.disabled=false;form.inert=false}
    };
    draw();panel.showModal();
  }
  function roster(){
    if(!$("chManage").open)return;
    const q=$("chLookup").value.trim().toLowerCase();
    const matches=room.members.filter(s=>nickname(s).toLowerCase().includes(q));
    $("chCount").textContent=`群成员（${room.members.length}）`;
    replace("chRoster",matches.map(s=>`<div>${person(nickname(s))}<span>${esc(nickname(s))}</span><small>${esc(statusOf(s))}</small></div>`).join("")||empty("没有匹配的群成员"));
  }
  function manage(){
    if(!room?.title||trace)return;
    const panel=$("chManage"),id=room.id,readonly=observing();
    panel.innerHTML=`<form>
      <div class="ch-line"><strong>群聊信息</strong>${closeButton}</div>
      ${readonly?"":'<div class="ch-line"><input name="title" maxlength="48" aria-label="群名称"><button type="button" id="chRename">改群名</button></div>'}
      <div class="ch-line"><b id="chCount"></b>${readonly?"":'<button type="button" id="chAdd">＋ 添加</button><button type="button" id="chRemove">− 移出</button>'}</div>
      <input id="chLookup" type="search" placeholder="搜索群成员" aria-label="搜索群成员">
      <div id="chRoster" class="ch-members"></div>
      <strong>群公告</strong>
      ${readonly?'<p id="chPinned"></p>':'<textarea name="notice" required maxlength="1000" placeholder="写下本组目标或约定"></textarea><label><input type="checkbox" name="notify"> 通知全员，逐一唤醒</label><button class="primary">发布公告</button>'}
      <div role="alert"></div></form>`;
    panel.showModal();roster();
    $("chLookup").oninput=roster;
    const pinned=$("chNotice").textContent.slice(4);
    if(readonly){$("chPinned").textContent=pinned||"暂无公告";return}
    const form=panel.querySelector("form"),key=crypto.randomUUID();
    form.elements.notice.value=pinned;
    form.elements.title.value=room.title;
    $("chAdd").onclick=()=>choose("add");
    $("chRemove").onclick=()=>choose("remove");
    const save=async(btn,input)=>{
      btn.disabled=true;
      try{await api({room:id,...input});panel.close();await refreshChat()}
      catch(err){form.querySelector('[role="alert"]').textContent=err.message}
      finally{btn.disabled=false}
    };
    $("chRename").onclick=()=>save($("chRename"),{action:"chat-rename",title:form.elements.title.value});
    form.elements.title.onkeydown=e=>{
      if(e.key==="Enter"&&!e.isComposing){e.preventDefault();$("chRename").click()}
    };
    form.onsubmit=e=>{
      e.preventDefault();
      const notify=form.elements.notify.checked;
      save(form.querySelector(".primary"),{action:"chat-send",kind:notify?"announce":"notice",text:form.elements.notice.value,
        targets:notify?available(room).sort():[],request_id:key});
    };
  }

  async function send(){
    const draft=drafts.get(room.id),id=room.id;
    if(observing()||!draft?.text.trim()||loading)return;
    const requested=new Set([...draft.text.matchAll(/(?:^|[^\p{L}\p{N}_@])@([\p{L}\p{N}_.-]+)/gu)].map(m=>m[1]));
    const targets=available(room).filter(s=>!room.title||requested.has("所有人")||requested.has(nickname(s))).sort();
    loading=$("chSend").disabled=true;tell("");
    try{
      await api({action:"chat-send",room:id,text:draft.text,kind:draft.urgent?"urgent":"normal",targets,request_id:draft.key});
      if(drafts.get(id)===draft){
        drafts.delete(id);
        if(room?.id===id){$("chText").value="";$("chUrgent").checked=false;$("chPicker").hidden=true}
      }
      if(room?.id===id){before=[];refreshChat(true)}
    }finally{loading=$("chSend").disabled=false}
  }
  box.onclick=e=>run(async()=>{
    const btn=e.target.closest("button");
    if(!btn)return;
    const d=btn.dataset;
    if("exit" in d)return box.close();
    if("hide" in d)return btn.closest("dialog").close();
    if(d.room)return select(rooms.find(r=>r.id===d.room));
    if(d.dm){
      as("user");
      const gen=generation;
      const res=await api({action:"chat-dm",sid:d.dm});
      if(generation!==gen||!box.open)return;
      const index=await api({action:"chat-inbox"});
      if(generation!==gen||!box.open)return;
      rooms=index.rooms;
      return select(rooms.find(r=>r.id===res.room));
    }
    if(d.at)return mention(d.at==="all"?"所有人":nickname(d.at));
    if(d.ref||d.link){
      const row=$("chFeed").querySelector(d.ref?`[data-post="${CSS.escape(d.ref)}"]`:`[data-refid="${CSS.escape(d.link)}"]`);
      if(!row)return tell("原消息不在本页，请翻页查看");
      row.open=true;row.scrollIntoView({block:"center"});row.animate([{opacity:.3},{opacity:1}],400);
    }
    switch(btn.id){
      case "chAt":return mention("");
      case "chSend":return send();
      case "chBack":as(viewer);return refreshChat();
      case "chTrace":trace=!trace;setup();return refreshChat(true);
      case "chNewer":before.pop();return refreshChat(true);
      case "chLatest":before=[];return refreshChat(true);
      case "chGroups":case "chContacts":
        if(contacts===(btn.id==="chContacts"))return;
        contacts=!contacts;as(viewer);return refreshChat();
      case "chCreate":return choose("create");
      case "chMore":return room.title?manage():choose("create",[other(room)]);
      case "chTitle":case "chNotice":return manage();
    }
  });
  $("chText").oninput=compose;
  $("chUrgent").onchange=compose;
  $("chText").onkeydown=e=>{
    if(e.isComposing)return;
    if(e.key==="Escape"&&!$("chPicker").hidden){e.preventDefault();$("chPicker").hidden=true}
    if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();run(send)}
  };
  $("chFind").oninput=sidebar;
  function as(sid){
    clearTimeout(timer);generation++;keepRoom=null;viewer=sid;room=null;rooms=[];trace=false;before=[];
    $("chWho").value=sid;$("chFind").value="";
    box.classList.remove("ch-selected");
    $("chTitle").disabled=true;
    $("chTitle").textContent=observing()?nickname(sid)+" 的聊天":"KoKoRo";
    $("chCreate").hidden=observing();
    $("chReadOnly").hidden=!observing();
    $("chReadOnly").textContent="正在查看 "+nickname(sid)+" 的收件箱 · 只读";
    $("chMore").hidden=$("chPresence").hidden=$("chTrace").hidden=$("chWrite").hidden=$("chNotice").hidden=true;
    $("chText").value="";
    replace("chFeed",empty(contacts?"选择联系人，开始私聊":observing()?"只显示这位成员加入的群":"选择一个群或发起群聊"));
    tell("");sidebar();
  }
  $("chWho").onchange=e=>{
    const prev=room?.id;as(e.target.value);
    keepRoom=prev;
    refreshChat();
  };
  $("chatBtn").onclick=()=>{
    if(!data)return;
    $("chWho").innerHTML='<option value="user">我 · 离线</option>'+data.agents.filter(a=>!a.patrol_sid).map(a=>`<option value="${esc(a.sid)}">${esc(a.name)}</option>`).join("");
    contacts=false;
    if(observing()||!room?.title)as("user");
    $("chWho").value=viewer;
    box.showModal();sidebar();refreshChat();
  };
  box.onclose=()=>{clearTimeout(timer);generation++};
  document.addEventListener("visibilitychange",()=>{if(box.open)refreshChat()});
})();
