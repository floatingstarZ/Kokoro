"use strict";

// One key per record so two tabs can save unrelated points without overwriting each other.
// Keep only the locator, timestamps and an optional note. Fetch the text on demand.
const {syncMarks,markStar}=(()=>{
  let prefix,available;
  const points=new Map();
  const keyOf=(sid,record)=>prefix+JSON.stringify([sid,record]);
  const saved=record=>points.size&&points.has(keyOf(selected,record));
  const unavailable="浏览器存储不可用或空间不足，无法保存记忆点。";
  function markStar(m){
    return `<input type="checkbox" class="markStar" aria-label="设为记忆点" title="记忆点 · 在侧栏查看或添加备注" data-ts="${esc(m.ts)}" ${saved(m.record)?"checked":""}>`;
  }
  function reload(){
    points.clear();
    try{
      for(const key of Object.keys(localStorage)){
        if(!key.startsWith(prefix))continue;
        const value=localStorage.getItem(key);
        try{
          const [sid,record]=JSON.parse(key.slice(prefix.length));
          const {ts,at,note}=JSON.parse(value);
          if(typeof sid==="string"&&typeof record==="string"&&typeof note==="string"&&
             Number.isFinite(ts)&&Number.isFinite(at)&&key===keyOf(sid,record))
            points.set(key,{sid,record,ts,at,note});
        }catch{} // Ignore damaged entries individually.
      }
      available=true;
    }catch{available=false}
    $("markCount").textContent=points.size||"";
    for(const star of document.querySelectorAll(".markStar"))
      star.checked=saved(star.closest("article").dataset.record);
    list();
  }
  function syncMarks(){
    const scope="kokoro:mark:"+JSON.stringify(data.replies?.scope||data.shared||data.cwd)+":";
    if(prefix===scope)return list();
    prefix=scope;
    reload();
  }
  window.addEventListener("storage",e=>{
    if(prefix&&(!e.key||e.key.startsWith(prefix)))reload();
  });
  function write(key,value){
    try{
      if(value)localStorage.setItem(key,JSON.stringify(value));
      else localStorage.removeItem(key);
    }catch{
      if($("dialog").open)$("error").textContent=unavailable;
      else notice(unavailable);
      return false;
    }
    reload();
    return true;
  }
  $("historyStack").addEventListener("change",e=>{
    const star=e.target;
    if(!star.matches(".markStar"))return;
    const record=star.closest("article").dataset.record,key=keyOf(selected,record);
    if(star.checked)write(key,{ts:Number(star.dataset.ts),at:Date.now(),note:""});
    else remove(key);
    star.checked=points.has(key);
  });
  function remove(key){
    if(!points.get(key)?.note||confirm("移除这个记忆点和备注？原记录会保留。"))write(key,null);
  }
  function list(){
    const panel=$("markList");
    if(!panel||!$("dialog").open)return;
    const query=$("markQuery").value.trim().toLowerCase();
    const rows=[];
    for(const m of [...points.values()].sort((a,b)=>b.at-a.at)){
      const agent=data.bySid.get(m.sid),name=agent?.name||"会话已移除";
      if(![name,m.note].some(s=>s.toLowerCase().includes(query)))continue;
      const tag=(agent?.closed_at?"已关闭 · ":"")+(m.record.startsWith("base:")?"继承 · ":"");
      rows.push(`<div class="markRow" data-key="${esc(keyOf(m.sid,m.record))}">
        <button type="button" class="markJump" ${agent?"":"disabled"} title="查看原文上下文">
          <b>${esc(m.note||name)}</b><small>${m.note?esc(name)+" · ":""}${tag}${esc(stamp(m.ts))}</small>
        </button>
        <button type="button" class="icon" data-edit aria-label="编辑备注" title="编辑备注">${icon("pencil")}</button>
        <button type="button" class="icon" data-remove aria-label="移除记忆点" title="移除记忆点">${icon("close")}</button>
      </div>`);
    }
    const empty=!available?unavailable:points.size?"找不到匹配的记忆点。":"在记录中点击问答旁的 ☆，下次从这里回到原文。";
    replace("markList",rows.join("")||`<p class="hint">${empty}</p>`);
  }
  $("marksBtn").onclick=()=>{
    if(!data)return;
    if(narrow.matches)document.body.classList.remove("collapsed");
    show("记忆点",`<input id="markQuery" type="search" placeholder="搜索会话名或备注" aria-label="搜索记忆点" autocomplete="off">
      <div id="markList"></div><small>仅保存在此浏览器和地址，不保存对话正文，也不会分享给 Agent。</small>`,"");
    $("markQuery").oninput=list;
    $("markList").onclick=async e=>{
      const button=e.target.closest("button");
      if(!button)return;
      const key=button.closest(".markRow").dataset.key,m=points.get(key);
      if(!m)return;
      if(button.hasAttribute("data-remove"))return remove(key);
      if(button.hasAttribute("data-edit")){
        show("记忆点备注",`<label>备注<input name="note" value="${esc(m.note)}" maxlength="80" autocomplete="off" autofocus></label>`,"保存",v=>{
          const current=points.get(key);
          if(current?.at!==m.at||current.note!==m.note)throw Error("记忆点已变化，请重新打开。");
          if(!write(key,{ts:m.ts,at:m.at,note:v.note.trim()}))throw Error(unavailable);
        });
        return;
      }
      $("dialog").close();
      if(selected!==m.sid||inCLI||!transcript){
        $("search").value="";
        selectAgent(m.sid);
        inCLI=false;
        replyFocus=0;
        await refresh();
      }
      if(selected===m.sid&&transcript&&!inCLI&&!$("dialog").open)openMarkedRecord(m);
    };
    list();
  };
  return {syncMarks,markStar};
})();
