"use strict";
(()=>{
  const box=$("chat");
  if(!box)return;
  const compact=matchMedia("(max-width:700px)");
  const receipts={...states,accepted:"已插入",answered:"已回复",unanswered:"未单独回复",removed:"已移除"};
  const drafts=new Map(), sending=new Map();
  let viewer="user", contacts=false, rooms=[], room=null, trace=false;
  let view, timer, markTimer, loadingIndex=true, pendingContact;
  const observing=()=>viewer!=="user";
  const current=v=>v===view&&box.open;
  const nickname=sid=>sid==="user"?"主人":data.bySid.get(sid)?.name||"已移除";
  const statusOf=sid=>sid==="user"?"离线":states[data.bySid.get(sid)?.state]||"未知";
  const members=r=>r.members.filter(s=>s!=="user");
  const eligible=sid=>{
    const a=data.bySid.get(sid);
    return !!a&&!a.closed_at&&!a.patrol_sid;
  };
  const available=r=>members(r).filter(eligible);
  const other=r=>r.members.find(s=>s!==viewer);
  const title=r=>r.title||nickname(other(r));
  const author=p=>p.sid==="user"?"主人":p.author;
  const read=fields=>api({...fields,as_sid:observing()?viewer:undefined});
  const composing=e=>e.isComposing||e.keyCode===229;
  const clock=ts=>{
    const t=new Date(ts*1000);
    return [t.getHours(),t.getMinutes()].map(n=>String(n).padStart(2,"0")).join(":");
  };
  function stamp(ts,brief=false){
    const t=new Date(ts*1000),today=new Date();
    if(t.toDateString()===today.toDateString())return clock(ts);
    today.setDate(today.getDate()-1);
    const day=t.toDateString()===today.toDateString()?"昨天":
      (t.getFullYear()===new Date().getFullYear()?"":t.getFullYear()+"/")+(t.getMonth()+1)+"/"+t.getDate();
    return brief?day:day+" "+clock(ts);
  }
  function person(name){
    let tone=0;
    for(const c of name)tone=(tone*31+c.codePointAt(0))%6;
    return `<i aria-hidden="true" class="ch-face tone${tone}">${esc(Array.from(name)[0])}</i>`;
  }
  function avatar(r){
    if(!r.title)return person(title(r));
    return '<i class="ch-group" aria-hidden="true">'+r.members.slice(0,4).map(s=>person(nickname(s))).join("")+'</i>';
  }
  const empty=t=>'<div class="ch-empty">'+esc(t)+'</div>';
  function put(id,text){
    const el=$(id);
    if(el.textContent!==text)el.textContent=text;
  }
  const tell=msg=>put("chError",msg||"");
  const failure=e=>e.name==="NetworkError"||e.status===200||e.status>=500;
  const message=e=>failure(e)?"连接中断，请稍后重试":e.message;
  const closeButton='<button type="button" data-hide aria-label="关闭">'+icon("close")+'</button>';
  box.innerHTML=`
    <div class="ch-list">
      <div class="ch-line ch-head">
        <strong>聊天</strong>
        <button id="chCreate" title="发起群聊">${icon("plus")}建群</button>
        <button data-exit aria-label="关闭聊天">${icon("close")}</button>
      </div>
      <label class="ch-view">视角<select aria-label="聊天视角" id="chWho"></select></label>
      <div class="ch-tabs">
        <button id="chGroups">群聊<em hidden></em></button>
        <button id="chContacts">联系人<em hidden></em></button>
      </div>
      <label class="ch-search">${icon("searchIcon")}<input type="search" id="chFind" aria-label="搜索聊天" autocomplete="off"></label>
      <div id="chRooms"></div>
    </div>
    <div class="ch-main">
      <div class="ch-line ch-head">
        <button id="chBack" aria-label="返回聊天列表">${icon("chevron")}</button>
        <button id="chTitle" title="查看成员与公告">KoKoRo</button>
        <button id="chTrace" hidden>协作记录</button><button id="chMore" hidden></button>
        <button data-exit aria-label="关闭聊天窗口">${icon("close")}</button>
      </div>
      <div id="chPresence" hidden></div>
      <div id="chReadOnly" hidden></div>
      <button id="chNotice" hidden></button>
      <div class="ch-history">
        <div id="chFeed" tabindex="0" aria-label="聊天记录">
          <button id="chOlder" hidden>更早消息</button><div id="chRows"></div>
          <div id="chEmpty" class="ch-empty"></div>
        </div>
        <button id="chLatest" hidden>回到最新</button>
      </div>
      <div id="chWrite" hidden>
        <div id="chPicker" hidden></div>
        <textarea id="chText" rows="2" maxlength="8000" aria-label="聊天消息"></textarea>
        <div class="ch-line"><button id="chAt" title="提及成员">@</button>
          <label><input type="checkbox" id="chUrgent"> 加急</label>
          <small id="chHint"></small><button class="primary" id="chSend">发送</button></div>
      </div>
    </div>
    <div id="chError" role="alert"></div>
    <dialog id="chManage" aria-label="群聊信息"></dialog>
    <dialog id="chChoose" aria-label="选择成员"></dialog>
    <dialog id="chConfirm" aria-label="确认操作"></dialog>`;
  const feed=$("chFeed"), rows=$("chRows"), list=$("chRooms"), input=$("chText");
  const filters=[{},{}];
  function saveList(){
    if(list.clientHeight)filters[+contacts]={query:$("chFind").value,top:list.scrollTop};
  }
  function sidebar(restore=false){
    const saved=filters[+contacts];
    if(restore)$("chFind").value=saved.query||"";
    const q=$("chFind").value.trim().toLowerCase(), match=t=>t.toLowerCase().includes(q);
    for(const [i,tab] of [$("chGroups"),$("chContacts")].entries()){
      const count=rooms.reduce((n,r)=>n+(Boolean(r.title)===(i===0)?r.unread:0),0);
      const badge=tab.querySelector("em");
      tab.setAttribute("aria-pressed",i===+contacts);
      badge.hidden=!count;
      if(badge.textContent!==String(count))badge.textContent=String(count);
    }
    $("chFind").placeholder=contacts?"搜索联系人":"搜索群名或群成员";
    const listed=new Set();
    const recent=rooms.map(r=>{
      if(contacts===Boolean(r.title))return "";
      if(!r.title)listed.add(other(r));
      const name=title(r);
      const found=!match(name)&&r.title&&r.members.map(nickname).find(match);
      if(!found&&!match(name))return "";
      const by=r.title&&r.author?(r.author==="user"?"主人":r.author)+" · ":"";
      const preview=found?"群成员 · "+found:by+(r.preview||(r.title?r.members.length+" 位成员":"开始私聊"));
      return `<button class="ch-row ${r.id===room?.id?"chosen":""}" data-room="${esc(r.id)}" title="${esc(name)}">
        ${avatar(r)}<span><b>${esc(name)}</b><small>${esc(preview)}</small></span>
        <i class="ch-side">${r.ts?'<time>'+stamp(r.ts,true)+'</time>':""}
          ${r.unread?'<em aria-label="'+r.unread+' 条未读">'+r.unread+'</em>':""}</i></button>`;
    }).join("");
    const people=!contacts||observing()||loadingIndex?"":data.open.filter(a=>!a.patrol_sid&&!listed.has(a.sid)&&match(a.name)).map(a=>
      `<button class="ch-row" data-dm="${esc(a.sid)}" title="${esc(a.name)}" ${pendingContact===a.sid?"disabled":""}>
        ${person(a.name)}<span><b>${esc(a.name)}</b><small>${pendingContact===a.sid?"正在打开…":esc(statusOf(a.sid))}</small></span></button>`).join("");
    const html=(contacts&&recent?'<div class="ch-label">最近私聊</div>':"")+recent+
      (people?'<div class="ch-label">联系人</div>'+people:"");
    const focus=list.contains(document.activeElement)&&document.activeElement.dataset;
    replace("chRooms",html||empty(loadingIndex?"正在读取…":q?"没有匹配的会话":contacts?"暂无私聊":observing()?"还没有加入群聊":"还没有群聊，点上方「建群」"));
    if(restore)list.scrollTop=saved.top||0;
    if(focus&&!list.contains(document.activeElement)){
      const key=focus.room?"room":"dm";
      list.querySelector('[data-'+key+'="'+CSS.escape(focus[key])+'"]')?.focus({preventScroll:true});
    }
  }

  // Rows stay in place across polls. The DOM and the index only belong to this view.
  const short=t=>t.length>300||t.split("\n",10).length>9?
    `<details class="ch-long"><summary>${esc(t.slice(0,112).trim())}… <b>展开</b></summary>${esc(t)}</details>`:esc(t);
  function delivery(targets){
    const labels=targets.map(t=>nickname(t.sid)+" · "+(receipts[t.state]||t.state));
    if(labels.length<=2)return esc(labels.join("　"));
    const counts=new Map();
    for(const t of targets){
      const state=receipts[t.state]||t.state;
      counts.set(state,(counts.get(state)||0)+1);
    }
    const summary=[...counts].map(([state,n])=>state+" "+n).join(" · ");
    return `<details class="ch-receipts"><summary>${esc(summary)}</summary>${labels.map(t=>'<span>'+esc(t)+'</span>').join("")}</details>`;
  }
  function bubble(p){
    if(p.kind==="membership")return `<div class="ch-system" data-post="${p.id}">${short(p.body)}</div>`;
    const self=p.sid===viewer, name=author(p);
    const badge={urgent:"加急",notice:"群公告",announce:"群公告 · 通知全员"}[p.kind];
    const canMention=!observing()&&!self&&room.title&&room.members.includes(p.sid)&&eligible(p.sid);
    return `<div class="ch-post ${self?"mine":""}" data-post="${p.id}">
      <button data-at="${esc(p.sid)}" ${canMention?"":"disabled"} aria-label="提及 ${esc(name)}" title="${esc(name)}">${person(name)}</button>
      <div class="ch-body">
        ${!self&&room.title?'<small class="ch-by">'+esc(name)+'</small>':""}
        <div class="ch-bubble" title="${stamp(p.ts)} · #${p.id}">${badge?'<b>'+badge+'</b>　':""}${p.reply?`<button data-ref="${p.reply}">回复 #${p.reply}</button>`:""}${short(p.body)}</div>
        ${p.targets.length?'<div class="ch-status">'+delivery(p.targets)+'</div>':""}
      </div></div>`;
  }
  function eventRow(e){
    return `<details class="ch-event" data-refid="${esc(e.id)}"><summary><small>${stamp(e.ts)} · ${esc(states[e.state]||e.state)} · ${e.reply_to?"回信":"消息"}</small>
      <b>${esc(e.sender)} → ${esc(e.name)}</b><span>${esc(e.body.slice(0,85))}${e.body.length>85?"…":""}</span></summary>
      ${e.reply_to?`<button data-link="${esc(e.reply_to)}">查看委托 ↑</button>`:""}<div>${esc(e.body)}</div></details>`;
  }
  const key=row=>trace?row.seq:row.id;
  const atEnd=()=>feed.scrollHeight-feed.scrollTop-feed.clientHeight<=12;
  function anchor(){
    const top=feed.getBoundingClientRect().top;
    let lo=0,hi=rows.children.length;
    while(lo<hi){
      const mid=(lo+hi)>>1;
      if(rows.children[mid].getBoundingClientRect().bottom<=top)lo=mid+1;
      else hi=mid;
    }
    const node=rows.children[lo]?.lastElementChild;
    return node&&{node,y:node.getBoundingClientRect().top-top};
  }
  function restore(a){
    if(a?.node.isConnected)feed.scrollTop+=a.node.getBoundingClientRect().top-feed.getBoundingClientRect().top-a.y;
  }
  function separator(el){
    if(!el||trace)return;
    const prev=el.previousElementSibling?.post, p=el.post;
    const show=!prev||p.ts-prev.ts>=300||new Date(p.ts*1000).toDateString()!==new Date(prev.ts*1000).toDateString();
    const time=el.querySelector(":scope > time");
    if(show&&!time)el.insertAdjacentHTML("afterbegin",'<time>'+stamp(p.ts)+'</time>');
    if(!show)time?.remove();
  }
  function updateItem(el,p){
    if(el.post&&!trace){
      const at=el.querySelector('[data-at]');
      if(at)at.disabled=observing()||!room.title||p.sid===viewer||!room.members.includes(p.sid)||!eligible(p.sid);
      if(!p.targets.length)return;
      const status=delivery(p.targets), meta=el.querySelector(".ch-status");
      if(meta&&status!==el.status){
        const open=meta.querySelector("details")?.open;
        meta.innerHTML=status;
        if(open&&meta.firstElementChild)meta.firstElementChild.open=true;
        el.status=status;
      }
    }else{
      const html=trace?eventRow(p):bubble(p);
      if(!el.post||html!==el.html){
        const open=el.firstElementChild?.open;
        el.innerHTML=html;
        if(open)el.firstElementChild.open=true;
        if(trace)el.html=html;
        else if(p.targets.length)el.status=delivery(p.targets);
      }
    }
    el.post=p;
  }
  function merge(v,items,more,older=false){
    const oldFirst=rows.firstElementChild, frag=document.createDocumentFragment();
    const first=!oldFirst;
    for(const p of items){
      const id=key(p);
      let el=v.nodes.get(id);
      if(!el){
        el=document.createElement("div");
        v.nodes.set(id,el);
        frag.append(el);
        if(!older&&!first&&!trace&&p.sid!==viewer&&!v.follow)v.newCount++;
      }
      updateItem(el,p);
    }
    if(frag.childElementCount){
      let el=frag.firstElementChild;
      rows.insertBefore(frag,older?oldFirst:null);
      for(;el&&el!==oldFirst;el=el.nextElementSibling)separator(el);
      if(older)separator(oldFirst);
    }
    if(first||older)v.more=more;
    $("chOlder").hidden=!v.more;
    $("chEmpty").hidden=!!v.nodes.size;
    if(!v.nodes.size)put("chEmpty",trace?"还没有协作记录":room.title?"输入 @ 邀请成员回复":"发一条消息开始对话");
  }
  function latest(){
    if(!room||!view.ready)return;
    if(view.follow)view.newCount=0;
    $("chLatest").hidden=view.follow;
    put("chLatest",view.newCount?view.newCount+" 条新消息 ↓":"回到最新 ↓");
  }
  function bottom(){
    feed.scrollTop=feed.scrollHeight;
    view.follow=true;
    latest();
    scheduleMark();
  }
  new ResizeObserver(()=>{
    if(current(view)&&view.ready&&view.follow)bottom();
  }).observe(feed);
  const page=before=>read({action:trace?"chat-trace":"chat-inbox",room:room.id,before,mark:false});
  const entries=result=>trace?result.events:result.posts;
  function unavailable(v,e){
    if(!current(v))return;
    if(room&&(e.status===400||e.status===404)){
      rooms=rooms.filter(r=>r.id!==room.id);
      navigate(null);
      tell("已无法访问这段聊天");
    }else tell(message(e));
  }
  async function older(){
    const v=view;
    if(!room||!v.ready||v.older||!v.more||!rows.firstElementChild)return;
    v.older=true;
    const before=key(rows.firstElementChild.post);
    $("chOlder").disabled=true;
    put("chOlder","正在读取…");
    try{
      const result=await page(before);
      if(!current(v)||before!==key(rows.firstElementChild?.post||{}))return;
      const a=anchor();
      merge(v,entries(result),result.more,true);
      restore(a);
      v.top=feed.scrollTop;
      v.follow=atEnd();
      latest();
      tell("");
    }catch(e){unavailable(v,e)}
    finally{
      if(current(v)){
        v.older=false;
        $("chOlder").disabled=false;
        put("chOlder","更早消息");
      }
    }
  }
  feed.onscroll=()=>{
    if(!room||!view.ready)return;
    const top=feed.scrollTop, up=top<view.top;
    view.top=top;
    view.follow=atEnd();
    latest();
    scheduleMark();
    if(up&&top<96)older();
  };
  // Polls and history never acknowledge a room. Only a settled, visible bottom
  // can advance seen. The server marks through its latest page in one operation.
  function canMark(v){
    return current(v)&&room&&!observing()&&!trace&&v.ready&&!v.preview&&v.follow&&atEnd()&&
      !document.hidden&&document.hasFocus()&&!box.querySelector("dialog[open]")&&
      room.unread>0&&room.last===rows.lastElementChild?.post.id&&room.last>v.seen;
  }
  function scheduleMark(){
    clearTimeout(markTimer);
    const v=view;
    if(!canMark(v)||v.marking)return;
    markTimer=setTimeout(async()=>{
      if(!canMark(v))return;
      v.marking=true;
      try{
        const result=await read({action:"chat-inbox",room:room.id,mark:true});
        if(!current(v))return;
        v.seen=result.posts.at(-1)?.id||0;
        if(room.last<=v.seen){room.unread=0;sidebar()}
        if(v.seen>rows.lastElementChild?.post.id)refreshChat();
      }catch(e){unavailable(v,e)}
      finally{v.marking=false}
    },250);
  }
  async function refreshChat(){
    const v=view;
    if(!current(v)||document.hidden)return;
    clearTimeout(timer);
    const round=++v.round;
    const valid=()=>current(v)&&round===v.round;
    try{
      const index=await read({action:"chat-inbox"});
      if(!valid()||index.self!==viewer)return;
      rooms=index.rooms.filter(r=>r.members.includes(viewer));
      loadingIndex=false;
      if(v.openId){
        const target=rooms.find(r=>r.id===v.openId);
        v.openId=null;
        if(target)return navigate(target,false,{preview:v.preview});
      }
      else if(v.preview&&!room&&!compact.matches&&!contacts&&!$("chFind").value&&!box.querySelector("dialog[open]")){
        // Desktop can show the most recent group without acknowledging it.
        v.preview=false;
        const group=rooms.find(r=>r.title&&r.last);
        if(group)return navigate(group,false,{preview:true});
      }
      if(room){
        const next=rooms.find(r=>r.id===room.id);
        if(!next){navigate(null);tell("已无法访问这段聊天");return}
        if(trace&&room.members.join()!==next.members.join())return navigate(next,true);
        room=next;
        if(!observing()&&room.last<=v.seen)room.unread=0;
      }
      sidebar();
      if($("chChoose").open)$("chChoose").sync();
      for(const el of $("chChoose").querySelectorAll("[data-state]")){
        const state=statusOf(el.dataset.state);
        if(el.textContent!==state)el.textContent=state;
      }
      if(!room){if(v.failed)tell("");v.failed=false;return}

      const tail=rows.lastElementChild?.post;
      const result=await page();
      if(!valid())return;
      let batch=entries(result), more=result.more;
      // A burst can span several pages. Bridge it by overlap, never by id+1:
      // post ids are shared by all conversations.
      const pages=[batch];
      while(tail&&more&&batch.length&&key(batch[0])>key(tail)){
        const earlier=await page(key(batch[0]));
        if(!valid())return;
        batch=entries(earlier);
        pages.push(batch);
        more=earlier.more;
      }
      if(tail&&(!batch.length||key(batch[0])>key(tail)||key(entries(result).at(-1))<key(tail))){
        // The membership window changed, e.g. removed and re-added between polls.
        return navigate(room,trace);
      }
      const follow=!v.ready||v.follow&&atEnd(), a=follow?null:anchor();
      v.follow=follow;
      put("chTitle",title(room)+(room.title?" ("+room.members.length+") ›":""));
      $("chTitle").title=room.title?title(room)+" · 查看成员与公告":title(room);
      $("chPresence").hidden=false;
      const present=[viewer,...room.members.filter(s=>s!==viewer)];
      replace("chPresence",present.map(s=>`<span class="${s==="user"?"offline":data.bySid.get(s)?.state==="running"?"busy":""}">${esc(s===viewer?"我":nickname(s))} · ${esc(statusOf(s))}</span>`).join(""));
      v.notice=result.notice||"";
      $("chNotice").hidden=trace||!v.notice;
      put("chNotice",v.notice?"群公告　"+v.notice:"");
      roster();
      merge(v,pages.reverse().flat(),more);
      v.ready=true;
      $("chTitle").disabled=!room.title||trace;
      $("chMore").disabled=false;
      if(follow)feed.scrollTop=feed.scrollHeight;
      else restore(a);
      v.top=feed.scrollTop;
      latest();
      scheduleMark();
      if(v.failed)tell("");
      v.failed=false;
    }catch(e){
      if(valid()){
        v.failed=true;
        if(!v.ready)put("chEmpty","正在重试…");
        unavailable(v,e);
      }
    }finally{
      if(valid()&&!document.hidden)timer=setTimeout(refreshChat,3000);
    }
  }

  // Navigation replaces the token shared by polling, pagination and actions.
  // Invalidate before clearing dialogs so no delayed callback reopens a room.
  function navigate(next,activity=false,{openId,reset=false,preview=false}={}){
    if(!reset)saveList();
    clearTimeout(timer);
    clearTimeout(markTimer);
    pendingContact=null;
    view={round:0,nodes:new Map(),top:0,follow:true,seen:0,newCount:0,openId,preview};
    for(const panel of box.querySelectorAll("dialog")){
      if(panel.open)panel.close();
      panel.replaceChildren();
    }
    room=next;
    trace=activity;
    if(room)contacts=!room.title;
    box.classList.toggle("ch-selected",!!room);
    $("chWho").value=viewer;
    $("chCreate").hidden=observing();
    $("chTrace").hidden=observing()||!room?.title;
    put("chTrace",trace?"返回聊天":"协作记录");
    $("chTitle").disabled=$("chMore").disabled=true;
    put("chTitle",room?title(room):observing()?nickname(viewer)+" 的聊天":"KoKoRo");
    $("chTitle").title="";
    $("chMore").hidden=!room||trace||(!room.title&&observing());
    $("chMore").innerHTML=room?.title?icon("more"):icon("plus")+"建群";
    $("chMore").setAttribute("aria-label",room?.title?"群聊信息":"和该联系人建群");
    $("chReadOnly").hidden=!observing();
    put("chReadOnly",observing()?"正在查看 "+nickname(viewer)+" 的收件箱 · 只读":"");
    $("chPresence").hidden=$("chNotice").hidden=$("chPicker").hidden=true;
    replace("chPresence","");
    put("chNotice","");
    $("chPicker").replaceChildren();
    rows.replaceChildren();
    $("chOlder").hidden=$("chLatest").hidden=true;
    $("chOlder").disabled=false;
    put("chOlder","更早消息");
    $("chEmpty").hidden=false;
    put("chEmpty",room?"正在读取…":contacts?"选择联系人":"选择群聊");
    $("chWrite").hidden=!room||trace||observing();
    $("chAt").hidden=!room?.title;
    input.placeholder=room?.title?"输入消息，@ 邀请成员回复":"输入消息…";
    put("chHint",room?.title?"只唤醒 @ 的成员":"Enter 发送");
    const draft=room&&!observing()&&drafts.get(room.id);
    input.value=draft?.text||"";
    $("chUrgent").checked=!!draft?.urgent;
    $("chSend").disabled=!!room&&sending.has(room.id);
    tell("");
    sidebar(true);
    if(!preview&&room&&!compact.matches&&!$("chWrite").hidden)input.focus({preventScroll:true});
    if(box.open)refreshChat();
  }
  function as(sid,openId,preview=false){
    viewer=sid;
    rooms=[];
    loadingIndex=true;
    filters[0]={};filters[1]={};
    navigate(null,false,{reset:true,openId,preview:preview||!!openId});
  }
  async function openContact(sid){
    if(observing()||pendingContact===sid||!eligible(sid))return;
    const v=view;
    pendingContact=sid;
    sidebar();
    tell("");
    try{
      const result=await api({action:"chat-dm",sid});
      if(current(v)&&pendingContact===sid)navigate(null,false,{openId:result.room});
    }catch(e){
      if(current(v)&&pendingContact===sid){
        pendingContact=null;
        sidebar();
        tell(message(e));
        refreshChat();
      }
    }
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

  // Member search and announcements are independent actions. None of the
  // search fields can trigger an implicit submit, including during IME input.
  const panelHead=label=>`<div class="ch-line"><strong>${label}</strong>${closeButton}</div>`;
  function review(label,description,names,action){
    const panel=$("chConfirm");
    panel.innerHTML=`${panelHead(esc(label))}<p>${esc(description)}</p>
      <div class="ch-review">${esc(names.join("、"))}</div>
      <div class="ch-line"><button data-hide autofocus>返回修改</button>
        <button id="chProceed" class="primary danger">确认${esc(label)}</button></div>`;
    $("chProceed").onclick=()=>{panel.close();action()};
    panel.showModal();
  }
  function choose(mode,initial=[]){
    const panel=$("chChoose"),v=view,create=mode==="create",remove=mode==="remove";
    if(observing()||panel.open||!create&&!room?.title)return;
    const id=create?null:room.id,selected=new Set(initial.filter(eligible));
    const label=create?"发起群聊":remove?"移出成员":"添加成员";
    panel.innerHTML=`<div class="ch-panel">
      ${panelHead(label)}
      ${create?'<input name="title" maxlength="48" placeholder="群名可选，留空按成员命名" aria-label="群名称">':""}
      <input type="search" id="chSearch" placeholder="搜索 Agent 名称" aria-label="搜索 Agent 名称" autocomplete="off" autofocus>
      <div id="chChips"></div>
      <div class="ch-line ch-counts">
        <button id="chSelected" aria-pressed="false"></button><small id="chTotal"></small>
        <button id="chBatch"></button>
      </div>
      <div class="ch-members" id="chOptions"></div>
      <small class="ch-help">${create?"你会自动加入群聊，始终显示离线。":remove?"移出后无法访问本群，历史发言保留。":"新成员可见当前公告和入群后的消息。"}</small>
      <div role="alert"></div>
      <div class="ch-line"><button id="chClear">清空已选</button>
        <button class="primary ${remove?"danger":""}"></button></div>
    </div>`;
    const form=panel.firstElementChild,submit=form.querySelector(".primary"),search=$("chSearch");
    const error=form.querySelector('[role="alert"]'),options=$("chOptions");
    const valid=()=>current(v)&&panel.open&&form.isConnected&&!observing();
    let choices,existing,signature,selectedOnly=false,query="";
    function draw(){
      const q=search.value.trim().toLowerCase();
      const matches=(selectedOnly?[...selected]:choices).filter(s=>nickname(s).toLowerCase().includes(q));
      const selectable=matches.filter(s=>!existing.has(s));
      const all=selectable.every(s=>selected.has(s));
      const count=selected.size;
      put("chTotal",matches.length+" 人");
      $("chSelected").disabled=!count&&!selectedOnly;
      $("chSelected").setAttribute("aria-pressed",selectedOnly);
      put("chSelected",selectedOnly?"‹ 全部":"已选 "+count+(count?" ›":""));
      $("chBatch").hidden=remove||selectedOnly||!selectable.length;
      put("chBatch",(all?"取消全选":q?"全选结果":create?"全选":"全选未加入")+" ("+selectable.length+")");
      $("chBatch").onclick=()=>{
        for(const sid of selectable)all?selected.delete(sid):selected.add(sid);
        draw();
      };
      $("chChips").hidden=selectedOnly;
      $("chChips").innerHTML=[...selected].map(s=>`<button data-drop="${esc(s)}" aria-label="取消选择 ${esc(nickname(s))}">${esc(nickname(s))} ×</button>`).join("");
      options.innerHTML=matches.map(s=>`<label>
        <input type="checkbox" value="${esc(s)}" ${existing.has(s)?"disabled checked":selected.has(s)?"checked":""}>
        ${person(nickname(s))}<span>${esc(nickname(s))}</span>
        ${existing.has(s)?"<small>已在群内</small>":`<small data-state="${esc(s)}">${esc(statusOf(s))}</small>`}
      </label>`).join("")||empty(selectedOnly&&!count?"暂无已选成员":"没有匹配的联系人");
      const last=remove&&count===choices.length;
      $("chClear").disabled=!count;
      submit.disabled=!count||last;
      submit.textContent=last?"至少保留一位 Agent":(create?"创建群聊":remove?"移出":"添加")+"（"+count+"）";
    }
    panel.sync=()=>{
      if(form.inert)return;
      const ids=remove?members(room):data.open.filter(a=>!a.patrol_sid).map(a=>a.sid);
      const joined=mode==="add"?room.members:[];
      const version=JSON.stringify([ids,ids.map(nickname),joined]);
      if(version===signature)return;
      signature=version;
      choices=ids;
      existing=new Set(joined);
      for(const sid of selected)if(!choices.includes(sid)||existing.has(sid)){
        selected.delete(sid);
        error.textContent="成员有变化，请核对已选名单。";
      }
      draw();
    };
    function toggleSelected(){
      selectedOnly=!selectedOnly;
      [query,search.value]=[search.value,query];
      search.placeholder=selectedOnly?"搜索已选成员":"搜索 Agent 名称";
      draw();
      options.scrollTop=0;
    }
    $("chSelected").onclick=toggleSelected;
    $("chClear").onclick=()=>{selected.clear();if(selectedOnly)toggleSelected();else draw()};
    function toggle(sid,checked){
      if(checked)selected.add(sid);else selected.delete(sid);
      draw();
      if(checked)$("chChips").scrollTop=$("chChips").scrollHeight;
    }
    options.onchange=e=>{
      const el=e.target;
      toggle(el.value,el.checked);
      const same=options.querySelector('[value="'+CSS.escape(el.value)+'"]');
      (same||options.querySelector("input:enabled")||search).focus({preventScroll:true});
    };
    $("chChips").onclick=e=>{
      const sid=e.target.closest("button")?.dataset.drop;
      if(sid)toggle(sid,false);
    };
    search.oninput=()=>{draw();options.scrollTop=0};
    search.onkeydown=e=>{
      if(e.key!=="Enter"||composing(e))return;
      e.preventDefault();
      if(e.repeat)return;
      const hits=options.querySelectorAll("input:enabled");
      if(hits.length===1){
        toggle(hits[0].value,!hits[0].checked);
        search.select();
      }
    };
    submit.onclick=()=>{
      const ids=[...selected],version=signature;
      if(!valid()||submit.disabled||!ids.length||form.inert)return;
      async function save(){
        if(!valid()||form.inert)return;
        panel.sync();
        if(signature!==version){error.textContent="成员有变化，请重新确认。";return}
        const caption=submit.textContent;
        form.inert=true;
        submit.disabled=true;
        submit.textContent="正在提交…";
        error.textContent="";
        try{
          const result=await api({action:"chat-"+mode,room:id,members:ids,title:form.querySelector('[name="title"]')?.value.trim()});
          if(!valid())return;
          panel.close();
          if(create){
            filters[0]={};
            contacts=false;
            navigate(null,false,{openId:result.room,reset:true});
          }else refreshChat();
        }catch(e){
          if(!valid())return;
          if(create&&failure(e)){
            // Creation has no idempotency key. Recheck the list before another attempt.
            panel.close();
            tell("建群结果未确认，请先核对群聊列表");
            refreshChat();
          }else error.textContent=message(e);
        }finally{
          form.inert=false;
          submit.disabled=false;
          submit.textContent=caption;
        }
      }
      if(remove)review("移出 "+ids.length+" 人","将取消他们在本群的排队任务。已发送的消息会保留。",ids.map(nickname),save);
      else save();
    };
    panel.onclose=()=>{if(!panel.open){panel.sync=null;panel.replaceChildren()}};
    panel.sync();
    panel.showModal();
  }
  function roster(){
    const panel=$("chManage");
    if(!panel.open)return;
    const q=$("chLookup").value.trim().toLowerCase();
    const matches=room.members.filter(s=>nickname(s).toLowerCase().includes(q));
    put("chCount","群成员（"+room.members.length+"）");
    replace("chRoster",matches.map(s=>`<div>${person(nickname(s))}<span>${esc(nickname(s))}</span><small>${esc(statusOf(s))}</small></div>`).join("")||empty("没有匹配的群成员"));
    if(observing())put("chPinned",view.notice||"暂无公告");
    else{
      // Don't overwrite edits if someone changed the group in another tab.
      for(const [el,next] of [[panel.querySelector("textarea"),view.notice],[panel.querySelector("[name=title]"),room.title]]){
        if(el.defaultValue!==next){
          if(el.value===el.defaultValue)el.value=next;
          el.defaultValue=next;
        }
      }
    }
  }
  function manage(){
    const panel=$("chManage"),v=view,readonly=observing();
    if(panel.open||!room?.title||trace||!v.ready)return;
    panel.innerHTML=`<div class="ch-panel">
      ${panelHead("群聊信息")}
      ${readonly?'<strong class="ch-group-name">'+esc(room.title)+'</strong>':'<div class="ch-line"><input name="title" maxlength="48" aria-label="群名称"><button id="chRename">改群名</button></div>'}
      <div class="ch-line"><b id="chCount"></b>${readonly?"":'<button id="chAdd">＋ 添加</button><button id="chRemove">− 移出</button>'}</div>
      <input id="chLookup" type="search" placeholder="搜索群成员" aria-label="搜索群成员" autocomplete="off">
      <div id="chRoster" class="ch-members"></div>
      <strong>群公告</strong>
      ${readonly?'<p id="chPinned"></p>':'<textarea name="notice" aria-label="群公告" maxlength="1000" placeholder="写下本群的目标或约定"></textarea><label><input type="checkbox" name="notify"> 通知全员，逐一唤醒</label><button class="primary">发布公告</button>'}
      <div role="alert"></div>
    </div>`;
    panel.showModal();
    roster();
    $("chLookup").oninput=roster;
    if(readonly)return;
    const form=panel.firstElementChild,notice=form.querySelector("textarea"),name=form.querySelector("[name=title]");
    const notify=form.querySelector("[name=notify]"),publish=form.querySelector(".primary");
    const error=form.querySelector('[role="alert"]');
    const valid=()=>current(v)&&panel.open&&form.isConnected&&!observing();
    $("chAdd").onclick=()=>choose("add");
    $("chRemove").onclick=()=>choose("remove");
    async function save(btn,fields){
      if(!valid()||form.inert)return;
      const caption=btn.textContent;
      form.inert=true;
      btn.disabled=true;
      btn.textContent="提交中…";
      try{
        await api({room:room.id,...fields});
        if(valid()){panel.close();refreshChat()}
      }catch(e){
        if(valid())error.textContent=failure(e)?"结果未确认，请先核对群聊后再重试":e.message;
      }finally{btn.disabled=false;btn.textContent=caption;form.inert=false}
    }
    $("chRename").onclick=()=>{
      if(!name.value.trim()){error.textContent="请输入群名";name.focus();return}
      save($("chRename"),{action:"chat-rename",title:name.value.trim()});
    };
    name.onkeydown=e=>{
      if(e.key==="Enter"&&!composing(e)&&!e.repeat){e.preventDefault();$("chRename").click()}
    };
    let key=crypto.randomUUID();
    notice.oninput=notify.onchange=()=>{key=crypto.randomUUID();error.textContent=""};
    publish.onclick=()=>{
      if(!notice.value.trim()){error.textContent="请输入公告内容";notice.focus();return}
      const targets=notify.checked?available(room).sort():[];
      const fields={action:"chat-send",kind:notify.checked?"announce":"notice",text:notice.value,targets,request_id:key};
      if(targets.length)review("通知 "+targets.length+" 人","将置顶公告并逐一唤醒以下成员。",targets.map(nickname),()=>save(publish,fields));
      else save(publish,fields);
    };
  }
  async function send(){
    if(observing()||!room||trace)return;
    const v=view;
    const draft=drafts.get(room.id),id=room.id;
    if(!draft?.text.trim()||sending.has(id))return;
    const requested=new Set([...draft.text.matchAll(/(?:^|[^\p{L}\p{N}_@])@([\p{L}\p{N}_.-]+)/gu)].map(m=>m[1]));
    const targets=available(room).filter(s=>!room.title||requested.has("所有人")||requested.has(nickname(s))).sort();
    sending.set(id,draft);
    $("chSend").disabled=true;tell("");
    try{
      await api({action:"chat-send",room:id,text:draft.text,kind:draft.urgent?"urgent":"normal",targets,request_id:draft.key});
      if(drafts.get(id)===draft){
        drafts.delete(id);
        if(!observing()&&room?.id===id){$("chText").value="";$("chUrgent").checked=false;$("chPicker").hidden=true}
      }
      if(current(v))refreshChat();
    }catch(e){if(current(v))tell(message(e))}
    finally{
      sending.delete(id);
      if(!observing()&&room?.id===id)$("chSend").disabled=false;
    }
  }

  box.onclick=e=>{
    const btn=e.target.closest("button");
    if(!btn||btn.disabled)return;
    const d=btn.dataset;
    if("exit" in d)return box.close();
    if("hide" in d)return btn.closest("dialog").close();
    if(d.room)return navigate(rooms.find(r=>r.id===d.room));
    if(d.dm)return openContact(d.dm);
    if(d.at&&!observing())return mention(d.at==="all"?"所有人":nickname(d.at));
    if(d.ref||d.link){
      const row=feed.querySelector(d.ref?`[data-post="${CSS.escape(d.ref)}"]`:`[data-refid="${CSS.escape(d.link)}"]`);
      if(!row)return tell("原消息不在本页，请向上查看");
      row.open=true;row.scrollIntoView({block:"center"});row.animate([{opacity:.3},{opacity:1}],400);
    }
    switch(btn.id){
      case "chAt":return mention("");
      case "chSend":return send();
      case "chBack":return navigate(null);
      case "chTrace":return navigate(room,!trace);
      case "chOlder":return older();
      case "chLatest":return bottom();
      case "chGroups":case "chContacts":
        if(contacts===(btn.id==="chContacts"))return;
        saveList();
        contacts=!contacts;
        return navigate(null,false,{reset:true});
      case "chCreate":return choose("create");
      case "chMore":return room.title?manage():choose("create",[other(room)]);
      case "chTitle":case "chNotice":return manage();
    }
  };
  input.oninput=compose;
  $("chUrgent").onchange=compose;
  input.onkeydown=e=>{
    if(composing(e))return;
    if(e.key==="Escape"&&!$("chPicker").hidden){e.preventDefault();$("chPicker").hidden=true}
    if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send()}
  };
  $("chFind").oninput=()=>{sidebar();list.scrollTop=0};
  $("chWho").onchange=e=>as(e.target.value,room?.id);
  $("chatBtn").onclick=()=>{
    if(!data||box.open)return;
    $("chWho").innerHTML='<option value="user">我 · 离线</option>'+data.agents.filter(a=>!a.patrol_sid).map(a=>`<option value="${esc(a.sid)}">${esc(a.name)}</option>`).join("");
    contacts=false;
    box.showModal();
    as("user",null,true);
  };
  function engage(){
    if(view.preview&&room){view.preview=false;scheduleMark()}
  }
  for(const type of ["pointerdown","keydown","wheel"])box.querySelector(".ch-main").addEventListener(type,engage);
  box.oncancel=e=>{
    if(trace||room&&compact.matches){
      e.preventDefault();
      navigate(trace?room:null);
    }
  };
  box.onclose=()=>{
    if(!box.open)as("user");
  };
  box.addEventListener("close",e=>{if(e.target!==box)scheduleMark()},true);
  document.addEventListener("visibilitychange",()=>{if(box.open)refreshChat()});
  window.addEventListener("focus",()=>{if(box.open)scheduleMark()});
})();
