"use strict";

// Keep just the chosen SIDs per project. Previews live in the ordinary state response.
let watchKey, watching=new Set();
const watchOpen=()=>$("dialog").open&&$("watchPanel");
function watchRequest(){
  return watchOpen()&&watching.size?{watch:[...watching]}:{};
}
function loadWatch(){
  watchKey="kokoro:watch:"+data.cwd;
  let ids;
  try{ids=JSON.parse(localStorage.getItem(watchKey))}catch{}
  watching=new Set(Array.isArray(ids)?ids.filter(s=>typeof s==="string").slice(0,4):[]);
}
function watchChoices(){
  const q=$("watchFilter").value.trim().toLowerCase();
  const rows=data.agents.filter(a=>a.name.toLowerCase().includes(q));
  replace("watchList",rows.map(a=>
    `<label><input type="checkbox" value="${esc(a.sid)}"><span title="${esc(a.name)}">${esc(a.name)}</span>
    <i class="dot ${esc(a.state)}" title="${esc(stateText(a))}"></i></label>`
  ).join("")||'<p class="hint">暂无匹配的会话</p>');
  for(const input of $("watchList").querySelectorAll("input")){
    input.checked=watching.has(input.value);
    input.disabled=!input.checked&&watching.size===4;
  }
  $("watchTotal").textContent=watching.size+" / 4";
}
function watchSummary(m,loading){
  if(m===null)return "此会话暂无独立消息";
  if(!m)return loading?"正在读取…":"当前后台未提供摘要，请升级后重启服务。";
  return `<div class="watchMeta">${esc(messageSource(m))} · ${stamp(m.ts)} · ${esc(states[m.state]||m.state)}</div>
    <p class="watchQuestion">${esc(m.body)}</p>
    ${m.activity?`<div class="watchActivity">${esc(m.activity)}</div>`:""}
    <p>${esc(m.output||(m.state==="running"?"等待输出…":""))}</p>`;
}
function renderWatch(loading=false){
  if(!watchKey)loadWatch();
  for(const sid of watching)if(!data.bySid.has(sid))watching.delete(sid);
  replace("watchCount",String(watching.size||""));
  if(!watchOpen())return;
  watchChoices();
  replace("watchStatus",loading?"正在读取…":"只读 · 点名称在新标签页打开记录");
  const ids=[...watching];
  // Keep every button and scroll container stable while the other cards stream.
  replace("watchCards",ids.map((sid,i)=>`<section class="watchCard">
    <button type="button" id="watchHead${i}" data-watch="${esc(sid)}" title="在新标签页打开记录"
        aria-label="在新标签页查看${esc(data.bySid.get(sid).name)}的记录"></button>
    <div class="watchBody" id="watchBody${i}"></div></section>`).join("")||
    '<p class="hint">勾选最多 4 个会话，并排查看当前任务和最新答复。</p>');
  ids.forEach((sid,i)=>{
    const a=data.bySid.get(sid),m=data.watch?.[sid],body=$("watchBody"+i);
    replace("watchHead"+i,`${avatar(a.name)}<span><b>${esc(a.name)}</b>${status(a)}</span>${icon("openTab")}`);
    const follow=m?.state==="running"&&atBottom(body);
    replace(body.id,watchSummary(m,loading));
    if(follow)body.scrollTop=body.scrollHeight;
  });
}
function watchOffline(){
  if(watchOpen())replace("watchStatus","连接中断，摘要可能已过期");
}
function updateWatch(){
  renderWatch(true);
  if(watchOpen())refresh();
}
$("dialog").addEventListener("close",()=>{
  if(!$("dialog").open)$("watchPanel")?.remove();
});
window.addEventListener("storage",e=>{
  if(!watchKey||e.key!==watchKey&&e.key!==null)return;
  loadWatch();
  updateWatch();
});
$("watchBtn").onclick=()=>{
  if(!data)return;
  if(narrow.matches)document.body.classList.remove("collapsed");
  show("并排看",`<div id="watchPanel">
    <div id="watchPicker">
      <div ${narrow.matches?'tabindex="-1" autofocus':""}><span>选择会话</span><b id="watchTotal"></b></div>
      <input id="watchFilter" type="search" aria-label="筛选会话" placeholder="按名称筛选">
      <div id="watchList"></div>
    </div>
    <div id="watchCards"></div>
  </div><div id="watchStatus" role="status"></div>`,"");
  $("watchFilter").oninput=watchChoices;
  $("watchList").onchange=e=>{
    if(e.target.checked)watching.add(e.target.value);
    else watching.delete(e.target.value);
    try{localStorage.setItem(watchKey,JSON.stringify([...watching]))}
    catch{$("error").textContent="无法保存选择，本页仍可使用。"}
    updateWatch();
  };
  $("watchCards").onclick=e=>{
    const sid=e.target.closest("button")?.dataset.watch;
    if(sid&&watching.has(sid))openTab(sid,0,false);
  };
  updateWatch();
};
