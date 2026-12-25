"use strict";
(()=>{
  const box=$("chat");
  if(!box)return;
  const compact=matchMedia("(max-width:700px)"), shortScreen=matchMedia("(height < 640px)");
  // Only an actual reply linked to this post earns an answered receipt.
  const receipts={...states,completed:"已结束，未单独回复",accepted:"已插入",answered:"已回复",unanswered:"未单独回复",removed:"已移除"};
  const drafts=new Map(), sending=new Map(), failures=new Map();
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
  const participants=()=>[...new Set([viewer,...(room.members.includes("user")?["user"]:[]),...room.members])];
  // The group protocol reserves @所有人 for a broadcast, even for a namesake.
  const canMention=sid=>!observing()&&!!room.title&&sid!==viewer&&room.members.includes(sid)&&eligible(sid)&&nickname(sid)!=="所有人";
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
  // Keep the suffix visible for names that differ only by a number.
  function label(name,limit=8){
    const chars=Array.from(name);
    return chars.length<=limit?esc(name):`<span class="ch-prefix">${esc(chars.slice(0,-4).join(""))}</span>${esc(chars.slice(-4).join(""))}`;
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
  // Polling the same snapshot should leave focus, selection and the DOM intact.
  function set(el,key,value){
    if(el[key]!==value)el[key]=value;
  }
  const put=(id,text)=>set($(id),"textContent",text);
  const tell=msg=>put("chError",msg||"");
  const failure=e=>e.name==="NetworkError"||e.status===200||e.status>=500;
  const message=e=>failure(e)?"连接中断，请稍后重试":e.message;
  const closeButton='<button type="button" data-hide aria-label="关闭">'+icon("close")+'</button>';
  box.innerHTML=`
    <div class="ch-list">
      <div class="ch-line ch-head">
        <strong>聊天</strong>
        <button id="chInbox">收件箱</button>
        <button id="chCreate" title="发起群聊">${icon("plus")}建群</button>
        <button data-exit aria-label="关闭聊天">${icon("close")}</button>
      </div>
      <button id="chCost" title="查看各 Agent 的累计用量和 API 估算费用" aria-haspopup="dialog"><b>用量 ›</b><span>读取中…</span></button>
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
        <button id="chCatch" title="补看、话题与搜索" hidden>${icon("searchIcon")}补看</button>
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
        <div id="chPicker" role="listbox" aria-label="选择要提及的成员" hidden></div>
        <div id="chFailed" class="ch-line" hidden>
          <span id="chFailedText" role="alert"></span><button id="chRetry">重试</button>
          <button id="chDismiss" aria-label="关闭失败提示">${icon("close")}</button>
        </div>
        <div id="chQuote" class="ch-line" hidden>
          <button id="chQuoteOpen" title="查看引用原文"></button>
          <button id="chAlsoAt">点名</button><button id="chCancelQuote" aria-label="取消引用">${icon("close")}</button>
        </div>
        <textarea id="chText" rows="2" maxlength="8000" aria-label="聊天消息" aria-controls="chPicker" aria-autocomplete="list" aria-haspopup="listbox" aria-describedby="chHint"></textarea>
        <div class="ch-line"><button id="chAt" aria-label="提及成员" title="提及成员">@</button>
          <label><input type="checkbox" id="chUrgent"> 加急</label>
          <small id="chHint" role="status"></small><button class="primary" id="chSend">发送</button></div>
      </div>
    </div>
    <div id="chError" role="alert"></div>
    <dialog id="chUsage" aria-label="Agent 用量"></dialog>
    <dialog id="chManage" aria-label="群聊信息"></dialog>
    <dialog id="chChoose" aria-label="选择成员"></dialog>
    <dialog id="chConfirm" aria-label="确认操作"></dialog>
    <dialog id="chOriginal" aria-label="查看原消息"></dialog>
    <dialog id="chFocus" aria-label="聊天收件箱"></dialog>`;
  const feed=$("chFeed"), rows=$("chRows"), list=$("chRooms"), input=$("chText");
  const filters=[{},{}];
  const start=`<div id="chStart">
    <button id="chFirst" class="primary">${icon("plus")}创建第一个群聊</button>
    <button id="chGoContacts">去联系人</button>
  </div>`;
  compact.addEventListener("change",()=>{if(box.open&&!room)sidebar()});
  function presence(sids){
    set($("chPresence"),"hidden",false);
    replace("chPresence",sids.map(sid=>{
      const a=data.bySid.get(sid);
      const usage=a&&!observing()?chatUsage.line(chatUsage.estimate(data.activity?.[a.name])):"";
      const state=sid==="user"?"offline":a?.state==="running"?"busy":"";
      const badge=usage?'<button data-usage title="会话累计用量 · API 估算">'+esc(usage)+'</button>':"";
      return '<span class="'+state+'">'+esc(sid===viewer?"我":nickname(sid))+' · '+esc(statusOf(sid))+badge+'</span>';
    }).join(""));
  }
  function syncViewers(){
    chatUsage.render(data,observing());
    replace("chWho",'<option value="user">我 · 离线</option>'+data.agents.filter(a=>!a.patrol_sid).map(a=>`<option value="${esc(a.sid)}">${esc(a.name)}</option>`).join(""));
    set($("chWho"),"value",viewer);
    put("chReadOnly",observing()?"只读 · "+nickname(viewer)+" 的收件箱":"");
  }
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
      set(tab,"ariaPressed",String(i===+contacts));
      set(badge,"hidden",!count);
      set(badge,"textContent",String(count));
    }
    set($("chFind"),"placeholder",contacts?"搜索联系人或私聊摘要":"搜索群名或群成员");
    const listed=new Set();
    const recent=rooms.map(r=>{
      if(contacts===Boolean(r.title))return "";
      if(!r.title)listed.add(other(r));
      const name=title(r);
      const found=!match(name)&&r.title&&r.members.map(nickname).find(match);
      if(!found&&!match(name)&&!(contacts&&r.preview&&match(r.preview)))return "";
      const by=r.title&&r.author?(r.author==="user"?"主人":r.author)+" · ":"";
      const preview=found?"群成员 · "+found:by+(r.preview||(r.title?r.members.length+" 位成员":"开始私聊"));
      return `<button class="ch-row ${r.id===room?.id?"chosen":""}" data-room="${esc(r.id)}" title="${esc(name)}">
        ${avatar(r)}<span><b>${label(name)}</b><small>${esc(preview)}</small></span>
        <i class="ch-side">${r.ts?'<time>'+stamp(r.ts,true)+'</time>':""}
          ${r.unread?'<em aria-label="'+r.unread+' 条未读">'+r.unread+'</em>':""}</i></button>`;
    }).join("");
    const people=!contacts||observing()||loadingIndex?"":data.open.filter(a=>!a.patrol_sid&&!listed.has(a.sid)&&match(a.name)).map(a=>
      `<button class="ch-row" data-dm="${esc(a.sid)}" title="${esc(a.name)}" ${pendingContact===a.sid?"disabled":""}>
        ${person(a.name)}<span><b>${label(a.name)}</b><small>${pendingContact===a.sid?"正在打开…":esc(statusOf(a.sid))}</small></span></button>`).join("");
    const html=(contacts&&recent?'<div class="ch-label">最近私聊</div>':"")+recent+
      (people?'<div class="ch-label">联系人</div>'+people:"");
    const canCreate=!observing()&&data.open.some(a=>!a.patrol_sid);
    set($("chCreate"),"hidden",!canCreate);
    set($("chMore"),"hidden",!room||trace||!room.title&&(!canCreate||!eligible(other(room))));
    const first=canCreate&&!loadingIndex&&!contacts&&!room&&!q&&!html;
    const hint=loadingIndex?"正在读取…":q?"没有匹配的会话":contacts?"暂无私聊":
      observing()?"还没有加入群聊":canCreate?"还没有群聊":"暂无可邀请的联系人";
    if(!room)replace("chEmpty",first&&!compact.matches?start:html?(contacts?"选择联系人":"选择群聊"):"");
    const focus=list.contains(document.activeElement)&&document.activeElement.dataset;
    replace("chRooms",html||(first&&compact.matches?start:empty(hint)));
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
  // A quote is a readable line of ordinary text. Never copy the original
  // body (and its mentions) into a send. Resolve previews in this room only.
  function reference(p){
    if(!["normal","urgent"].includes(p.kind))return null;
    const m=p.body.match(/^「引用 #([1-9]\d{0,15})」\n/);
    return m&&Number(m[1])<p.id?{id:Number(m[1]),text:p.body.slice(m[0].length)}:null;
  }
  function excerpt(p){
    // Keep copied previews harmless if pasted into a new draft.
    const text=Array.from((reference(p)?.text||p.body).replace(/\s+/g," "));
    return {by:author(p).replaceAll("@","＠"),text:text.slice(0,48).join("").replaceAll("@","＠")+(text.length>48?"…":"")};
  }
  const quoteLabel=({by,text},ref)=>`<span class="ch-excerpt"><span class="ch-source">${label(by)}</span> · ${esc(text)} <small>${esc(ref)}</small></span>`;
  function resolveReferences(fragment){
    for(const btn of fragment.querySelectorAll("[data-ref]"))view.unresolved.add(btn);
    for(const btn of view.unresolved){
      const p=view.nodes.get(Number(btn.dataset.ref))?.post;
      if(!p)continue;
      view.unresolved.delete(btn);
      btn.dataset.resolved="";
      btn.innerHTML=quoteLabel(excerpt(p),btn.textContent);
    }
  }
  function bubble(p){
    if(p.kind==="membership")return `<div class="ch-system" data-post="${p.id}">${short(p.body)}</div>`;
    const self=p.sid===viewer, name=author(p), quote=reference(p), ref=p.reply||quote?.id;
    const badge={urgent:"加急",notice:"群公告",announce:"群公告 · 通知全员"}[p.kind];
    return `<div class="ch-post ${self?"mine":""}" data-post="${p.id}">
      <button data-at="${esc(p.sid)}" ${canMention(p.sid)?"":"disabled"} aria-label="提及 ${esc(name)}" title="${esc(name)}">${person(name)}</button>
      <div class="ch-body">
        ${room.title?`<small class="ch-by">${self?"":label(name)+" · "}<span class="ch-post-stamp">#${p.id} · ${stamp(p.ts)}</span></small>`:""}
        <div class="ch-bubble" title="${stamp(p.ts)} · #${p.id}">${badge?'<b>'+badge+'</b>　':""}${ref?`<button data-ref="${ref}" title="查看原消息">${p.reply?"回复":"引用"} #${ref}</button>`:""}${short(quote?.text||p.body)}</div>
        ${p.targets.length?'<div class="ch-status">'+delivery(p.targets)+'</div>':
          room.title?'<div class="ch-status" title="未点名，成员可自行决定是否接话">群内可见 · 自由接话</div>':""}
      </div>
      ${observing()?"":`<button class="ch-reply" data-quote="${p.id}" title="引用回复" aria-label="引用回复 ${esc(name)} 的消息 #${p.id}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 5 3 11l7 6v-4c6 0 9 2 11 6-1-7-4-10-11-10Z"/></svg></button>`}
    </div>`;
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
    const row=rows.children[lo],node=row?.lastElementChild;
    return node&&{row,node,y:node.getBoundingClientRect().top-top};
  }
  // A reply or a cancelled job can change receipts long after the original
  // leaves the latest 50 posts. Recheck at most one visible page while reading.
  function pendingBefore(first){
    if(view.follow||!first||trace)return;
    let before;
    // A removed recipient cannot answer an old cancelled request. Still
    // fetch a queued receipt once to learn of the cancellation.
    const pending=t=>t.state!=="answered"&&(t.state!=="cancelled"||room.members.includes(t.sid));
    const limit=feed.getBoundingClientRect().bottom;
    for(let el=anchor()?.row;el&&el.post.id<first.id;el=el.nextElementSibling){
      if(el.getBoundingClientRect().top>=limit)break;
      if(el.post.targets.some(pending))before=el.post.id+1;
    }
    return before;
  }
  function restore(a){
    if(!a?.node.isConnected)return;
    const delta=a.node.getBoundingClientRect().top-feed.getBoundingClientRect().top-a.y;
    if(Math.abs(delta)>.5)feed.scrollTop+=delta;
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
      if(at)set(at,"disabled",!canMention(p.sid));
      if(!p.targets.length)return;
      const status=delivery(p.targets), meta=el.querySelector(".ch-status");
      if(meta&&status!==el.status){
        const old=meta.querySelector("details"),top=old?.scrollTop;
        const focused=old?.contains(document.activeElement);
        meta.innerHTML=status;
        const detail=meta.querySelector("details");
        if(detail&&old?.open){detail.open=true;detail.scrollTop=top}
        if(detail&&focused)detail.querySelector("summary").focus({preventScroll:true});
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
      if(!trace)resolveReferences(frag);
      rows.insertBefore(frag,older?oldFirst:null);
      for(;el&&el!==oldFirst;el=el.nextElementSibling)separator(el);
      if(older)separator(oldFirst);
    }
    if(first||older)v.more=more;
    set($("chOlder"),"hidden",!v.more);
    set($("chEmpty"),"hidden",!!v.nodes.size);
    if(!v.nodes.size)replace("chEmpty",trace?"还没有协作记录":room.title?"输入 @ 邀请成员回复":"发一条消息开始对话");
  }
  function latest(){
    if(!room||!view.ready)return;
    if(view.follow)view.newCount=0;
    set($("chLatest"),"hidden",view.follow);
    put("chLatest",view.newCount?view.newCount+" 条新消息 ↓":"回到最新 ↓");
  }
  function bottom(){
    feed.scrollTop=feed.scrollHeight;
    view.follow=true;
    latest();
    scheduleMark();
  }
  // A poll can restore an open item. Only a user action should trigger another read.
  rows.addEventListener("click",e=>{
    const detail=e.target.closest(".ch-receipts > summary")?.parentElement;
    if(detail)detail.reveal=!detail.open;
    const summary=e.target.closest(".ch-event:not([open]) > summary");
    if(summary)refreshEvent(summary.parentElement);
  });
  // Expanding text or receipts can move the end without scrolling the feed.
  rows.addEventListener("toggle",e=>{
    if(!current(view)||!view.ready)return;
    // The last receipt list is bounded in height. Keep it above the composer,
    // but let an expanded long message grow down from its current position.
    const detail=e.target;
    if(detail.matches(".ch-receipts[open]")){
      if((view.follow||detail.reveal)&&rows.lastElementChild?.contains(detail))return bottom();
      if(detail.reveal)detail.scrollIntoView({block:"nearest"});
    }
    view.follow=atEnd();
    latest();
    scheduleMark();
  },true);
  // Focusing the composer can clamp scrollTop before the picker shrinks the feed.
  const composerResizing=()=>writable()&&feed.clientHeight!==view.height;
  new ResizeObserver(()=>{
    if(!current(view)||!view.ready)return;
    // A scroll up can precede its scroll event. Do not undo that move.
    const follow=view.follow&&(composerResizing()||feed.scrollTop>=view.top);
    view.height=feed.clientHeight;
    if(follow)bottom();
  }).observe(feed);
  const page=before=>read({action:trace?"chat-trace":"chat-inbox",room:room.id,before,mark:false});
  const entries=result=>trace?result.events:result.posts;
  function unavailable(v,e){
    if(!current(v))return;
    if(e.status===403||e.status===404){
      rooms=[];
      loadingIndex=false;
      if(room||box.querySelector("dialog[open]"))navigate(null);
      else sidebar();
      tell(message(e));
    }else if(room&&e.status===400){
      rooms=rooms.filter(r=>r.id!==room.id);
      navigate(null);
      tell("已无法访问这段聊天");
    }else tell(message(e));
  }
  async function refreshEvent(detail){
    const v=view, row=detail.parentElement, old=row.post;
    if(!trace||observing()||detail.loading||old.seq>=v.firstRecent)return;
    detail.loading=true;
    try{
      const {events}=await page(old.seq+1);
      if(!current(v)||!detail.isConnected||row.post!==old)return;
      const next=events.find(e=>e.seq===old.seq&&e.id===old.id);
      if(!next)return tell("无法核对这条消息的状态，请重新打开协作记录");
      const focused=detail.firstElementChild===document.activeElement;
      updateItem(row,next);
      if(focused)row.querySelector("summary").focus({preventScroll:true});
    }catch(e){unavailable(v,e)}
    finally{detail.loading=false}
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
    if(!room||!view.ready||view.follow&&composerResizing())return;
    const top=feed.scrollTop, up=top<view.top;
    view.top=top;
    view.follow=atEnd();
    latest();
    scheduleMark();
    if(up&&top<96)older();
  };
  // Polls and history never acknowledge a room. Only a settled, visible bottom
  // can advance seen, up to the last post actually shown.
  function canMark(v){
    if(!current(v)||!room||observing()||trace||!v.ready||v.preview||v.older||!v.follow||
       !room.unread||document.hidden||!document.hasFocus()||!picker.hidden||box.querySelector("dialog[open]"))return false;
    const last=rows.lastElementChild;
    if(room.last!==last?.post.id||!atEnd())return false;
    const area=feed.getBoundingClientRect(),post=last.lastElementChild.getBoundingClientRect();
    return Math.max(area.top,post.top,0)<Math.min(area.bottom,post.bottom,innerHeight);
  }
  function scheduleMark(){
    clearTimeout(markTimer);
    const v=view;
    if(!canMark(v)||v.marking)return;
    markTimer=setTimeout(async()=>{
      if(!canMark(v))return;
      v.marking=true;
      try{
        await read({action:"chat-inbox",room:room.id,mark:true,seen_through:room.last});
        // Only the index carries authoritative unread counts. Supersede any
        // in-flight poll without guessing which messages the server marked.
        if(current(v))refreshChat();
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
      syncViewers();
      rooms=index.rooms.filter(r=>r.members.includes(viewer));
      loadingIndex=false;
      $("chInbox").disabled=false;
      if($("chFocus").open)$("chFocus").sync(rooms);
      if(v.openId){
        const target=rooms.find(r=>r.id===v.openId);
        v.openId=null;
        if(target)return navigate(target,false,{preview:v.preview});
        v.preview=false;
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
        if(!picker.hidden)updatePicker();
      }
      sidebar();
      if($("chChoose").open)$("chChoose").sync();
      for(const el of $("chChoose").querySelectorAll("[data-state]")){
        const state=statusOf(el.dataset.state);
        if(el.textContent!==state)el.textContent=state;
      }
      if(!room){if(v.failed)tell("");v.failed=false;return}

      if(document.hidden)return;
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
      const before=pendingBefore(batch[0]);
      const older=before&&await page(before);
      if(!valid())return;
      const follow=!v.ready||v.follow&&(composerResizing()||atEnd()), a=follow?null:anchor();
      if(older)for(const p of older.posts){
        const el=v.nodes.get(p.id);
        if(el)updateItem(el,p);
      }
      v.follow=follow;
      replace("chTitle",label(title(room),6)+(room.title?" ("+room.members.length+") ›":""));
      set($("chTitle"),"title",room.title?title(room)+" · 查看成员与公告":title(room));
      const present=participants();
      presence(present);
      v.notice=result.notice||"";
      set($("chNotice"),"hidden",trace||!v.notice);
      put("chNotice",v.notice?"群公告　"+v.notice:"");
      roster();
      if(writable())writerStatus();
      if(trace)v.firstRecent=result.events[0]?.seq;
      merge(v,pages.reverse().flat(),more);
      v.ready=true;
      set($("chTitle"),"disabled",!room.title||trace);
      set($("chMore"),"disabled",false);
      if(follow){
        if(feed.scrollHeight-feed.clientHeight-feed.scrollTop>1)feed.scrollTop=feed.scrollHeight;
      }else restore(a);
      v.top=feed.scrollTop;
      // Record the positioned page before its first resize notification.
      v.height=feed.clientHeight;
      latest();
      scheduleMark();
      if(v.failed)tell("");
      v.failed=false;
    }catch(e){
      if(valid()){
        v.failed=true;
        if(!v.ready)replace("chEmpty","正在重试…");
        unavailable(v,e);
      }
    }finally{
      if(valid()&&!document.hidden)timer=setTimeout(refreshChat,3000);
    }
  }

  // Navigation replaces the token shared by polling, pagination and actions.
  // Invalidate before clearing dialogs so no delayed callback reopens a room.
  function navigate(next,activity=false,{openId,reset=false,preview=false}={}){
    const previous=room?.id;
    if(!reset)saveList();
    clearTimeout(timer);
    clearTimeout(markTimer);
    pendingContact=null;
    // Pending requests may still retain the previous token after revocation.
    if(view){view.nodes.clear();view.unresolved.clear();view.notice=""}
    view={round:0,nodes:new Map(),unresolved:new Set(),top:0,follow:true,newCount:0,openId,preview};
    for(const panel of box.querySelectorAll("dialog")){
      if(panel.open)panel.close();
      panel.replaceChildren();
    }
    room=next;
    trace=activity;
    if(room)contacts=!room.title;
    box.classList.toggle("ch-selected",!!room);
    syncViewers();
    $("chTrace").hidden=observing()||!room?.title;
    $("chInbox").disabled=loadingIndex;
    $("chCatch").hidden=!room||trace;
    put("chTrace",trace?"返回聊天":"协作记录");
    $("chTitle").disabled=$("chMore").disabled=true;
    replace("chTitle",room?label(title(room),6):observing()?label(nickname(viewer))+" 的聊天":"KoKoRo");
    $("chTitle").title="";
    $("chMore").innerHTML=room?.title?icon("more"):icon("plus")+"建群";
    $("chMore").setAttribute("aria-label",room?.title?"群聊信息":"和该联系人建群");
    $("chReadOnly").hidden=!observing();
    $("chPresence").hidden=$("chNotice").hidden=true;
    replace("chPresence","");
    put("chNotice","");
    rows.replaceChildren();
    $("chOlder").hidden=$("chLatest").hidden=true;
    $("chOlder").disabled=false;
    put("chOlder","更早消息");
    $("chEmpty").hidden=false;
    if(room)replace("chEmpty","正在读取…");
    $("chWrite").hidden=!room||trace||observing();
    $("chAt").hidden=!room?.title;
    input.placeholder=room?.title?"输入消息，@ 邀请成员回复":"输入消息…";
    resetWriter();
    tell("");
    sidebar(true);
    if(compact.matches&&room)$("chBack").focus({preventScroll:true});
    else if(compact.matches&&previous&&!reset&&!openId){
      list.querySelector('[data-room="'+CSS.escape(previous)+'"]')?.focus({preventScroll:true});
    }else if(!preview&&room&&!$("chWrite").hidden)input.focus({preventScroll:true});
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

  const picker=$("chPicker"), urgent=$("chUrgent");
  const writable=()=>current(view)&&room&&!observing()&&!trace;
  const packed=d=>(d.quote?"「引用 #"+d.quote.id+"」\n":"")+d.text.trim();
  // Match chat.mentions, including punctuation before @ and dots in names.
  const requested=text=>new Set([...text.matchAll(/(?<![\p{L}\p{N}_@])@([\p{L}\p{N}_.-]+)/gu)].map(m=>m[1]));
  // Keep a resolved mention bound while its token survives edits and polls.
  // A second person may have taken the old name since it was picked.
  function bindMentions(text,old,picked){
    const bound=new Map(),names=requested(text);
    if(!room.title||!names.size)return bound;
    for(const [name,sid] of old||[])if(names.has(name))bound.set(name,sid);
    for(const sid of available(room)){
      const name=nickname(sid);
      if(name!=="所有人"&&names.has(name)&&(!bound.has(name)||sid===picked))bound.set(name,sid);
    }
    return bound;
  }
  function addressing(draft){
    const names=requested(draft?.text||"");
    const all=names.has("所有人"), candidates=available(room);
    const targets=candidates.filter(s=>!room.title||all||names.has(nickname(s))).sort();
    let issue="";
    if(!room.title&&!targets.length)issue="对方已关闭，暂不能发送";
    else if(room.title&&draft?.text.trim()==="@")issue="请先选择成员";
    else if(draft&&[...draft.bound].some(([name,sid])=>!targets.includes(sid)||nickname(sid)!==name))
      issue="成员有变，请重新点名";
    else if(room.title&&!all&&names.size!==targets.length)issue="请核对点名，名字后留空格";
    else if(draft?.urgent&&targets.length!==1)issue="加急请指定一位成员";
    if(draft?.quote&&Array.from(packed(draft)).length>8000)issue="含引用最多 8000 字";
    return {targets,issue};
  }
  function resetWriter(){
    input.dataset.room=room?.id||"";
    hidePicker();
    view.ime=false;
    const draft=writable()&&drafts.get(room.id);
    input.value=draft?.text||"";
    urgent.checked=!!draft?.urgent;
    $("chQuote").hidden=$("chFailed").hidden=true;
    replace("chQuoteOpen","");put("chFailedText","");put("chHint","");
    if(writable())writerStatus();
  }
  function writerStatus(){
    const id=room.id,draft=drafts.get(id),busy=sending.has(id),fail=failures.get(id);
    const {targets,issue}=addressing(draft);
    const quote=draft?.quote;
    set($("chQuote"),"hidden",!quote);
    replace("chQuoteOpen",quote?quoteLabel(quote.preview,"引用 #"+quote.id):"");
    set($("chAlsoAt"),"hidden",!quote||!room.title||!canMention(quote.sid)||targets.includes(quote.sid));
    set($("chFailed"),"hidden",!fail);
    put("chFailedText",fail?fail.message+(fail.draft===draft?"":" · "+fail.draft.text.slice(0,38)):"");
    put("chRetry",fail&&fail.draft!==draft?"重试原文":"重试");
    set($("chRetry"),"disabled",busy);
    set($("chSend"),"disabled",busy||!draft?.text.trim()||!!issue||!!fail&&fail.draft===draft);
    put("chSend",busy?"发送中…":"发送");
    const choosing=!picker.hidden&&picker.querySelector("[data-at]");
    const feedback=issue||(room.title&&targets.length?"全群可见 · 点名 "+targets.length+" 人":room.title&&quote?"全群可见 · 引用不点名":"");
    const hint=choosing?"↑↓ 选择 · Enter 确认":feedback||
      (room.title?"全群可见 · ":"")+"Enter 发送 · Shift + Enter 换行";
    $("chHint").classList.toggle("ch-important",!choosing&&!!feedback);
    put("chHint",hint);
  }
  function compose(quote,picked){
    if(!writable())return;
    const old=drafts.get(room.id),editing=old&&sending.get(room.id)===old&&input.value!==old.text;
    if(editing)urgent.checked=false;
    const text=input.value;
    if(quote===undefined)quote=editing?null:old?.quote;
    if(picked||old?.text!==text||old?.urgent!==urgent.checked||old?.quote!==quote){
      if(!text&&!quote&&!urgent.checked)drafts.delete(room.id);
      else{
        const bound=bindMentions(text,old?.bound,picked);
        drafts.set(room.id,{text,quote,bound,urgent:urgent.checked,key:crypto.randomUUID()});
      }
    }
    showPicker();
  }
  function quotePost(id,p=view.nodes.get(id)?.post){
    if(!writable())return;
    if(id&&!p)return;
    compose(p?{id:p.id,sid:p.sid,preview:excerpt(p)}:null);
    hidePicker();
    writerStatus();
    input.focus({preventScroll:true});
  }
  function focusInbox(selected){
    openChatFocus({viewer,selected,rooms,title,nickname,stamp,receipts,read,message,closeButton,
      enter(id,post){
        const target=rooms.find(r=>r.id===id);
        if(!target)return tell("已无法访问这段聊天");
        if(room?.id!==id||trace)navigate(target);
        if(post)quotePost(post.id,post);
      }
    });
  }
  const hit=()=>input.value.slice(0,input.selectionStart).match(/(?<![\p{L}\p{N}_@])@([\p{L}\p{N}_.-]*)$/u);
  const caret=()=>input.selectionStart===input.selectionEnd?input.selectionStart:-1;
  // Keydown can precede selectionchange. A dismissed picker stays closed.
  function syncPickerCaret(){
    if(document.activeElement===input&&view.caret!=null&&view.caret!==caret())showPicker();
  }
  function hidePicker(){
    if(view){view.caret=null;view.cursor=-1}
    if(picker.hidden)return;
    // Reset the old list. Scrolling just after replacing it forces the
    // browser to lay out the entire conversation on every keystroke.
    picker.scrollTop=0;
    picker.hidden=true;
    replace("chPicker","");
    input.removeAttribute("aria-activedescendant");
    input.removeAttribute("aria-expanded");
  }
  function highlight(i,scroll=true){
    const options=picker.querySelectorAll("[data-at]");
    if(!options.length)return;
    options[view.cursor]?.setAttribute("aria-selected","false");
    view.cursor=(i+options.length)%options.length;
    const option=options[view.cursor];
    option.setAttribute("aria-selected","true");
    input.setAttribute("aria-activedescendant",option.id);
    if(scroll)option.scrollIntoView({block:"nearest"});
  }
  function showPicker(){
    hidePicker();
    updatePicker();
  }
  function updatePicker(){
    if(!writable())return;
    const pos=room.title&&!view.ime&&input.value.includes("@")?caret():null;
    const token=pos!==null&&pos>=0&&hit();
    if(!token){
      hidePicker();
      view.caret=pos;
      return writerStatus();
    }
    view.caret=pos;
    const q=token[1].toLowerCase(),name=s=>s==="all"?"所有人":nickname(s);
    const candidates=available(room);
    const ids=candidates.filter(s=>name(s)!=="所有人"&&name(s).toLowerCase().includes(q));
    if(candidates.length&&"所有人".includes(q)&&!urgent.checked)ids.push("all");
    const first=picker.firstElementChild,selected=picker.querySelector('[aria-selected="true"]')?.dataset.at;
    replace("chPicker",ids.map((sid,i)=>`<button id="chOption${i}" role="option" aria-selected="false" tabindex="-1" data-at="${esc(sid)}">
      ${sid==="all"?'<i class="ch-face tone3">@</i>':person(name(sid))}
      <span>${esc(name(sid))}</span><small>${sid==="all"?"全群提醒":esc(statusOf(sid))}</small></button>`).join("")||empty("没有匹配的成员"));
    if(first===picker.firstElementChild)return;
    // A roster refresh may move or remove the highlighted person. Never
    // transfer their selection to the next row, even for a unique match.
    if(first){
      view.cursor=-1;
      input.removeAttribute("aria-activedescendant");
      const index=selected==="all"?-1:ids.indexOf(selected);
      if(index>=0)highlight(index);
      return writerStatus();
    }
    picker.hidden=false;
    input.setAttribute("aria-expanded","true");
    const exact=ids.findIndex(s=>name(s).toLowerCase()===q);
    if(exact>=0)highlight(exact,exact>0);
    else if(ids.length===1&&ids[0]!=="all")highlight(0,false);
    writerStatus();
  }
  function mention(sid){
    if(!writable()||!room.title)return;
    if(sid&&sid!=="all"&&!canMention(sid))return updatePicker();
    const name=sid==="all"?"所有人":sid&&nickname(sid);
    const token=hit(),prefix=input.value.slice(0,input.selectionStart);
    const insert=(token||!prefix||/[^\p{L}\p{N}_@]$/u.test(prefix)?"":" ")+"@"+(name?name+" ":"");
    input.setRangeText(insert,token?.index??input.selectionStart,input.selectionEnd,"end");
    input.focus({preventScroll:true});
    compose(undefined,sid);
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
  function moveChoice(e,search,area,selector){
    if(composing(e)||!["ArrowDown","ArrowUp"].includes(e.key))return;
    const items=[...area.querySelectorAll(selector)];
    const i=items.indexOf(e.target);
    if(!items.length||e.target===search&&e.key==="ArrowUp")return;
    e.preventDefault();
    (e.key==="ArrowDown"?items[Math.min(i+1,items.length-1)]:items[i-1]||search).focus();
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
      const joined=matches.length-selectable.length;
      put("chTotal",joined?"已在群内 "+joined+" 人":matches.length+" 人");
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
      // Keep the contact order within both groups, with disabled rows last.
      if(mode==="add")choices.sort((a,b)=>existing.has(a)-existing.has(b));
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
    options.onkeydown=search.onkeydown=e=>{
      if(composing(e))return;
      if(e.key!=="Enter")return moveChoice(e,search,options,"input:enabled");
      e.preventDefault();
      if(e.repeat)return;
      if(e.target!==search)return e.target.click();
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
    const matches=participants().filter(s=>nickname(s).toLowerCase().includes(q));
    put("chCount","群成员（"+room.members.length+"）");
    replace("chRoster",matches.map(s=>`<div>${person(nickname(s))}<span>${esc(nickname(s))}</span><small>${esc(statusOf(s))}</small></div>`).join("")||empty("没有匹配的群成员"));
    if(observing()){
      set(panel.querySelector(".ch-group-name"),"textContent",room.title);
      put("chPinned",view.notice||"暂无公告");
    }else{
      // Don't overwrite edits if someone changed the group in another tab.
      for(const [el,next] of [[panel.querySelector("textarea"),view.notice],[panel.querySelector("[name=title]"),room.title]]){
        if(!el.retry&&el.defaultValue!==next){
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
      ${readonly?'<p id="chPinned"></p>':'<textarea name="notice" aria-label="群公告" maxlength="1000" placeholder="写下本群的目标或约定"></textarea><label><input type="checkbox" name="notify"> 点名全员，加入各自待办</label><button class="primary">发布公告</button>'}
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
      const caption=btn===publish?"发布公告":btn.textContent;
      if(btn===publish)notice.retry=fields;
      form.inert=true;
      btn.disabled=true;
      btn.textContent="提交中…";
      try{
        await api({room:room.id,...fields});
        if(btn===publish)notice.retry=null;
        if(valid()){panel.close();refreshChat()}
      }catch(e){
        if(btn===publish&&!failure(e))notice.retry=null;
        if(valid())error.textContent=failure(e)?"结果未确认，请先核对群聊后再重试":e.message;
      }finally{
        btn.disabled=false;
        btn.textContent=btn===publish&&notice.retry?"重试公告":caption;
        form.inert=false;
      }
    }
    $("chRename").onclick=()=>{
      if(!name.value.trim()){error.textContent="请输入群名";name.focus();return}
      save($("chRename"),{action:"chat-rename",title:name.value.trim()});
    };
    name.onkeydown=e=>{
      if(e.key==="Enter"&&!composing(e)&&!e.repeat){e.preventDefault();$("chRename").click()}
    };
    // A retry keeps the original recipients as well as the request ID.
    notice.oninput=notify.onchange=()=>{
      notice.retry=null;
      publish.textContent="发布公告";
      error.textContent="";
    };
    publish.onclick=()=>{
      if(!notice.value.trim()){error.textContent="请输入公告内容";notice.focus();return}
      const fields=notice.retry||{
        action:"chat-send",kind:notify.checked?"announce":"notice",text:notice.value,
        targets:notify.checked?available(room).sort():[],request_id:crypto.randomUUID()
      };
      const {targets}=fields;
      if(!targets.length)return save(publish,fields);
      const label=notice.retry?"重试公告":"通知 "+targets.length+" 人";
      const note=notice.retry?"沿用原名单（"+targets.length+" 人）。若公告已发布，不会重复唤醒成员。":"将置顶公告并逐一唤醒以下成员。";
      review(label,note,targets.map(nickname),()=>save(publish,fields));
    };
  }

  async function send(retry=false){
    if(!writable())return;
    const id=room.id, failed=failures.get(id);
    const draft=retry?failed?.draft:drafts.get(id);
    if(!draft?.text.trim()||sending.has(id)||!retry&&failed?.draft===draft)return;
    const {issue,targets}=failed?.draft===draft?failed:addressing(draft);
    if(issue){writerStatus();return}
    sending.set(id,draft);
    failures.delete(id);
    hidePicker();
    writerStatus();
    if(!compact.matches){
      input.focus({preventScroll:true});
      if(drafts.get(id)===draft)input.select();
    }
    let sent=false;
    try{
      await api({action:"chat-send",room:id,text:packed(draft),kind:draft.urgent?"urgent":"normal",targets,request_id:draft.key});
      if(drafts.get(id)===draft)drafts.delete(id);
      sent=true;
    }catch(e){
      failures.set(id,{draft,targets,message:failure(e)?"结果未确认，请先核对消息":e.message});
    }finally{
      sending.delete(id);
      if(writable()&&room.id===id){
        if(sent&&!drafts.has(id)&&!view.ime){
          input.value="";
          urgent.checked=false;
          hidePicker();
        }
        writerStatus();
        if(sent)refreshChat();
      }
    }
  }
  async function original(id){
    const v=view,panel=$("chOriginal");
    if(!room||trace||panel.open||!Number.isSafeInteger(id)||id<=0)return;
    const content=document.createElement("div");
    const valid=()=>current(v)&&panel.open&&content.isConnected;
    panel.innerHTML=panelHead("原消息 #"+id);
    content.textContent="正在读取…";
    panel.append(content);
    panel.showModal();
    try{
      let p=v.nodes.get(id)?.post;
      if(!p||observing()){
        const result=await page(id+1);
        if(!valid())return;
        p=result.posts.find(post=>post.id===id);
      }
      if(!p){content.textContent="当前视角无法查看原消息";return}
      content.innerHTML=`<small>${esc(author(p))} · ${stamp(p.ts)}</small><div class="ch-original-text">${esc(p.body)}</div>`;
      const row=v.nodes.get(id);
      if(row){
        const button=document.createElement("button");
        button.textContent="定位原消息";
        button.onclick=()=>{
          panel.close();
          row.scrollIntoView({block:"center"});
          row.animate([{opacity:.25},{opacity:1}],500);
        };
        content.append(button);
      }
    }catch(e){
      if(!valid())return;
      if(e.status===400||e.status===404)unavailable(v,e);
      else content.textContent=message(e);
    }
  }

  box.onclick=e=>{
    const btn=e.target.closest("button");
    if(!btn||btn.disabled)return;
    const d=btn.dataset;
    if(btn.id==="chCost"||"usage" in d)return chatUsage.open(data);
    if("exit" in d)return box.close();
    if("hide" in d)return btn.closest("dialog").close();
    if(d.room)return navigate(rooms.find(r=>r.id===d.room));
    if(d.dm)return openContact(d.dm);
    if(d.at)return mention(d.at);
    if(d.quote)return quotePost(Number(d.quote));
    if(d.ref)return original(Number(d.ref));
    if(d.link){
      const row=feed.querySelector(`[data-refid="${CSS.escape(d.link)}"]`);
      if(!row)return tell("原消息不在本页，请向上查看");
      row.open=true;row.scrollIntoView({block:"center"});row.animate([{opacity:.3},{opacity:1}],400);
      refreshEvent(row);
    }
    switch(btn.id){
      case "chAt":return mention("");
      case "chSend":return send();
      case "chRetry":return send(true);
      case "chDismiss":if(writable()){failures.delete(room.id);writerStatus()}return;
      case "chCancelQuote":return quotePost(null);
      case "chQuoteOpen":return original(drafts.get(room?.id)?.quote?.id);
      case "chAlsoAt":return mention(drafts.get(room?.id)?.quote?.sid);
      case "chBack":return navigate(null);
      case "chInbox":return focusInbox();
      case "chCatch":return focusInbox(room.id);
      case "chTrace":return navigate(room,!trace);
      case "chOlder":return older();
      case "chLatest":return bottom();
      case "chGroups":case "chContacts":
        if(contacts===(btn.id==="chContacts"))return;
        saveList();
        contacts=!contacts;
        return navigate(null,false,{reset:true});
      case "chGoContacts":$("chContacts").click();$("chContacts").focus();return;
      case "chCreate":case "chFirst":return choose("create");
      case "chMore":return room.title?manage():choose("create",[other(room)]);
      case "chTitle":case "chNotice":return manage();
    }
  };
  input.oninput=urgent.onchange=()=>compose();
  input.onclick=showPicker;
  // The last input can precede compositionend and still have isComposing set.
  input.addEventListener("compositionstart",()=>{view.ime=true;hidePicker()});
  input.addEventListener("compositionend",()=>{
    if(view.ime){view.ime=false;compose()}
  });
  input.addEventListener("selectionchange",syncPickerCaret);
  input.onkeyup=e=>{if(!composing(e)&&["ArrowLeft","ArrowRight","Home","End"].includes(e.key))showPicker()};
  picker.onmousedown=e=>e.preventDefault();
  // A touch can synthesize a click at the same coordinates after a roster
  // refresh has replaced the option under the finger. Compare SIDs, not rows.
  const optionAt=e=>e.target.closest("#chPicker [data-at]")?.dataset.at;
  box.addEventListener("pointerdown",e=>{view.pressedAt=optionAt(e)},true);
  // Restoring the short-screen header on blur can move a history button
  // between mousedown and click. Keep focus until its action runs.
  box.querySelector(".ch-history").onmousedown=e=>{
    if(shortScreen.matches&&document.activeElement===input&&e.target.closest("button,summary"))e.preventDefault();
  };
  // On short screens closing the picker moves the quote controls. Wait until
  // the tap has a click target, then dismiss before the button's own action.
  box.addEventListener("click",e=>{
    if(e.detail&&view.pressedAt!==optionAt(e)){
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if(!picker.hidden&&!e.target.closest("#chPicker,#chText")){
      hidePicker();
      if(writable())writerStatus();
    }
  },true);
  // Native search fields normally consume Escape to clear the query first.
  // Here it should unwind just the top layer, even after focus has moved.
  box.addEventListener("keydown",e=>{
    if(e.key!=="Escape")return;
    e.stopPropagation();
    if(composing(e)||view.ime)return;
    if(e.repeat){e.preventDefault();return}
    const panel=e.target.closest("dialog");
    if(panel&&panel!==box){e.preventDefault();panel.close()}
    else if(!picker.hidden){e.preventDefault();hidePicker();writerStatus()}
    else if(writable()&&drafts.get(room.id)?.quote&&$("chWrite").contains(e.target)){
      e.preventDefault();
      quotePost(null);
    }
  });
  input.onkeydown=e=>{
    if(composing(e)||view.ime||!writable())return;
    syncPickerCaret();
    if(!picker.hidden&&["ArrowUp","ArrowDown"].includes(e.key)){
      e.preventDefault();
      highlight(e.key==="ArrowDown"?view.cursor+1:view.cursor<0?-1:view.cursor-1);
      return;
    }
    if(e.key==="Enter"&&!e.shiftKey){
      e.preventDefault();
      if(e.repeat)return;
      if(!picker.hidden){
        const button=picker.querySelector('[aria-selected="true"]');
        if(button)mention(button.dataset.at);
        else highlight(0);
      }else send();
    }
  };
  $("chFind").oninput=()=>{sidebar();list.scrollTop=0};
  $("chFind").onkeydown=list.onkeydown=e=>moveChoice(e,$("chFind"),list,"button:enabled");
  $("chWho").onchange=e=>as(e.target.value,room?.id);
  $("chatBtn").onclick=()=>{
    if(!data||box.open)return;
    contacts=false;
    box.showModal();
    as("user",null,true);
  };
  function engage(e){
    if(e.target.closest("#chCatch,[data-usage]"))return;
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
