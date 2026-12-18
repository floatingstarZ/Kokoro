"use strict";
// The graph shares the page's state request. Only topology changes move nodes.
let expandedSid="",focusSid="",teamSid="",dueOnly=false,layoutKey="",points,zoom=1,panX=0,panY=0;
function teamMembers(agents,root){
  const workers=new Map();
  for(const a of agents){
    const parent=a.patrol_sid||a.owner_sid;
    if(!parent)continue;
    if(!workers.has(parent))workers.set(parent,[]);
    workers.get(parent).push(a.sid);
  }
  // Set iteration visits newly added descendants once, even for cyclic imports.
  const members=new Set([root.sid]);
  for(const sid of members)for(const child of workers.get(sid)||[])members.add(child);
  return agents.filter(a=>members.has(a.sid));
}
function constellation(agents){
  const compact=innerWidth<620;
  const key=JSON.stringify([compact,teamSid,...agents.map(a=>[a.sid,sourceSid(a)])]);
  if(key===layoutKey)return points;
  layoutKey=key;
  const nodes=agents.map(a=>({id:a.sid,parent:sourceSid(a),children:[]}));
  points=new Map(nodes.map(n=>[n.id,n]));
  for(const n of nodes)points.get(n.parent)?.children.push(n);
  const hubs=nodes.filter(n=>n.children.length>1).sort((a,b)=>b.children.length-a.children.length);
  const outer=nodes.filter(n=>!hubs.includes(n)&&!points.has(n.parent));
  function ring(group,x,y,rx,ry,start){
    group.forEach((n,i)=>{
      if(n.x!=null)return;
      const angle=start+i*2*Math.PI/group.length;
      n.x=x+Math.cos(angle)*rx;
      n.y=y+Math.sin(angle)*ry;
    });
  }
  const size=Math.max(.66,Math.sqrt(nodes.length/17)),w=(compact?794:960)*size,h=(compact?770:640)*size;
  ring(hubs,0,0,hubs.length>1?w*.2:0,hubs.length>1?h*.2:0,3.65);
  for(const hub of hubs)ring(hub.children,hub.x,hub.y,195,160,-1.95);
  const single=outer.length===1&&!hubs.length;
  ring(outer,0,0,single?0:w*.41,single?0:h*.418,-2.42);
  for(const n of nodes){
    if(n.x==null){
      const parent=points.get(n.parent);
      n.x=(parent?.x||0)*.6+53;
      n.y=(parent?.y||0)*.6+87;
    }
  }
  // Separate label boxes and pull forks toward their sources. No animation loop.
  for(let t=0;t<48;t++)for(const [i,n] of nodes.entries()){
    const parent=points.get(n.parent);
    if(parent){
      n.x+=(parent.x-n.x)*.005;
      n.y+=(parent.y-n.y)*.005;
    }
    for(let j=0;j<i;j++){
      const b=nodes[j],x=n.x-b.x||.01,y=(n.y-b.y)*1.24;
      const d=Math.hypot(x,y),f=Math.max(0,174-d)*.25/d;
      n.x+=x*f;n.y+=y*f;b.x-=x*f;b.y-=y*f;
    }
    n.x=Math.max(75-w/2,Math.min(w/2-75,n.x));
    n.y=Math.max(48-h/2,Math.min(h/2-71,n.y));
  }
  let box=[-w/2,-h/2,w,h];
  if(teamSid){
    const xs=nodes.map(n=>n.x),ys=nodes.map(n=>n.y);
    const left=Math.min(...xs),top=Math.min(...ys),right=Math.max(...xs),bottom=Math.max(...ys);
    const width=Math.max(420,right-left+(compact?310:240)),height=Math.max(320,bottom-top+190);
    box=[(left+right-width)/2,(top+bottom-height)/2+15,width,height];
    resetMap();
  }
  $("atlas").setAttribute("viewBox",box.join(" "));
  return points;
}
const nativeStates={...states,pending:"初始化",unknown:"未知"};
function nativeLabel(id){return "Sub · "+id.slice(0,5).toUpperCase()}
function drawNative(agent){
  const snapshot=data.subagents?.sid===agent.sid?data.subagents:null;
  const nodes=snapshot?.nodes||[],changes=snapshot?.changes||[];
  const name=Array.from(agent.name);
  const root={id:"",children:[],label:name.length>12?name.slice(0,11).join("")+"…":agent.name};
  const layout=new Map([["",root]]);
  for(const n of nodes){
    const point={...n,children:[],label:nativeLabel(n.id)};
    layout.set(n.id,point);
    layout.get(n.parent).children.push(point);
  }
  const key=JSON.stringify(["native",agent.sid,nodes.map(n=>[n.id,n.parent])]);
  if(key!==layoutKey){layoutKey=key;resetMap()}
  let leaves=0,depth=0;
  function place(n,level){
    depth=Math.max(depth,level);
    n.y=level*145;
    for(const c of n.children)place(c,level+1);
    n.x=n.children.length?(n.children[0].x+n.children.at(-1).x)/2:leaves++*172;
  }
  place(root,0);
  // Wrap large sibling groups. Route their branches beside the labels.
  const grid=depth===1&&leaves>4;
  if(grid){
    const cols=Math.ceil(Math.sqrt(leaves*1.25));
    root.children.forEach((n,i)=>{n.x=i%cols*153;n.y=140+Math.floor(i/cols)*119});
    leaves=cols;
    root.x=(cols-1)*153/2;
  }
  const w=(leaves-1)*(grid?153:172),h=grid?root.children.at(-1).y:depth*145;
  const width=Math.max(440,w+220),height=Math.max(320,h+170);
  $("atlas").setAttribute("viewBox",[(w-width)/2,(h-height)/2+16,width,height].join(" "));
  const edges=nodes.map(n=>{
    const a=layout.get(n.parent),b=layout.get(n.id),mid=a.y+91;
    const d=grid?`M${a.x} 70 V92 H${b.x-66} V${b.y} H${b.x-27}`:
      `M${a.x} ${a.y+68} C${a.x} ${mid},${b.x} ${mid},${b.x} ${b.y-27}`;
    return `<path class="nativeEdge" data-from="${a.id||esc(agent.sid)}" data-to="${b.id}"
      d="${d}"/>`;
  });
  const stars=Array.from(layout.values(),n=>{
    const state=n.id?nativeStates[n.state]:"KoKoRo Agent";
    return `<g class="nativeNode" data-native="${n.id}" data-state="${n.state||"root"}" transform="translate(${n.x} ${n.y})">
      <title>${esc(n.label)} · ${state}</title>
      ${n.id?'<rect class="core" x="-17" y="-17" width="34" height="34" rx="9" transform="rotate(45)"/><circle r="5" fill="currentColor"/>':
      '<circle class="rim" r="31"/><circle class="core" r="25"/><text class="letter" y="6">'+esc(name[0])+'</text>'}
      <text class="starName" y="43">${esc(n.label)}</text><text y="60">${state}</text></g>`;
  });
  replace("orbits",edges.join("")+stars.join(""));
  $("mapTitle").textContent="原生子代理";
  $("mapTitle").title="原生子代理 · "+agent.name;
  $("netSpace").hidden=$("showAll").hidden=true;
  replace("netCounts",`<b>${nodes.length}</b> Subagents <b>${nodes.filter(n=>n.state==="running").length}</b> 运行中`);
  replace("inspector",`<div class="starActions"><b>${esc(agent.name)}</b><button id="toggleNative" aria-expanded="true">收起子代理</button></div>
    <p>Codex · ${snapshot?.running?"本轮":"最近一轮"} · 仅显示有创建记录的子代理</p>`);
  const directory=nodes.length>4?`<h3>全部子代理 · 点击定位</h3>`+nodes.map(n=>
    `<button class="nativeChange" data-state="${n.state}" data-locate="${n.id}">
      <strong>${nativeLabel(n.id)}</strong><span>${nativeStates[n.state]}</span></button>`).join(""):"";
  replace("traffic",directory+`<h3>最近变化</h3>`+(changes.map(e=>`<div class="nativeChange" data-state="${e.state}">
    <time>${time(e.at/1000)}</time><strong>${nativeLabel(e.id)}</strong><span>${nativeStates[e.state]}</span></div>`).join("")||
    '<div class="netEmpty">暂无可核实的子代理事件，旧版服务可能不提供此数据。</div>'));
  $("netScope").textContent=(snapshot?.limited?"记录不完整 · ":"")+"最近 12 次变化 · 仅本次服务收到的原生事件";
}
function drawNetwork(){
  if(!data||$("network").hidden)return;
  const open=data.agents.filter(a=>!a.closed_at);
  const root=open.find(a=>a.sid===teamSid);
  if(teamSid&&!root)clearTeam();
  const agents=root?teamMembers(open,root):open;
  const byName=new Map(agents.map(a=>[a.name,a.sid]));
  const chosen=agents.find(a=>a.sid===focusSid);
  if(!chosen)focusSid="";
  const mail=(data.flow||[]).filter(m=>m.sender!=="user"&&!m.timer_id&&
    (!root||(byName.has(m.sender)&&byName.has(m.name))));
  $("emptyMap").hidden=!!agents.length;
  const active=m=>["queued","sending","running"].includes(m.state);
  const answered=new Set(mail.map(m=>m.reply_to));
  const due=m=>m.reply_to?["queued","sending"].includes(m.state):
    m.return_result&&active(m)&&!m.answered&&!answered.has(m.id);
  const related=mail.filter(m=>!chosen||m.name===chosen.name||m.sender===chosen.name);
  const waiting=related.filter(due);
  const online=agents.filter(a=>a.state==="running").length;
  document.title="协作星图 · KoKoRo";
  $("mapTitle").textContent=root?"团队 · "+root.name:"协作星图";
  $("mapTitle").title=$("mapTitle").textContent;
  $("showAll").hidden=!root;
  $("netSpace").hidden=!!root;
  $("netSpace").textContent=data.cwd.split("/").pop();
  $("netLive").className="";
  $("netLive").textContent="实时连接";
  if(!chosen||chosen.sid!==expandedSid)expandedSid="";
  if(!expandedSid&&$("network").classList.contains("nativeMode"))resetMap();
  $("network").classList.toggle("nativeMode",!!expandedSid);
  if(expandedSid)return drawNative(chosen);
  const map=constellation(agents);
  $("patrolKey").hidden=!agents.some(a=>a.patrol_sid);
  replace("netCounts",`<b>${agents.length}</b> Agents <b>${online}</b> 运行中 <b>${mail.filter(due).length}</b> 待回信`);
  const links=[],neighbors=new Set([chosen?.sid]);
  function edge(from,to,type,label){
    const a=map.get(from),b=map.get(to);
    if(!a||!b||a===b)return;
    const lit=!chosen||from===chosen.sid||to===chosen.sid;
    if(lit){neighbors.add(from);neighbors.add(to)}
    const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1,x=dx/len,y=dy/len;
    const bend=type.includes("signal")?Math.min(len*.24,105):0;
    const r=b.children.length?39:30;
    const path=`M${a.x} ${a.y} Q${(a.x+b.x)/2-y*bend} ${(a.y+b.y)/2+x*bend} ${b.x-x*r-y*bend*r*2/len} ${b.y-y*r+x*bend*r*2/len}`;
    links.push(`<path data-from="${esc(from)}" data-to="${esc(to)}" class="${type}${lit?"":" faded"}" d="${path}" marker-end="url(#tip)"><title>${esc(label)}</title></path>`);
    if(lit&&type.includes("moving"))links.push(`<circle class="packet" r="4"><animateMotion dur="2.5s" repeatCount="indefinite" path="${path}"/></circle>`);
  }
  for(const a of agents){
    edge(a.decision_sid,a.sid,"decision",a.decision_name+" 的 KoKoRo");
    edge(a.patrol_sid,a.sid,"patrol",a.patrol_name+" 的目标巡检");
    edge(a.owner_sid,a.sid,"ownership",a.owner_name+" 的 Worker");
    edge(a.parent_sid,a.sid,"fork",a.parent_name+" 的分叉");
  }
  // One arrow per direction. Show outstanding work before historical messages.
  const priority=m=>due(m)?2:active(m)?1:0;
  const seen=new Set();
  for(const m of [...mail].sort((a,b)=>priority(b)-priority(a))){
    const from=byName.get(m.sender),to=byName.get(m.name),pair=from+":"+to;
    if(seen.has(pair)||m.state==="cancelled")continue;
    seen.add(pair);
    edge(from,to,"signal"+(due(m)?" due":"")+(active(m)?" moving":""),m.sender+" → "+m.name+" · "+m.preview);
  }
  const dots=agents.map(a=>{
    const n=map.get(a.sid),hub=n.children.length>0,busy=a.state==="running";
    const r=hub?28:21,selected=a===chosen;
    const tone=a.decision_sid?"twin":a.patrol_sid?"patrol":a.owner_sid?"worker":a.parent_sid?"branch":hub?"hub":"single";
    const name=Array.from(a.name),short=name.length>13?name.slice(0,12).join("")+"…":a.name;
    const label=a.name+" · "+stateText(a);
    const state=busy||["waiting","queued","unknown","failed"].includes(a.state)?stateText(a):"";
    return `<g class="star ${tone}${busy?" busy":""}${chosen&&!neighbors.has(a.sid)?" faded":""}" transform="translate(${n.x} ${n.y})" data-star="${esc(a.sid)}" tabindex="0" role="button" aria-pressed="${selected}" aria-label="${esc(label)}">
      <title>${esc(label)}</title>
      ${busy?`<circle class="pulse" r="${r+11}"/>`:""}
      <circle class="rim" r="${r+5}"/><circle class="core" r="${r}"/>
      <text class="letter" y="6">${esc(name[0].toUpperCase())}</text>
      <circle class="light" cx="${r*.78}" cy="${-r*.78}" r="5" fill="${busy?"#54ffd4":a.state==="idle"?"#798ca7":a.state==="failed"?"#ff8796":"#ffc56d"}"/>
      <text class="starName" y="${r+26}">${esc(short)}</text>
      ${state?`<text class="starState" y="${r+45}">${esc(state)}</text>`:""}</g>`;
  });
  replace("orbits",`<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10Z" fill="context-stroke"/></marker></defs>`+links.join("")+dots.join(""));
  const info=chosen?[stateText(chosen),chosen.decision_sid&&("主 Agent "+(chosen.decision_name||"已移除")),
    ...agents.filter(a=>a.decision_sid===chosen.sid).map(a=>"KoKoRo "+a.name),chosen.owner_name&&"负责人 "+chosen.owner_name,chosen.parent_name&&"分叉自 "+chosen.parent_name,
    chosen.patrol_sid&&("巡检对象 "+(chosen.patrol_name||"已移除")),
    chosen.patrol_due&&("下次巡检 "+stamp(chosen.patrol_due)),
    ...agents.filter(a=>a.patrol_sid===chosen.sid).map(a=>"目标巡检 "+a.name),
    ...agents.filter(a=>a.owner_sid===chosen.sid).map(a=>"Worker "+a.name),
    ...agents.filter(a=>a.parent_sid===chosen.sid).map(a=>"分叉 "+a.name)].filter(Boolean).join(" · "):"";
  replace("inspector",chosen?`<div class="starActions"><b>${esc(chosen.name)}</b>
    ${chosen.patrol_sid?"":'<button id="toggleNative" aria-expanded="false">原生子代理</button>'}
    ${root?"":'<button id="focusTeam">聚焦团队</button>'}
    <button id="unfocus" aria-label="清除筛选">×</button></div><p>${esc(info)}</p>`:"");
  $("dueCount").textContent=waiting.length;
  $("allMail").setAttribute("aria-pressed",!dueOnly);
  $("dueMail").setAttribute("aria-pressed",dueOnly);
  const list=dueOnly?waiting:related;
  replace("traffic",list.map(m=>{
    const state=states[m.state]||m.state;
    const report=m.reply_to&&agents.some(a=>a.name===m.sender&&a.patrol_sid===byName.get(m.name));
    const label=!due(m)?state:m.reply_to?"回信"+state:m.sender+" 等待 "+m.name+" 回信 · "+state;
    return `<button data-result="${esc(m.id)}" data-from="${esc(byName.get(m.sender))}" data-to="${esc(byName.get(m.name))}" class="letterRow ${due(m)?"pending":m.reply_to?"reply":""}">
      <span class="postmark">${report?"↩ 巡检报告":m.reply_to?"↩ 回信":m.return_result?"↗ 委托":"↗ 消息"}</span><time title="${esc(stamp(m.ts))}">${time(m.ts)}</time>
      <span class="pair">${esc(m.sender)} <i>→</i> ${esc(m.name)}</span>
      <span class="excerpt">${esc(m.preview)}</span><span class="delivery">${esc(label)}</span></button>`;
  }).join("")||`<div class="netEmpty">${root&&agents.length===1?"暂无可见 Worker，新增后会自动显示":dueOnly?"当前范围内没有待回信":"当前范围内没有协作消息"}</div>`);
  $("netScope").textContent=(data.network?"近期 40 条协作消息及未结束任务":"最近 20 条记录中的协作消息")+" · 点击查看详情";
}
function traceMessage(row){
  for(const path of $("orbits").querySelectorAll(".signal")){
    path.classList.toggle("traced",!!row&&row.dataset.from===path.dataset.from&&row.dataset.to===path.dataset.to);
  }
  for(const node of $("orbits").querySelectorAll(".star")){
    node.classList.toggle("traced",!!row&&[row.dataset.from,row.dataset.to].includes(node.dataset.star));
  }
}
$("traffic").onpointerover=e=>traceMessage(e.target.closest(".letterRow"));
$("traffic").onpointerleave=()=>traceMessage(null);
function selectStar(id){
  focusSid=focusSid===id?"":id;
  $("traffic").scrollTop=0;
  drawNetwork();
}
let dragged=false;
$("atlas").onclick=e=>{
  if(!dragged&&!expandedSid)selectStar(e.target.closest("[data-star]")?.dataset.star||"");
};
$("atlas").onkeydown=e=>{
  if(e.target.dataset.star&&["Enter"," "].includes(e.key)){
    e.preventDefault();selectStar(e.target.dataset.star);
    $("atlas").querySelector('[data-star="'+CSS.escape(e.target.dataset.star)+'"]')?.focus();
  }
};
function clearTeam(){
  teamSid=focusSid="";
  $("traffic").scrollTop=0;
  resetMap();
}
$("showAll").onclick=()=>{clearTeam();drawNetwork()};
$("inspector").onclick=e=>{
  if(e.target.id==="toggleNative"){
    expandedSid=expandedSid?"":focusSid;
    $("traffic").scrollTop=0;
    resetMap();
    drawNetwork();
    $("toggleNative")?.focus();
    refresh();
    return;
  }
  if(e.target.id==="focusTeam")teamSid=focusSid;
  if(e.target.id==="focusTeam"||e.target.id==="unfocus")selectStar("");
};
for(const id of ["allMail","dueMail"])$(id).onclick=()=>{
  dueOnly=id==="dueMail";
  $("traffic").scrollTop=0;
  drawNetwork();
};
$("traffic").onclick=e=>{
  const locate=e.target.closest("[data-locate]");
  if(locate){
    const node=$("orbits").querySelector('[data-native="'+CSS.escape(locate.dataset.locate)+'"]');
    const point=node.transform.baseVal[0].matrix,box=$("atlas").viewBox.baseVal;
    zoom=Math.min(16,Math.max(1.5,1.3/$("atlas").getScreenCTM().a));
    panX=box.x+box.width/2-point.e*zoom;
    panY=box.y+box.height/2-(point.f+18)*zoom;
    moveMap();
    return;
  }
  const button=e.target.closest("[data-result]");
  if(!button)return;
  // The feed can change while status is in flight. Anchor the request to the dialog.
  show("消息详情",'<span id="openingMessage">读取中…</span>',"");
  const source=$("openingMessage");
  source.dataset.result=button.dataset.result;
  openResult(source,"network");
};
function moveMap(step=0){
  zoom=Math.max(.55,Math.min(expandedSid?16:3,zoom+step));
  $("orbits").setAttribute("transform",`translate(${panX} ${panY}) scale(${zoom})`);
  $("fit").textContent=Math.round(zoom*100)+"%";
}
$("zoomIn").onclick=()=>moveMap(.25);
$("zoomOut").onclick=()=>moveMap(-.25);
function resetMap(){zoom=1;panX=panY=0;moveMap()}
$("fit").onclick=resetMap;
$("atlas").onpointerdown=e=>{
  dragged=false;
  if(e.target.closest("[data-star]")||e.button!==0)return;
  const scale=$("atlas").getScreenCTM().a,x=panX-e.clientX/scale,y=panY-e.clientY/scale;
  $("atlas").setPointerCapture(e.pointerId);
  $("atlas").onpointermove=m=>{
    if(Math.hypot(m.clientX-e.clientX,m.clientY-e.clientY)<3)return;
    dragged=true;
    panX=x+m.clientX/scale;panY=y+m.clientY/scale;moveMap();
  };
  $("atlas").onlostpointercapture=()=>$("atlas").onpointermove=null;
};

document.addEventListener("auxclick",e=>{
  const sid=e.target.closest("button.agent")?.dataset.sid;
  if(e.button===1&&sid)openTab(sid);
});
