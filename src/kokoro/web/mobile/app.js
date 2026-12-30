"use strict";
(()=>{
const $=id=>document.getElementById(id);
const main=$("main"), input=$("msg");
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const icon=id=>'<svg class="ico" aria-hidden="true"><use href="#'+id+'"/></svg>';
const roles=[["decision_sid","决策分身",4],["patrol_sid","巡检",2],["owner_sid","Worker",3],["parent_sid","分叉",1]];
const relation=a=>roles.find(([field])=>a[field]);
const role=a=>relation(a)?.[1]||"主会话";
const parent=a=>a[relation(a)?.[0]];
const av=a=>'<span class="avatar c'+(relation(a)?.[2]||0)+'">'+esc(Array.from(a.name)[0])+'</span>';
const statuses={idle:"空闲",running:"运行中",queued:"排队中",waiting:"待审批",unknown:"待核对",unconfirmed:"未确认",completed:"已完成",sending:"投递中",failed:"失败",interrupted:"已中断",cancelled:"已取消"};
const status=state=>Object.hasOwn(statuses,state)?statuses[state]:"未知";
window.mobileUI={icon,av,esc,status,role,parent};
const dot=a=>'<i class="dot '+(a.state==="running"?"running":a.state==="idle"?"":"waiting")+'"></i>';
const labels=["对话","并排看","协作星图","Goal"];
const templates=["现在进展怎么样？","继续推进，完成后告诉我。","把验收结果和剩余问题整理一下。"];
const drafts=new Map(),pending=new Map();
let writable=!window.KoKoRo,agents=[],tab=0,sequence=0,timer,version,historyVersion,font=15;
const initial=new URLSearchParams(location.hash.slice(1));
const api=window.mobileRequest,cache=window.mobileCache;
let key=initial.get("key"),sid=initial.get("agent");
if(location.hash)history.replaceState(null,"",location.pathname);
if(!cache)try{
  if(key)sessionStorage.setItem("mobile-key",key);
  else key=sessionStorage.getItem("mobile-key");
  sid=sid||sessionStorage.getItem("mobile-agent");
}catch{}
const current=()=>agents.find(a=>a.sid===sid);
function notice(text=""){
  $("notice").textContent=text;
  $("notice").hidden=!text;
}
let offline=!!cache,locked=false,synced=0,view=0,live=0,records=[],more=false;
const older=document.createElement("button");
older.id="older";
function offlineBanner(){
  $("offline").hidden=!offline||!current();
  if(!offline)return;
  const time=synced?new Date(synced*1000).toLocaleString("zh-CN",{
    month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false
  })+" 同步":"暂无同步记录";
  $("offline").innerHTML=icon("refreshIcon")+"离线只读 · "+esc(time)+" · 重连";
}
const nearEnd=()=>main.scrollHeight-main.scrollTop-main.clientHeight<36;
function follow(){
  main.scrollTop=main.scrollHeight;
  $("latest").hidden=true;
}
main.addEventListener("scroll",()=>{$("latest").hidden=!!tab||nearEnd()});
function resize(){
  const atEnd=nearEnd();
  input.style.height="auto";
  input.style.height=input.scrollHeight+"px";
  $("send").disabled=!writable||!current()||!input.value.trim();
  if(!tab&&atEnd)follow();
}
function showFrame(goal){
  const a=current(),g=a?.goal;
  $("who").innerHTML=tab?"<b>"+labels[tab]+"</b>":a?"<b>"+esc(a.name)+"</b>"+dot(a)+"<small>"+status(a.state)+"</small>":"KoKoRo";
  if(!writable&&a)$("who").insertAdjacentHTML("beforeend","<small>只读</small>");
  $("goalStrip").hidden=offline||!!tab||!g;
  if(g){
    const count=Math.min(100,Number(g.count)||0),done=Number(g.done)||0;
    const segments=Math.min(20,count);
    $("goalStrip").innerHTML='<div class="line"><span class="lav">Goal</span><b>'+esc(goal?.objective||a.name)+'</b><span class="right lav">'+
      (g.incomplete?"进度待核对":(g.paused?"已暂停 · ":"")+done+" / "+count)+'</span>'+icon("chevron")+'</div>'+
      '<div class="progress">'+Array.from({length:segments},(_,i)=>'<i class="'+(i<count&&i<Math.floor(done*segments/count)?"done":"")+'"></i>').join("")+'</div>';
  }
  $("compose").hidden=!!tab||!a||!writable;
  if(pending.has(sid))for(const button of main.querySelectorAll(".retrySend"))button.disabled=!writable;
  $("tabs").hidden=offline||!a;
  if(cache)offlineBanner();
  for(const b of $("tabs").children)b.toggleAttribute("aria-current",+b.dataset.tab===tab);
}
function longText(el,value,n){
  const text=String(value||"");
  if(el.value===text)return;
  // Stream into the existing text nodes, including an already expanded answer.
  const old=el.value||"";
  const appended=text.startsWith(old);
  el.value=text;
  if(!el.firstChild)el.append(document.createTextNode(""));
  if(!appended)el.firstChild.data=text.slice(0,n);
  else if(old.length<n)el.firstChild.appendData(text.slice(old.length,n));
  let more=el.lastElementChild;
  if(text.length<=n){more?.remove();return}
  if(!more){
    el.insertAdjacentHTML("beforeend",'<details class="moreText"><summary>展开全文 '+icon("chevron")+'</summary></details>');
    more=el.lastElementChild;
    more.append(document.createTextNode(text.slice(n)));
  }else if(appended)more.lastChild.appendData(text.slice(old.length));
  else more.lastChild.data=text.slice(n);
}
const messageTime=new Intl.DateTimeFormat("zh-CN",{hour12:false,hour:"2-digit",minute:"2-digit"});
function steps(el,m){
  const items=m.steps||[];
  const split=m.state==="running"?Math.max(0,items.length-3):items.length;
  const list=rows=>'<ul>'+rows.map(s=>'<li>'+esc(s)+'</li>').join("")+'</ul>';
  const open=el.querySelector("details")?.open;
  const earlier=split?'<details><summary>'+icon("listIcon")+
    (split<items.length?"较早步骤":"执行步骤")+' · '+split+icon("chevron")+'</summary>'+list(items.slice(0,split))+'</details>':"";
  el.innerHTML=earlier+(split<items.length?list(items.slice(split)):"");
  el.hidden=!items.length;
  if(open&&split)el.firstElementChild.open=true;
}
function row(el,m,a){
  const old=el.message;
  if(old===m&&el.agent===a.name)return;
  el.message=m;
  if(!old)el.innerHTML='<div class="bubble"></div><div class="sent"></div>';
  if(!old||m.body!==old.body)longText(el.firstElementChild,m.body,380);
  if(!old||old.state!==m.state||old.ts!==m.ts||old.sender!==m.sender||
     old.timer_id!==m.timer_id||old.reply_to!==m.reply_to){
    const t=m.ts?messageTime.format(new Date(m.ts*1000)):"";
    const from=m.timer_id?"触发器":m.sender==="user"?"你":(m.reply_to?"回信 · ":"来自 ")+m.sender;
    el.children[1].textContent=from+" · "+t+" · "+status(m.state);
  }
  const answer=m.output||(!m.steps?.length&&m.state==="running"?"正在处理…":"");
  let reply=el.children[2];
  if(!answer&&!m.steps?.length&&!m.activity){
    reply?.remove();
    el.agent=a.name;
    return;
  }
  const fresh=!reply;
  if(fresh){
    reply=document.createElement("div");
    reply.className="reply";
    reply.innerHTML='<div class="who"></div><div class="answer"></div><div class="steps" hidden></div>'+
      '<details class="activity" hidden><summary>'+icon("cliIcon")+'执行详情 '+icon("chevron")+'</summary><pre></pre></details>';
    el.append(reply);
  }
  const [who,output,progress,activity]=reply.children;
  if(fresh||el.agent!==a.name)who.innerHTML=av(a)+'<b>'+esc(a.name)+'</b>';
  el.agent=a.name;
  longText(output,answer,1200);
  if(fresh||old.state!==m.state||old.steps?.length!==m.steps?.length||
     m.steps?.some((step,i)=>step!==old.steps[i]))steps(progress,m);
  if(fresh||m.activity!==old.activity){
    activity.hidden=!m.activity;
    activity.lastElementChild.textContent=m.activity||"";
  }
}
function chat(rows,prepend=false){
  const a=current(),atEnd=!prepend&&(nearEnd()||!main.childElementCount);
  const outbox=pending.get(sid);
  if(!rows.length&&!outbox){
    main.innerHTML='<div id="empty">'+av(a)+'<b>'+esc(a.name)+'</b><small>'+
      (offline?"本机暂未保存此会话的消息":"消息会发送到电脑上的真实会话")+'</small></div>';
    return;
  }
  const top=prepend&&main.getBoundingClientRect().top;
  const anchor=prepend&&[...main.children].find(el=>el.dataset.key&&el.getBoundingClientRect().bottom>top);
  const offset=anchor&&anchor.getBoundingClientRect().top;
  // Reuse stable rows and keep open details when a running answer changes.
  $("empty")?.remove();
  const old=new Map([...main.children].filter(el=>el.dataset.key).map(el=>[el.dataset.key,el]));
  const articles=rows.map((m,i)=>{
    if(outbox?.has(m.id)){
      outbox.get(m.id).el.remove();
      outbox.delete(m.id);
      if(!outbox.size)pending.delete(sid);
    }
    const id=String((cache&&m.record)||m.id||m.ts+":"+i);
    const el=old.get(id)||document.createElement("article");
    old.delete(id);
    if(!el.message)el.dataset.key=id;
    row(el,m,a);
    return el;
  });
  for(const el of old.values())el.remove();
  if(more&&!older.isConnected)main.prepend(older);
  if(!more)older.remove();
  let next=more?older.nextElementSibling:main.firstElementChild;
  for(const el of articles){
    if(el===next)next=el.nextElementSibling;
    else main.insertBefore(el,next);
  }
  if(anchor?.isConnected)main.scrollTop+=anchor.getBoundingClientRect().top-offset;
  if(atEnd)follow();
  else $("latest").hidden=nearEnd();
}

// Keep only the pages opened by the reader in the DOM. The native store owns the full history.
function pageOfMessages(page,before){
  const rows=page.messages;
  const ids=new Set(rows.map(m=>m.record));
  const kept=records.filter(m=>!ids.has(m.record));
  const at=before?kept.findIndex(m=>m.record===before):kept.length;
  if(at<0)return;
  records=[...kept.slice(0,at),...rows,...kept.slice(at)];
  if(!at)more=page.has_more;
  older.disabled=false;
  older.textContent="查看更早消息";
  chat(records,!!before);
}
async function readLocal(before){
  const v=view,revision=live;
  try{
    const data=await api({action:"cache-read",sid,before,limit:30});
    if(v!==view||tab||locked||(!before&&revision!==live))return;
    synced=Math.max(synced,data.synced_at||0);
    offlineBanner();
    if(before&&!data.messages.length&&!data.complete){
      older.textContent=offline?"更早消息尚未同步":"正在同步更早消息…";
      return;
    }
    pageOfMessages(data,before);
  }catch(e){
    if(v===view)notice("无法读取本机记录 · 点此重试");
  }finally{
    if(v===view)older.disabled=false;
  }
}
older.onclick=()=>{
  older.disabled=true;
  readLocal(records[0]?.record);
};
function disconnected(error){
  cache.stop();
  offline=true;
  writable=false;
  historyVersion=version=null;
  if(tab){
    tab=0;
    initChat();
    if(current())readLocal();
  }
  showFrame();
  resize();
  cache.progress();
  if(!current())main.textContent="等待电脑连接 · 如已解除，请重新登录";
  notice(!current()?error+" · 点此重连":"");
}
if(cache){
  cache.lock=error=>{
    ++sequence;
    clearTimeout(timer);
    locked=true;
    closeSheet();
    agents=[];
    drafts.clear();
    pending.clear();
    tab=0;
    initChat();
    disconnected(error);
    if(!document.hidden)timer=setTimeout(refresh,3000);
  };
  cache.saved=(id,before,page,saved)=>{
    if(id!==sid||tab)return;
    synced=saved.synced_at;
    if(page.delta){
      live++;
      if(page.reset){records=[];more=false}
      if(page.full_page){
        if(nearEnd()&&records.length<=30&&page.messages.length>=30)records=[];
        pageOfMessages(page);
      }else{
        // Status changes can affect an earlier row. Update it in place, never
        // move it behind a later queued message.
        const changed=new Map(page.messages.map(m=>[m.record,m]));
        records=records.map(m=>{
          const newer=changed.get(m.record);
          changed.delete(m.record);
          return newer||m;
        });
        records.push(...changed.values());
        if(nearEnd()&&records.length>90){records=records.slice(-60);more=true}
        chat(records);
      }
      return;
    }
    if(!before)return;
    // A new tail can be separated from the visible older pages by a gap.
    const at=records.findIndex(m=>m.record===before);
    if(at>0)pageOfMessages(page,before);
    if(at===0)older.textContent="查看更早消息";
  };
  cache.progress=()=>{
    const label=$("syncProgress");
    if(!label)return;
    label.textContent=offline?"离线 · 仅显示已保存的消息":cache.status||"当前电脑端不支持历史同步";
    label.disabled=!cache.retry;
  };
}
let connecting;
async function refresh(poll=false){
  clearTimeout(timer);
  const n=++sequence;
  if(!key&&!window.KoKoRo){
    main.textContent="请从电脑重新连接 KoKoRo Mobile。";
    return;
  }
  try{
    let initialState,home;
    if(!current()||offline){
      const list=cache?await (connecting??=api({action:"list"}).finally(()=>{connecting=null})):await api({action:"list"});
      if(n!==sequence)return;
      cache?.connect(list);
      const previous=current();
      agents=list.agents.filter(a=>!a.closed_at);
      if(!agents.length){
        if(cache&&list.history_sync===1)cache.sync(agents,"");
        throw Error("请先在电脑上创建会话");
      }
      sid=(current()||agents.find(a=>a.name==="手机试用")||agents[0]).sid;
      if(!tab&&list.initial_sid===sid)initialState=list;
      else home=list;
      if(!previous||previous.sid!==sid)initChat();
    }
    const extras=tab?window.mobilePanels.request(tab,agents,sid):{};
    const incremental=cache?.delta&&!tab;
    const next=incremental?await cache.pull(sid,true,poll?version:null):
      initialState||await api({action:"state",sid,...extras,panel_only:!!(tab&&cache?.delta),state_version:poll?version:null,history_version:tab?null:historyVersion});
    if(n!==sequence)return;
    notice();
    const atEnd=cache&&!tab&&nearEnd();
    if(cache){
      const changed=offline||writable!==next.writable;
      locked=offline=false;
      writable=next.writable===true;
      if(changed&&!next.agents){showFrame();resize()}
    }else if(typeof next.writable==="boolean"&&writable!==next.writable){
      writable=next.writable;
      showFrame();
      if(writable)resize();
    }
    if(next.unchanged)return;
    const sameView=incremental&&!next.agents;
    if(sameView)next.agents=agents;
    if(!Array.isArray(next.agents))throw Error("会话数据暂不可用");
    agents=next.agents.filter(a=>!a.closed_at);
    if(!current()){select(agents[0]?.sid);return}
    if(!sameView){
      version=next.view_version||next.state_version;
      showFrame(next.goal);
    }
    if(cache){
      if(!sameView)resize();
      if(next.history_sync===1)cache.sync(agents,sid,tab?null:next,home);
      else cache.stop();
    }
    if(incremental)return;
    if(tab)window.mobilePanels.render(tab,{...next,agents,selectedSid:sid},{select,refresh,api});
    else{
      historyVersion=next.history_version;
      if(next.messages){
        live++;
        if(cache&&next.history_sync===1){
          // On a cold start, keep a single recent page. Never discard pages opened by the reader.
          if(atEnd&&records.length<=30&&next.messages.length>=30)records=[];
          pageOfMessages(next);
        }
        else{
          records=[];
          more=false;
          chat(next.messages);
        }
        if(atEnd)follow();
      }
    }
  }catch(e){
    if(n!==sequence)return;
    version=null;
    if(cache)return disconnected(e.message);
    if(window.KoKoRo){
      closeSheet();
      writable=false;
      agents=[];
      input.value="";
      showFrame();
      $("latest").hidden=true;
      main.textContent="等待电脑连接 · 如已解除，请重新登录";
    }
    notice(e.message+" · 点此重连");
  }finally{
    if(n===sequence&&!document.hidden)timer=setTimeout(()=>refresh(true),current()?.state==="running"?1200:3000);
  }
}
function initChat(){
  ++view;
  records=[];
  more=false;
  synced=0;
  if(!cache)try{sessionStorage.setItem("mobile-agent",sid)}catch{}
  input.value=drafts.get(sid)||"";
  input.placeholder="给"+(current()?.name||"Agent")+"发消息…";
  historyVersion=version=null;
  main.replaceChildren();
  if(!tab&&current()&&pending.has(sid))for(const item of pending.get(sid).values())main.append(item.el);
  main.scrollTop=0;
  $("latest").hidden=true;
  showFrame();
  resize();
  notice();
}
async function select(target,nextTab=0){
  if(offline&&nextTab)return;
  if(cache&&target&&target!==sid)api({action:"cache-select",sid:target}).catch(()=>{});
  tab=nextTab;
  sid=target;
  initChat();
  if(cache&&!tab&&current()){
    const n=++sequence;
    clearTimeout(timer);
    await readLocal();
    if(n!==sequence)return;
  }
  refresh();
}
input.oninput=()=>{drafts.set(sid,input.value);resize()};
function uuid(){
  return crypto.randomUUID?.()||Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
}
function delivery(item,state,reason=""){
  const labels={sending:"发送中",sent:"已发送",failed:"发送失败",unknown:"待核对"};
  item.el.dataset.delivery=state;
  item.status.textContent="你 · "+labels[state]+(reason?" · "+reason:"");
  item.retry.hidden=state!=="failed"&&state!=="unknown";
  item.retry.disabled=!writable;
}
async function transmit(item){
  const a=current();
  if(!writable||!a||tab||pending.get(a.sid)?.get(item.id)!==item||item.busy||item.el.dataset.delivery==="sent")return;
  item.busy=true;
  delivery(item,"sending");
  try{
    const result=await api({action:"send",sid:a.sid,name:a.name,text:item.text,request_id:item.request});
    delivery(item,result.ok&&result.id===item.id?"sent":"unknown");
  }catch(e){
    delivery(item,e.rejected===true?"failed":"unknown",e.message);
  }
  item.busy=false;
  // A poll may have already reconciled this message, even after a timeout.
  if(sid===a.sid&&!tab&&pending.get(sid)?.has(item.id))refresh();
}
$("send").onclick=()=>{
  const text=input.value;
  if(!writable||tab||!current()||!text.trim())return;
  const request=uuid(),id="phone-"+request.replaceAll("-","");
  const el=document.createElement("div");
  el.innerHTML='<div class="bubble"></div><div class="delivery">'+
    '<span role="status"></span><button class="retrySend">重试</button></div>';
  longText(el.firstElementChild,text,380);
  const item={id,request,text,el,status:el.querySelector('[role="status"]'),retry:el.querySelector("button")};
  if(!pending.has(sid))pending.set(sid,new Map());
  pending.get(sid).set(id,item);
  item.retry.onclick=()=>transmit(item);
  drafts.delete(sid);
  input.value="";
  input.style.height="auto";
  $("send").disabled=true;
  $("empty")?.remove();
  main.append(el);
  transmit(item);
  follow();
};
function tree(){
  const q=$("filter").value.trim().toLowerCase(),seen=new Set(),children=new Map(),nodes=[];
  const ids=new Set(agents.map(a=>a.sid));
  for(const a of agents){
    const id=parent(a);
    const k=!q&&ids.has(id)?id:null;
    if(!children.has(k))children.set(k,[]);
    children.get(k).push(a);
  }
  function visit(a,depth=0){
    if(seen.has(a.sid))return;
    seen.add(a.sid);
    if(a.name.toLowerCase().includes(q)){
      nodes.push('<button data-agent="'+esc(a.sid)+'" style="--indent:'+Math.min(depth,3)*17+'px" class="agent '+(depth?"":"root ")+(a.sid===sid?"active":"")+'">'+av(a)+
        '<span><b>'+esc(a.name)+'</b><small>'+role(a)+' · '+status(a.state)+(drafts.get(a.sid)?" · 草稿":"")+'</small></span><span class="right">'+dot(a)+'</span></button>');
    }
    for(const child of children.get(a.sid)||[])visit(child,depth+1);
  }
  for(const a of children.get(null)||[])visit(a);
  for(const a of agents)visit(a);
  $("tree").innerHTML=nodes.join("")||'<p class="muted">没有匹配的会话</p>';
}
function closeSheet(){
  $("shade").hidden=true;
  $("sheet").replaceChildren();
}
function sheet(title,html,drawer=false){
  $("sheet").className=drawer?"drawer":"";
  $("sheet").innerHTML='<div class="line"><b>'+title+'</b><button data-act="close" aria-label="收起" class="plain right">'+icon("close")+'</button></div>'+html;
  $("shade").hidden=false;
}
function options(act){
  if(act==="tree"){
    const progress=cache?'<button id="syncProgress" data-act="retry" disabled></button>':"";
    sheet('<span class="line brand">'+icon("logo")+'KoKoRo</span>',progress+'<input id="filter" type="search" placeholder="搜索 '+agents.length+' 个会话" aria-label="搜索会话"><div id="tree"></div>',true);
    cache?.progress();
    $("filter").oninput=tree;
    tree();
    $("tree").querySelector(".active")?.scrollIntoView({block:"center"});
  }
  if(act==="template")sheet("常用消息",templates.map((s,i)=>'<button class="option" data-pick="'+i+'">'+icon("pencil")+s+'</button>').join(""));
  if(act==="font")sheet("对话字号",[14,15,17,19].map(n=>'<button class="option" data-font="'+n+'" style="font-size:'+n+'px">'+n+' px　预览对话'+(font===n?icon("check"):"")+'</button>').join(""));
  if(act==="retry")refresh();
  if(act==="latest")follow();
}
$("tabs").innerHTML=labels.map((label,i)=>'<button data-tab="'+i+'">'+icon(["chat","boardIcon","stars","decisionIcon"][i])+(i===2?"星图":label)+'</button>').join("");
document.addEventListener("click",e=>{
  if(e.target===$("shade"))return closeSheet();
  const btn=e.target.closest("button");
  if(!btn||main.contains(btn)||btn.id==="send")return;
  const {act,agent,tab:t,pick,font:f}=btn.dataset;
  closeSheet();
  if(act)return options(act);
  if(f){
    const atEnd=nearEnd();
    font=Number(f);
    $("app").style.setProperty("--size",f+"px");
    if(!tab&&atEnd)follow();
    return;
  }
  if(pick!=null){input.value+=(input.value?"\n":"")+templates[pick];input.dispatchEvent(new Event("input"));input.focus();return}
  if(agent)select(agent);
  else if(t!=null)select(sid,Number(t));
});
document.onkeydown=e=>{if(e.key==="Escape")closeSheet()};
document.addEventListener("visibilitychange",()=>{if(document.hidden)clearTimeout(timer);else refresh()});
window.addEventListener("online",()=>{cache?.stop();refresh()});
if(cache)window.addEventListener("offline",()=>{
  if(locked)return;
  ++sequence;
  clearTimeout(timer);
  disconnected("网络不可用");
  if(!document.hidden)timer=setTimeout(refresh,3000);
});
document.title="KoKoRo Mobile";
async function start(){
  if(cache){
    const n=sequence;
    try{
      const list=await api({action:"cache-list"});
      if(n!==sequence)return;
      cache.restore(list);
      agents=list.agents.filter(a=>!a.closed_at);
      if(agents.length){
        sid=agents.find(a=>a.sid===list.sid)?.sid||agents[0].sid;
        initChat();
        await readLocal();
      }
    }catch{} // An unavailable cache must not prevent an online login.
    if(n!==sequence)return;
  }
  refresh();
}
start();
})();
