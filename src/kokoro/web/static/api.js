"use strict";
async function api(body) {
  const r = await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-KoKoRo":"1","X-Space-Key":sessionStorage.getItem("space-key")||""},body:JSON.stringify({...body,cwd:data?.cwd})}).catch(cause=>{
    throw Object.assign(new Error(cause.message,{cause}),{name:"NetworkError"});
  });
  const result = await r.json().catch(cause=>{
    throw Object.assign(new Error("HTTP "+r.status+" · "+cause.message,{cause}),{status:r.status});
  });
  if(!r.ok) throw Object.assign(Error(result.error || "HTTP "+r.status), {code:result.code,status:r.status});
  return result;
}
function notice(msg){
  $("notice").textContent=msg;
  $("notice").hidden=!msg;
}
// Capture the document and its own static responses once, before the timing buffer fills.
const pageBuild=new Map();
window.addEventListener("load",()=>{
  for(const type of ["navigation","resource"]){
    for(const entry of performance.getEntriesByType(type)){
      const hash=entry.serverTiming?.find(metric=>metric.name==="kokoro")?.description;
      if(hash)pageBuild.set(new URL(entry.name).pathname,hash);
    }
  }
});
function pageMatches(files){
  if(!files?.["/"])return null;
  let known=true;
  for(const [path,hash] of Object.entries(files)){
    if(!pageBuild.has(path))known=false;
    else if(pageBuild.get(path)!==hash)return false;
  }
  return known?true:null;
}
function versionReport(info,legacy){
  const page=pageMatches(info?.page), backend=info?.backend_match;
  const synced=page&&backend;
  const version=legacy?data.web_version:info?.version;
  const git=info?.git;
  const head=git?git.head+(git.dirty?" · 含本地改动":""):"无提交信息";
  const title=synced?"页面和后台已同步":backend===false?"后台需要重启":
    page===false?"本页需要刷新":"暂时无法确认";
  const advice=legacy?"旧后台未提供启动信息。升级后请保存草稿，等任务空闲再重启服务，重新打开各页。":
    synced?"与本机文件一致，无需刷新或重启。":
    backend===false?"仅刷新不会加载后台更新。请先保存各页草稿，等任务空闲再重启服务，然后按新地址打开各页。":
    page===false?"请保存本页草稿后刷新。"+(backend?"后台无需重启。":"后台状态未知，刷新后请再检查。"):
    !info?"未能读取版本信息，请检查连接后重试。":"缺少可比对的文件或页面信息，请检查本机文件和浏览器支持。";
  const row=(label,value)=>`<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`;
  const status=(match,mismatch)=>match?"已同步":match===false?mismatch:"无法确认";
  return `<strong class="${synced?"synced":""}">${title}</strong><p>${advice}</p><dl>
    ${row("本页",status(page,"需要刷新"))}
    ${row("后台",status(backend,"需要重启"))}
    ${row("运行版本",version?"v"+version:"未知")}
    ${row("启动提交",head)}
    ${row("代码指纹",info?.startup||"未知")}</dl>
    <p class="hint">提交和指纹分别取自后台启动时的 Git HEAD 和后台源码。只检查本机，不查询远端。</p>`;
}
// Use only the existing overview. Asking a room who is busy would itself start turns.
function restartSummary(state){
  if(!Array.isArray(state?.agents))return "<b>暂时无法核对会话</b><p>请等本地服务重新连接。</p>";
  const pending=[];
  let terminals=0, running=0, incomplete=state.capture==null, missingTerminal=false;
  for(const a of state.agents){
    if(["attached","background"].includes(a.terminal))terminals++;
    else if(!["exited","none"].includes(a.terminal))missingTerminal=true;
    const labels=[];
    const live=a.state==="running"||a.state==="sending"||a.state==="waiting"||a.active_id;
    if(live){
      running++;
      if(a.state==="waiting")labels.push("等待审批");
      else if(a.state==="sending")labels.push("发送中");
      else if(a.active_id?.startsWith("chat-listen-dm-"))labels.push("查看私聊");
      else if(a.active_id?.startsWith("chat-listen-"))labels.push("旁听群聊");
      else labels.push("运行中");
    }else if(!["closed","idle","interrupted","failed","queued"].includes(a.state)){
      labels.push("状态待核对");
    }
    if(!Number.isInteger(a.queued)||a.queued<0||(a.state==="queued"&&!a.queued))incomplete=true;
    else if(a.queued)labels.push(`排队 ${a.queued} 条`);
    if(labels.length)pending.push(`<li><span>${esc(a.name)}</span><span>${labels.join(" · ")}</span></li>`);
  }
  const uncertain=incomplete||running!==state.running_count;
  const headline=pending.length?`${pending.length} 个会话待处理`:
    uncertain?"会话状态待核对":state.capture?"正在采集":"当前没有运行或排队的任务";
  const title=`<b>${headline}</b>`;
  const list=pending.length?`<ul>${pending.join("")}</ul>`:"";
  const caution=state.capture?"当前正在采集，请先结束采集。":uncertain?"状态不完整，请重新核对。":"";
  const risk=terminals?`还有 ${terminals} 个终端开着，重启可能丢失未发送的输入。`:"";
  const extra=missingTerminal?"部分终端状态未知。":"";
  return title+list+(caution||risk||extra?`<p>${caution}${risk}${extra}</p>`:"");
}
function renderRestartCheck(state){
  const panel=$("restartCheck");
  if(!panel||!$("dialog").open)return;
  $("restartCheckedAt").textContent=state?.checkedAt?time(state.checkedAt/1000)+" 更新":"";
  const html=restartSummary(state);
  if(panel.lastReport!==html){
    panel.innerHTML=html;
    panel.lastReport=html;
  }
}
if($("checkVersion"))$("checkVersion").onclick=()=>{
  show("Web 版本与更新",`<div id="updateCheck" role="status"></div>
    <section id="restartPanel"><div>重启前检查 <small id="restartCheckedAt"></small></div>
    <div id="restartCheck" aria-live="polite"></div></section>
    <button type="button" id="checkAgain">重新检查</button>`,"");
  renderRestartCheck($("connection").classList.contains("online")?data:null);
  const panel=$("updateCheck"), button=$("checkAgain");
  button.onclick=async()=>{
    button.disabled=true;
    panel.textContent="正在检查本机文件…";
    const legacy=data&&!data.supports_web_version;
    try{
      const info=legacy?null:await api({action:"web-version"});
      panel.innerHTML=versionReport(info,legacy);
    }catch(e){panel.textContent=e.message}
    finally{button.disabled=false}
  };
  button.onclick();
};
