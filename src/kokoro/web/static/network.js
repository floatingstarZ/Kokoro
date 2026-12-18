"use strict";
// Search and navigation use the existing network snapshot.
let expandedSid="",focusSid="",teamSid="",dueOnly=false,layoutKey="",points,zoom=1,panX=0,panY=0;
let linkKind="",showRelations=false;
function teamMembers(agents,root){
  const workers=new Map();
  for(const a of agents)for(const parent of [a.owner_sid,a.patrol_sid]){
    if(!parent)continue;
    if(!workers.has(parent))workers.set(parent,[]);
    workers.get(parent).push(a.sid);
  }
  // Set iteration visits newly added descendants once, even for cyclic imports.
  const members=new Set([root.sid]);
  for(const sid of members)for(const child of workers.get(sid)||[])members.add(child);
  return agents.filter(a=>members.has(a.sid));
}
// Size the cells for the complete star, name and status.
// Reserve extra rows or columns around a dense selection while keeping peers in view.
function constellation(agents,neighbors){
  const sky=$("atlas"),center=focusSid||teamSid;
  const key=JSON.stringify([sky.clientWidth,sky.clientHeight,teamSid,focusSid,
    agents.map(a=>[a.sid,a.name,sourceSid(a)]),focusSid&&[...neighbors].sort()]);
  if(key===layoutKey)return points;
  layoutKey=key;
  const scale=teamSid&&sky.clientWidth>600?1.15:1;
  const w=Math.max(1,sky.clientWidth)/scale,h=Math.max(1,sky.clientHeight)/scale;
  sky.setAttribute("viewBox",[-w/2,-h/2,w,h].join(" "));
  points=new Map(agents.map(a=>[a.sid,{id:a.sid,name:a.name,children:[]}]));
  for(const a of agents){
    const parent=points.get(sourceSid(a));
    if(parent){
      parent.children.push(a.sid);
      points.get(a.sid).parent=parent.id;
    }
  }
  if(!points.size)return points;

  const aspect=w<600&&points.size>24?1.16:1.48;
  let cols,rows,dx,dy;
  function grid(count){
    let best=0;
    for(let x=1;x<=count+1;x+=center?2:1){
      let y=Math.ceil(count/x);
      if(center&&y%2===0)y++;
      const score=Math.min(w/x/aspect,h/y);
      if(score>best){best=score;cols=x;rows=y}
    }
    dx=Math.min(w/cols,240);dy=Math.min(h/rows,166);
  }
  grid(points.size);
  const spanX=center&&dx<108?3:1,spanY=center&&dy<75?3:1;
  if(spanX*spanY>1)grid(points.size+spanX*spanY-1);
  sky.classList.toggle("dense",dy<78||dx<94);
  const slots=[];
  for(let row=0;row<rows;row++)for(let col=0;col<cols;col++){
    const x=col-(cols-1)/2,y=row-(rows-1)/2;
    if(center&&Math.abs(x)<spanX/2&&Math.abs(y)<spanY/2&&(x||y))continue;
    slots.push({x:x*dx,y:y*dy});
  }
  function place(id,anchor){
    const n=points.get(id);
    if(!n||n.x!=null)return;
    const distance=s=>((s.x-anchor.x)/dx)**2+((s.y-anchor.y)/dy)**2;
    let index=0;
    for(let i=1;i<slots.length;i++)if(distance(slots[i])<distance(slots[index]))index=i;
    const slot=slots.splice(index,1)[0],central=id===center;
    const width=dx*(central?Math.min(cols,spanX):1),height=dy*(central?Math.min(rows,spanY):1);
    const state=height>=96&&width>=100?18:0;
    const size=Math.max(1,Math.min(central?16:14,height*.35,width/3.55));
    const gap=height>70?7:height<34?2.25:3.5;
    const r=Math.max(1,Math.min(central?28:n.children.length?23:19,width*.35,(height-size-state-gap-3)/2));
    n.x=slot.x;n.y=slot.y-(size+gap+state)/2;
    n.r=r;n.size=size;n.labelY=r+gap+size*.83;n.state=state;
    n.width=width;
    // The caption is clickable too. Leave the space beside the core for edge hits.
    n.hitWidth=Math.min(width-1,height-.5,Math.max(24,2*r+6));
    n.hitY=Math.max(-n.hitWidth/2,slot.y-n.y-(height-.5)/2);
    n.hitHeight=n.hitWidth/2-n.hitY;
  }
  // Pack each family together. A chosen agent gets its direct contacts first.
  const origin={x:0,y:0};
  if(center)place(center,origin);
  if(focusSid)for(const sid of neighbors)place(sid,origin);
  const visited=new Set(),families=[];
  const hubs=[...points.values()].sort((a,b)=>b.children.length-a.children.length);
  if(center)hubs.unshift(points.get(center));
  for(const hub of hubs){
    if(visited.has(hub))continue;
    const family=new Set([hub]);
    for(const n of family){
      visited.add(n);
      for(const id of n.children)family.add(points.get(id));
      if(n.parent)family.add(points.get(n.parent));
    }
    families.push(family);
  }
  const across=Math.min(families.length,Math.ceil(Math.sqrt(families.length*cols/rows)));
  const down=Math.ceil(families.length/across);
  families.forEach((family,i)=>{
    const seed={x:((i%across+.5)/across-.5)*w,y:((Math.floor(i/across)+.5)/down-.5)*h};
    for(const n of family){
      place(n.id,seed);
      for(const id of n.children)place(id,n);
      if(n.parent)place(n.parent,n);
    }
  });
  fitStarLabels([...points.values()],getComputedStyle(sky).fontFamily);
  return points;
}
function fitStarLabels(nodes,font){
  const measure=document.createElement("canvas").getContext("2d"),labels=new Map();
  function clip(name,{size,width}){
    measure.font=`600 ${size}px ${font}`;
    const chars=Array.from(name);
    let label=name;
    for(let len=chars.length-1;len>=0&&measure.measureText(label).width>width-6;len--){
      const head=len>1?Math.max(1,Math.floor(len*.4)):0;
      label=chars.slice(0,head).join("")+(width<58?"·":"…")+chars.slice(chars.length-len+head).join("");
    }
    return label;
  }
  // Match a larger, centered star against its peers at the same width.
  const cell=nodes.reduce((a,b)=>a.width<b.width?a:b);
  for(const n of nodes){
    n.label=clip(n.name,n);
    const key=n.width>cell.width?clip(n.name,cell):n.label;
    if(!labels.has(key))labels.set(key,[]);
    labels.get(key).push(n);
  }
  // Shorten each ambiguous name against the entire set, including already
  // distinct labels. Prefer characters that rule out the most alternatives.
  const names=nodes.map(n=>Array.from(n.name));
  for(const group of labels.values())for(const n of group){
    if(group.length===1||n.label===n.name)continue;
    const name=Array.from(n.name),keep=[];
    let rest=names;
    while(rest.length>1){
      let best=rest,index=-1;
      for(let j=0;j<name.length&&best.length>1;j++){
        const same=rest.filter(s=>s[j]===name[j]);
        if(same.length<best.length){best=same;index=j}
      }
      if(index<0)break;
      keep.push(index);
      rest=best;
    }
    if(!keep.length)continue;
    keep.sort((a,b)=>a-b);
    measure.font=`600 ${n.size}px ${font}`;
    const start=keep[0],mark=n.width<58?"·":"…";
    const compact=keep.map((j,k)=>(k&&j>keep[k-1]+1?"·":"")+name[j]).join("");
    for(const label of [compact,keep.map(j=>name[j]).join("")]){
      if(measure.measureText(label).width<=n.width-4){n.label=label;break}
    }
    for(let end=name.length;end>keep.at(-1);end--){
      const label=(start?mark:"")+name.slice(start,end).join("")+(end<name.length?mark:"");
      if(measure.measureText(label).width<=n.width-6){n.label=label;break}
    }
  }
  for(const n of nodes){
    measure.font=`600 ${n.size}px ${font}`;
    n.labelWidth=measure.measureText(n.label).width+4;
  }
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
  $("netSpace").hidden=true;
  replace("netCounts",`<b>${nodes.length}</b> Subagents <b>${nodes.filter(n=>n.state==="running").length}</b> 运行中`);
  replace("inspector",`<div class="starActions"><b>${esc(agent.name)}</b><button id="toggleNative" aria-expanded="true">收起子代理</button></div>
    <p>Codex · ${snapshot?.running?"本轮":"最近一轮"} · 仅显示有创建记录的子代理</p>`);
  const directory=nodes.length>4?`<h3>全部子代理 · 点击定位</h3>`+nodes.map(n=>
    `<button class="nativeChange" data-state="${n.state}" data-locate="${n.id}">
      <strong>${nativeLabel(n.id)}</strong><span>${nativeStates[n.state]}</span></button>`).join(""):"";
  replace("traffic",directory+`<h3>最近变化</h3>`+(changes.map(e=>`<div class="nativeChange" data-state="${e.state}">
    <time>${time(e.at/1000)}</time><strong>${nativeLabel(e.id)}</strong><span>${nativeStates[e.state]}</span></div>`).join("")||
    '<div class="netEmpty">暂无可核实的子代理事件，旧版服务可能不提供此数据。</div>'));
  $("verifyMail").hidden=true;
  $("netHint").textContent=(snapshot?.limited?"记录不完整 · ":"")+"最近 12 次变化 · 仅本次服务收到的原生事件";
}
const starRoles={
  ownership:["owner","负责人","Worker"],fork:["parent","分叉自","分叉"],
  decision:["decision","主 Agent","KoKoRo 分身"],patrol:["patrol","巡检对象","目标巡检"]
};
const validStarId=s=>typeof s==="string"&&s.length>0&&s.trim()===s;
const openStar=a=>validStarId(a.sid)&&!a.closed_at&&a.state!=="closed";
const starStatus=a=>states[a.state]&&a.state!=="unknown"?stateText(a):"未知";
const liveMail=m=>["queued","sending","running"].includes(m.state);
function mailKind(m,from,to){
  if(m.reply_to)return from?.patrol_sid&&from.patrol_sid===to?.sid?"巡检报告":"回信";
  return m.return_result?"委托":"消息";
}
// Historical names may belong to a different Agent now. Keep only endpoint
// IDs for messages still in this Space's current window. Never join on names.
const mailRoutes=new Map();
function noteRoute({id,sender_sid,target_sid},summary=false){
  const prior=mailRoutes.get(id);
  if(prior===null)return;
  const ids=[sender_sid,target_sid].map(s=>validStarId(s)?s:"");
  if(ids.some((sid,i)=>sid&&prior?.pair[i]&&sid!==prior.pair[i])){
    mailRoutes.set(id,null);
    return true;
  }
  // Refresh replaces the previous summary. Only an explicit lookup for this
  // ID can fill a gap, never a formerly present SID or an Agent's name.
  const fields=summary?ids:prior.fields;
  const proof=fields.every(Boolean)?null:summary?prior?.proof:ids;
  const pair=proof?fields.map((s,i)=>s||proof[i]):fields;
  const changed=!prior||pair.some((s,i)=>s!==prior.pair[i]);
  mailRoutes.set(id,{fields,proof,pair});
  return changed;
}
function networkMail(byId){
  const rows=new Map();
  for(const m of data.flow||[]){
    if(m.sender==="user"||m.timer_id)continue;
    const id=validStarId(m.id)?m.id:"";
    if(id)noteRoute(m,true);
    if(!rows.has(id))rows.set(id||m,{...m,id});
  }
  for(const id of mailRoutes.keys())if(!rows.has(id))mailRoutes.delete(id);
  return Array.from(rows.values(),m=>{
    const route=mailRoutes.get(m.id);
    const [sender,target]=route?.pair||[];
    const from=byId.get(sender),to=byId.get(target);
    const issue=!m.id?"缺少消息 ID":route===null?"身份冲突":
      !sender||!target?"身份待核实":!from||!to?"身份未知":"";
    return {...m,from,to,issue};
  });
}
function starRelations(open,byId,mail,due){
  const links=[];
  for(const a of open)for(const [kind,[key]] of Object.entries(starRoles)){
    const sid=a[key+"_sid"];
    if(sid&&sid!==a.sid)links.push({kind,from:byId.get(sid),to:a});
  }
  const signals=new Map();
  for(const m of mail){
    if(m.state==="cancelled")continue;
    const {from,to}=m;
    if(!from||!to||from===to)continue;
    const pair=JSON.stringify([from.sid,to.sid]);
    if(!signals.has(pair))signals.set(pair,{kind:"signal",from,to,types:new Set(),count:0});
    const link=signals.get(pair);
    const type=mailKind(m,from,to);
    link.types.add(type);
    link.count++;
    if(due(m)){
      link.due=(link.due||0)+1;
      (link.dueTypes??=new Set()).add(type);
    }
    link.moving||=liveMail(m);
  }
  return [...links,...signals.values()];
}
function relationName(link,incoming){
  if(link.types){
    if(linkKind==="due"&&link.due)return [...link.dueTypes].join(" / ")+(link.due>1?" "+link.due+" 条":"")+" · 待回信";
    const type=[...link.types].join(" / ");
    if(link.count===1)return type+(link.due?" · 待回信":"");
    return type+" "+link.count+" 条"+(link.due?" · "+link.due+" 条待回信":"");
  }
  const [,source,target]=starRoles[link.kind];
  if(incoming==null)return (link.kind==="fork"?"来源":source)+" → "+target;
  return incoming?source:target;
}
function drawRelations(links,chosen,root){
  $("relationCount").textContent=links.length;
  $("relationTab").setAttribute("aria-pressed",showRelations);
  $("relations").hidden=!showRelations;
  $("traffic").hidden=showRelations;
  for(const button of $("network").querySelectorAll(".netKey button")){
    button.setAttribute("aria-pressed",button.dataset.kind===linkKind);
  }
  if(!showRelations)return replace("relations","");
  const outside=a=>a&&root&&!points.has(a.sid);
  const endpoint=a=>a?`<button data-go="${esc(a.sid)}">${esc(a.name)}</button>`:"<span>未知</span>";
  replace("relations",links.map(link=>{
    const {from,to,kind}=link;
    const start=`<div class="relationRow" data-kind="${link.due?"due":kind}" data-from="${esc(from?.sid)}" data-to="${esc(to?.sid)}">`;
    if(!chosen)return start+`<small>${relationName(link)}</small><div>${endpoint(from)}<i>→</i>${endpoint(to)}</div></div>`;
    const incoming=to===chosen,other=incoming?from:to;
    return start+`<button ${other?'data-go="'+esc(other.sid)+'"':"disabled"}>
      <small>${incoming?"←":"→"} ${relationName(link,incoming)}</small>
      <span>${esc(other?.name||"未知")}${outside(other)?"<em>团队外</em>":""}</span>${other?icon("chevron"):""}</button></div>`;
  }).join("")||'<div class="netEmpty">当前范围内没有此类可核实的关系</div>');
  $("netHint").textContent=chosen?"→ 当前发出　← 指向当前 · 点按定位"+(root?"，团队外将退出聚焦":""):"箭头从来源指向目标 · 点击连线或姓名定位";
}
function starCurve(a,b,kind,i,total){
  const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1;
  // Give parallel roles and opposite directions separate arcs, including their tips.
  const lane=total===1?(kind==="signal"?1:.4):
    (i%2?-1:1)*(1+Math.floor(i/2))*(a.id<b.id?1:-1);
  const bend=lane*Math.min(len*.21,48);
  const x=(a.x+b.x)/2-dy/len*bend,y=(a.y+b.y)/2+dx/len*bend;
  // Approach from the side when a straight arrow would end under the name.
  function side(n){
    if(!dx){
      const track=Math.floor(i/2),offset=Math.min(a.width,b.width)*(.6-.1*track);
      return {x:n.x+Math.sign(x-n.x)*offset,y:n.y+track*(y-n.y)*.4};
    }
    if(y<=n.y||Math.abs(n.x-x)>=1.3*(y-n.y))return {x,y};
    return {x:n.x+Math.sign(x-n.x||dx)*Math.min(Math.max(n.labelWidth,n.hitWidth)*.75,len*.65),y:n.y};
  }
  const start=side(a),tip=side(b),box=$("atlas").viewBox.baseVal;
  // The cubic stays inside the convex hull of its endpoints and controls.
  for(const p of [start,tip]){
    p.x=Math.max(box.x+2,Math.min(p.x,box.x+box.width-2));
    p.y=Math.max(box.y+2,Math.min(p.y,box.y+box.height-2));
  }
  const end=(b.r+Math.min(5,b.r*.25))/(Math.hypot(b.x-tip.x,b.y-tip.y)||1);
  return `M${a.x} ${a.y} C${start.x} ${start.y} ${tip.x} ${tip.y} ${b.x+(tip.x-b.x)*end} ${b.y+(tip.y-b.y)*end}`;
}
function drawStars(agents,links,chosen){
  const neighbors=new Set();
  const pairs=new Map(),lit=new Set([focusSid]);
  for(const link of links){
    const a=link.from?.sid,b=link.to?.sid;
    if(!a||!b)continue;
    if(chosen&&(a===focusSid||b===focusSid))neighbors.add(a===focusSid?b:a);
    if(!matchesRelation(link))continue;
    const pair=JSON.stringify([a,b].sort());
    if(!pairs.has(pair))pairs.set(pair,[]);
    pairs.get(pair).push(link);
  }
  const map=constellation(agents,neighbors);
  const paths=[],targets=[];
  for(const group of pairs.values())group.forEach((link,i)=>{
    const {from,to,kind}=link,a=map.get(from.sid),b=map.get(to.sid);
    if(!a||!b)return;
    const bright=!chosen||from===chosen||to===chosen;
    if(bright){lit.add(a.id);lit.add(b.id)}
    const path=starCurve(a,b,kind,i,group.length);
    const label=`${from.name} → ${to.name} · ${relationName(link)}`;
    const type=kind+(link.due?" due":"")+(link.moving?" moving":"");
    const id="starLink"+paths.length;
    paths.push(`<path id="${id}" data-kind="${kind}" data-from="${esc(a.id)}" data-to="${esc(b.id)}" class="${type}${bright?"":" faded"}" d="${path}" marker-end="url(#tip)"><title>${esc(label)}</title></path>`);
    // Hit areas sit behind the painted curves and stars, never over another visible target.
    if(bright)targets.push(`<use class="edgeHit" href="#${id}"/>`);
    if(bright&&link.moving)paths.push(`<circle class="packet" r="4"><animateMotion dur="2.5s" repeatCount="indefinite" path="${path}"/></circle>`);
  });
  const dots=agents.map(a=>{
    const n=map.get(a.sid),hub=n.children.length>0,busy=a.state==="running",r=n.r;
    const tone=a.decision_sid?"twin":a.patrol_sid?"patrol":a.owner_sid?"worker":a.parent_sid?"branch":hub?"hub":"single";
    const state=starStatus(a),label=a.name+" · "+state;
    const dim=(chosen||linkKind)&&!lit.has(a.sid);
    return `<g class="star ${tone}${busy?" busy":""}${dim?" faded":""}" transform="translate(${n.x} ${n.y})" data-star="${esc(a.sid)}" tabindex="0" role="button" aria-pressed="${a===chosen}" aria-label="${esc(label)}">
      <title>${esc(label)}</title>
      <rect x="${-n.hitWidth/2}" y="${n.hitY}" width="${n.hitWidth}" height="${n.hitHeight}" fill="transparent"/>
      ${busy&&r>=15?`<circle class="pulse" r="${r+5}"/>`:""}
      <circle class="rim" r="${r+Math.min(4,r*.2)}"/><circle class="core" r="${r}"/>
      <text class="letter" y="${Math.min(6,r*.33)}" style="font-size:${Math.min(19,r*1.02)}px">${esc(Array.from(a.name)[0]?.toUpperCase())}</text>
      <circle class="light" cx="${r*.78}" cy="${-r*.78}" r="${Math.min(5,r*.27)}" fill="${busy?"#54ffd4":a.state==="idle"?"#798ca7":a.state==="failed"?"#ff8796":"#ffc56d"}"/>
      <rect class="caption" x="${-n.labelWidth/2}" y="${n.labelY-n.size}" width="${n.labelWidth}" height="${n.size*1.25}" rx="3"/>
      <text class="starName" style="font-size:${n.size}px" y="${n.labelY}">${esc(n.label)}</text>
      ${n.state&&a.state!=="idle"?`<text class="starState" y="${n.labelY+n.state}">${esc(state)}</text>`:""}</g>`;
  });
  replace("orbits",`<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10Z" fill="context-stroke"/></marker></defs>`+targets.join("")+paths.join("")+dots.join(""));
}
function matchesRelation(link){
  return !linkKind||link.kind===linkKind||linkKind==="due"&&link.due;
}
// Remember only stable IDs and the relation filter for a reload in this tab.
let viewKey="",savedView="",lastNetworkData;
function networkView(){
  const key="atlas:"+data.cwd;
  if(key!==viewKey){
    viewKey=key;
    mailRoutes.clear();
    const stored=sessionStorage.getItem(key);
    let view;
    try{view=JSON.parse(stored)}catch{}
    for(const [id,pair] of Object.entries(view?.checked||{})){
      if(pair===null)mailRoutes.set(id,null);
      else if(Array.isArray(pair)&&pair.length===2&&pair.every(validStarId))mailRoutes.set(id,{pair,proof:pair});
    }
    teamSid=view?.team||"";
    focusSid=view?.star||"";
    linkKind=[...Object.keys(starRoles),"signal","due"].includes(view?.kind)?view.kind:"";
    showRelations=!!(focusSid||linkKind);
    savedView=stored;
  }
}
function rememberNetwork(){
  const checked=[];
  for(const [id,route] of mailRoutes){
    if(route===null||route.proof?.every(Boolean))checked.push([id,route?.proof||null]);
  }
  const value=teamSid||focusSid||linkKind||checked.length?
    JSON.stringify({team:teamSid,star:focusSid,kind:linkKind,checked:Object.fromEntries(checked)}):null;
  if(value===savedView)return;
  if(value)sessionStorage.setItem(viewKey,value);
  else sessionStorage.removeItem(viewKey);
  savedView=value;
}
function drawNetwork(){
  if(!data||$("network").hidden)return;
  networkView();
  const open=data.agents.filter(openStar);
  const byId=new Map(open.map(a=>[a.sid,a]));
  const root=byId.get(teamSid);
  if(teamSid&&!root)clearTeam();
  const agents=root?teamMembers(open,root):open;
  const members=new Set(agents);
  const chosen=agents.find(a=>a.sid===focusSid);
  if(focusSid&&!chosen)resetSelection();
  const allMail=networkMail(byId);
  const mail=allMail.filter(m=>!root||members.has(m.from)&&members.has(m.to));
  const answered=new Set(allMail.filter(m=>m.id).map(m=>m.reply_to));
  const due=m=>m.id&&(m.reply_to?["queued","sending"].includes(m.state):
    m.return_result&&liveMail(m)&&!m.answered&&!answered.has(m.id));
  const related=mail.filter(m=>!chosen||m.from===chosen||m.to===chosen);
  const waiting=related.filter(due);
  const online=agents.filter(a=>a.state==="running").length;
  $("emptyMap").hidden=!!agents.length;
  document.title="协作星图 · KoKoRo";
  $("mapTitle").textContent=root?"团队 · "+root.name:"协作星图";
  $("mapTitle").title=$("mapTitle").textContent;
  $("netSpace").hidden=!!root;
  $("netSpace").textContent=data.cwd.split("/").pop();
  if(lastNetworkData!==data){
    lastNetworkData=data;
    $("netLive").className="";
    $("netLive").textContent="实时连接";
  }
  if(!chosen||chosen.sid!==expandedSid)expandedSid="";
  if(!expandedSid&&$("network").classList.contains("nativeMode"))resetMap();
  $("network").classList.toggle("nativeMode",!!expandedSid);
  rememberNetwork();
  updateReturn();
  if(expandedSid){
    $("atlas").classList.remove("dense");
    $("relations").hidden=true;
    $("traffic").hidden=false;
    return drawNative(chosen);
  }
  const links=starRelations(open,byId,allMail,due);
  const inScope=links.filter(l=>!root||members.has(l.from)&&members.has(l.to));
  // A team's traffic and edges stay internal. Mark external hops explicitly in the directory.
  const incident=chosen?links.filter(l=>l.from===chosen||l.to===chosen):inScope;
  $("patrolKey").hidden=linkKind!=="patrol"&&!incident.some(l=>l.kind==="patrol")&&!agents.some(a=>a.patrol_sid);
  replace("netCounts",`<b>${agents.length}</b> Agents <b>${online}</b> 运行中 <b>${mail.filter(due).length}</b> 待回信`);
  const info=chosen?[starStatus(chosen),
    ...incident.filter(l=>l.to===chosen&&l.kind!=="signal").map(l=>starRoles[l.kind][1]+" "+(l.from?.name||"未知")),
    chosen.patrol_due&&("下次巡检 "+stamp(chosen.patrol_due))].filter(Boolean).join(" · "):"";
  replace("inspector",chosen?`<div class="starActions"><b>${esc(chosen.name)}</b>
    <button id="unfocus" aria-label="清除筛选">×</button></div>
    <p title="${esc(info)}">${esc(info)}</p><div class="starActions">
    ${chosen===root?"":'<button id="focusTeam" title="只看当前 Agent 及其下属 Worker 和巡检">聚焦团队</button>'}
    ${chosen.patrol_sid?"":'<button id="toggleNative" aria-expanded="false">原生子代理</button>'}</div>`:"");
  drawStars(agents,inScope,chosen);
  if(!$("starResults").hidden)searchStars();
  $("dueCount").textContent=waiting.length;
  $("allMail").setAttribute("aria-pressed",!showRelations&&!dueOnly);
  $("dueMail").setAttribute("aria-pressed",!showRelations&&dueOnly);
  const list=dueOnly?waiting:related;
  const empty=root&&agents.length===1?"暂无可见 Worker，新增后会自动显示":
    (root||chosen)&&allMail.some(m=>m.issue)?"当前范围内尚无已核实的"+(dueOnly?"待回信":"消息"):
    dueOnly?"当前范围内没有待回信":"当前范围内没有协作消息";
  replace("traffic",list.map(m=>{
    const state=states[m.state]||"未知";
    const {from,to,issue}=m;
    const sender=issue?m.sender||"未知":from.name,target=issue?m.name||"未知":to.name;
    const label=!due(m)?state:m.reply_to?"回信"+state:issue?"待回信 · "+state:sender+" 等待 "+target+" 回信 · "+state;
    const route=!issue&&m.state!=="cancelled"?`data-from="${esc(from.sid)}" data-to="${esc(to.sid)}"`:"";
    return `<button data-result="${esc(m.id)}" ${m.id?"":"disabled"} ${route} class="letterRow ${due(m)?"pending":m.reply_to?"reply":""}${issue?" unverified":""}">
      <span class="postmark">${m.reply_to?"↩ ":"↗ "}${mailKind(m,from,to)}${issue?" · "+issue:""}</span><time title="${esc(stamp(m.ts))}">${time(m.ts)}</time>
      <span class="pair">${issue?"记录名 · ":""}${esc(sender)} <i>→</i> ${esc(target)}</span>
      <span class="excerpt">${esc(m.preview)}</span><span class="delivery">${esc(label)}</span></button>`;
  }).join("")||`<div class="netEmpty">${empty}</div>`);
  const windowLabel=data.network?"全图最近 40 条及未结束任务":"最近 20 条记录";
  $("netHint").textContent=root?"组内消息 · 范围为"+windowLabel:windowLabel+" · 点击查看详情";
  drawRelations(incident.filter(matchesRelation),chosen,root);
  const action=$("verifyMail"),seeking=showRelations?linkKind==="due":dueOnly;
  const pending=allMail.find(m=>(m.issue==="身份待核实"||m.issue==="身份冲突")&&(!seeking||due(m)));
  const target=showRelations&&seeking&&waiting[0];
  action.hidden=!target&&(!pending||!root&&!chosen&&!showRelations);
  if(target){
    action.dataset.mode="due";
    action.textContent="查看待回信 "+waiting.length;
    action.value=target.id;
    $("netHint").textContent="按发送方向显示 · 点姓名定位";
  }else if(pending){
    // A pre-SID server may still provide team evidence on explicit request.
    const legacy=root&&!seeking&&allMail.every(m=>!("sender_sid" in m||"target_sid" in m));
    action.dataset.mode=legacy?"legacy":seeking?"globalDue":"global";
    action.textContent=legacy?"核实团队消息":seeking?"查看全图待核实回信":"查看全图待核实消息";
    action.value=pending.id;
    $("netHint").textContent=action.hidden?"点击消息详情，按消息 ID 核实身份":"部分消息身份待核实";
  }
}
function traceRelation(row){
  for(const path of $("orbits").querySelectorAll("path[data-from]")){
    path.classList.toggle("traced",!!row&&path.classList.contains(row.dataset.kind||"signal")&&
      row.dataset.from===path.dataset.from&&row.dataset.to===path.dataset.to);
  }
  for(const node of $("orbits").querySelectorAll(".star")){
    node.classList.toggle("traced",!!row&&[row.dataset.from,row.dataset.to].includes(node.dataset.star));
  }
}
for(const id of ["traffic","relations"]){
  const highlight=e=>traceRelation(e.target.closest(".letterRow,.relationRow"));
  $(id).addEventListener("focusin",highlight);
  $(id).addEventListener("focusout",()=>traceRelation(null));
  $(id).onpointerover=highlight;
  $(id).onpointerleave=()=>traceRelation(document.activeElement.closest(".letterRow,.relationRow"));
}
const starSearch=$("starSearch"),starResults=$("starResults");
function closeStarSearch(){
  starResults.hidden=true;
  starSearch.setAttribute("aria-expanded","false");
  starSearch.removeAttribute("aria-activedescendant");
  starSearch.value="";
  starResults.scrollTop=0;
  starResults.querySelector('[aria-selected="true"]')?.removeAttribute("aria-selected");
}
function searchStars(){
  const query=starSearch.value.trim().toLowerCase();
  const matches=(data?.agents||[]).filter(a=>openStar(a)&&
    (a.name.toLowerCase().includes(query)||a.sid.toLowerCase().includes(query)));
  const rank=a=>{
    const name=a.name.toLowerCase();
    if(a.sid.toLowerCase()===query)return 0;
    return name===query?1:name.startsWith(query)?2:3;
  };
  matches.sort((a,b)=>rank(a)-rank(b));
  const exactSid=matches.length&&rank(matches[0])===0;
  const showSid=exactSid||new Set(matches.map(a=>a.name)).size<matches.length;
  const active=starResults.querySelector('[aria-selected="true"]')?.dataset.go;
  replace("starResults",matches.map((a,i)=>`<div id="starOption${i}" role="option" data-go="${esc(a.sid)}">
      <span>${esc(a.name)}</span><small>${exactSid?(i?"名称匹配 · ":"完整 SID · "):""}${teamSid&&!points?.has(a.sid)?"团队外 · ":""}${esc(starStatus(a))}</small>
      ${showSid?"<code>"+esc(a.sid)+"</code>":""}
    </div>`).join("")||'<div role="status">未找到匹配的 Agent</div>');
  starResults.hidden=false;
  starSearch.setAttribute("aria-expanded","true");
  selectResult(Math.max(0,matches.findIndex(a=>a.sid===active)),!active);
}
function selectResult(index,scroll=true){
  const options=starResults.querySelectorAll("[data-go]");
  if(!options.length){starSearch.removeAttribute("aria-activedescendant");return}
  const option=options[(index+options.length)%options.length];
  starResults.querySelector('[aria-selected="true"]')?.setAttribute("aria-selected","false");
  option.setAttribute("aria-selected","true");
  starSearch.setAttribute("aria-activedescendant",option.id);
  if(scroll)option.scrollIntoView({block:"nearest"});
}
starSearch.onfocus=starSearch.onclick=searchStars;
starSearch.oninput=()=>{
  starResults.querySelector('[aria-selected="true"]')?.removeAttribute("aria-selected");
  searchStars();
};
starSearch.onblur=closeStarSearch;
starSearch.onkeydown=e=>{
  if(e.isComposing)return;
  const item=starResults.querySelector('[aria-selected="true"]');
  if(e.key==="Escape"){e.preventDefault();starSearch.blur()}
  if(e.key==="Enter"&&item){e.preventDefault();locateStar(item.dataset.go)}
  if(e.key==="ArrowDown"||e.key==="ArrowUp"){
    e.preventDefault();
    selectResult([...starResults.children].indexOf(item)+(e.key==="ArrowDown"?1:-1));
  }
};
starResults.onmousedown=e=>e.preventDefault();
starResults.onclick=e=>{
  const option=e.target.closest("[data-go]");
  if(option)locateStar(option.dataset.go);
};
function updateReturn(){
  $("showAll").hidden=!(teamSid||focusSid||linkKind||showRelations||dueOnly||zoom!==1||panX||panY);
}
function resetSelection(keepKind=false){
  focusSid=expandedSid="";
  if(!keepKind)linkKind="";
  showRelations=false;
  $("inspector").scrollTop=$("relations").scrollTop=$("traffic").scrollTop=0;
  resetMap();
}
function clearTeam(){
  teamSid="";
  dueOnly=false;
  resetSelection();
}
function locateStar(id,alongEdge=false){
  if(!data?.agents.some(a=>a.sid===id&&openStar(a)))return;
  starSearch.blur();
  if(teamSid&&!points?.has(id))teamSid="";
  resetSelection(alongEdge);
  focusSid=id;
  showRelations=true;
  drawNetwork();
  $("atlas").querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
}
function selectStar(id){
  if(id&&focusSid!==id)return locateStar(id,true);
  resetSelection();
  drawNetwork();
}
function edgeAt(target){
  return target.matches(".edgeHit")?$(target.getAttribute("href").slice(1)):target.closest("path[data-to]");
}
$("orbits").onpointerover=e=>{
  const path=edgeAt(e.target);
  if(path)traceRelation(path);
};
$("orbits").onpointerout=e=>{if(edgeAt(e.target))traceRelation(null)};
let dragged=false;
$("atlas").onclick=e=>{
  if(dragged||expandedSid)return;
  const edge=edgeAt(e.target);
  if(edge)return locateStar(edge.dataset.to===focusSid?edge.dataset.from:edge.dataset.to,true);
  selectStar(e.target.closest("[data-star]")?.dataset.star||"");
};
$("atlas").onkeydown=e=>{
  if(e.target.dataset.star&&["Enter"," "].includes(e.key)){
    e.preventDefault();selectStar(e.target.dataset.star);
    $("atlas").querySelector('[data-star="'+CSS.escape(e.target.dataset.star)+'"]')?.focus();
  }
};
$("showAll").onclick=()=>{clearTeam();drawNetwork()};
$("relations").onclick=e=>{
  const button=e.target.closest("[data-go]");
  if(button)locateStar(button.dataset.go,true);
};
$("network").querySelector(".netKey").onclick=e=>{
  const button=e.target.closest("[data-kind]");
  if(!button)return;
  linkKind=button.dataset.kind;
  showRelations=true;
  $("relations").scrollTop=0;
  drawNetwork();
};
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
for(const id of ["relationTab","allMail","dueMail"])$(id).onclick=()=>{
  showRelations=id==="relationTab";
  if(!showRelations)dueOnly=id==="dueMail";
  $("traffic").scrollTop=0;
  drawNetwork();
};
$("verifyMail").onclick=async e=>{
  const button=e.currentTarget,mode=button.dataset.mode,id=button.value;
  if(mode!=="legacy"){
    if(mode!=="due")clearTeam();
    showRelations=false;
    dueOnly=mode==="due"||mode==="globalDue";
    drawNetwork();
    $("traffic").querySelector(`[data-result="${CSS.escape(id)}"]`)?.focus();
    return;
  }
  const root=teamSid,key=viewKey;
  const current=()=>root===teamSid&&viewKey===key&&!$("network").hidden&&!expandedSid;
  button.disabled=true;
  try{
    const team=await api({action:"team",sid:root});
    if(!current())return;
    const members=new Set(team.members.map(a=>a.sid));
    if(!members.has(root)||!Array.isArray(team.messages))throw Error();
    for(const m of team.messages){
      if(mailRoutes.has(m.id)&&members.has(m.sender_sid)&&members.has(m.target_sid))noteRoute(m);
    }
    drawNetwork();
  }catch{
    if(current())$("netHint").textContent="核实失败，请重试";
  }finally{button.disabled=false}
};
$("traffic").onclick=async e=>{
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
  const key=viewKey,id=button.dataset.result,disputed=mailRoutes.get(id)===null;
  await openResult(source,"network");
  if($("resultMain")?.record?.id!==id||!$("dialog").open||key!==viewKey)return;
  // Clear a conflict only on a new, explicit read matching both current endpoints.
  if(disputed&&mailRoutes.get(id)===null){
    const matches=data.flow.filter(m=>m.id===id);
    if(matches.length===1&&["sender_sid","target_sid"].every(k=>
      validStarId(matches[0][k])&&matches[0][k]===$("resultMain").record[k])){
      mailRoutes.delete(id);
      drawNetwork();
    }
  }
  // The reader checks IDs and loads related cards asynchronously. Reuse
  // only the records it displays in this dialog, without another request.
  const seen=new WeakSet();
  function sync(){
    const links=$("resultLinks");
    if(!links||key!==viewKey||!$("dialog").open)return;
    let changed=false;
    function take(id,record){
      if(!record||record.id!==id||!mailRoutes.has(id)||seen.has(record))return;
      seen.add(record);
      if(noteRoute(record))changed=true;
    }
    take(links.dataset.message,$("resultMain").record);
    for(const b of links.querySelectorAll("button[data-result]"))take(b.dataset.result,b.nextElementSibling?.record);
    if(changed)drawNetwork();
  }
  const cards=new MutationObserver(sync);
  cards.observe($("fields"),{childList:true,subtree:true});
  $("dialog").addEventListener("close",()=>cards.disconnect(),{once:true});
  sync();
};
function moveMap(step=0){
  zoom=Math.max(.55,Math.min(expandedSid?16:3,zoom+step));
  $("orbits").setAttribute("transform",`translate(${panX} ${panY}) scale(${zoom})`);
  $("fit").textContent=Math.round(zoom*100)+"%";
  updateReturn();
}
$("zoomIn").onclick=()=>moveMap(.25);
$("zoomOut").onclick=()=>moveMap(-.25);
function resetMap(){zoom=1;panX=panY=0;moveMap()}
$("fit").onclick=resetMap;
$("atlas").onpointerdown=e=>{
  dragged=false;
  if(e.button!==0)return;
  const scale=$("atlas").getScreenCTM().a,x=panX-e.clientX/scale,y=panY-e.clientY/scale;
  $("atlas").onpointermove=m=>{
    if(m.pointerId!==e.pointerId||!m.buttons||Math.hypot(m.clientX-e.clientX,m.clientY-e.clientY)<3)return;
    // In dense views there may be almost no background left to grab.
    if(!dragged)$("atlas").setPointerCapture(e.pointerId);
    dragged=true;
    panX=x+m.clientX/scale;panY=y+m.clientY/scale;moveMap();
  };
  $("atlas").onpointerup=$("atlas").onpointercancel=()=>$("atlas").onpointermove=null;
};

new ResizeObserver(()=>{
  if(data&&data===lastNetworkData&&!$("network").hidden&&!expandedSid)drawNetwork();
}).observe($("atlas"));

document.addEventListener("auxclick",e=>{
  const sid=e.target.closest("button.agent")?.dataset.sid;
  if(e.button===1&&sid)openTab(sid);
});
