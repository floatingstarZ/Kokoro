"use strict";

// A deleted intermediate parent breaks the SID tree, but native prefixes still identify the root.
// Keep direct links visible when an incomplete import needs an explanation.
function forkPeers(anchor,agents){
  return agents.filter(a=>a.thread&&a.sid!==anchor.sid&&(
    a.fork_root===anchor.fork_root||a.parent_sid===anchor.sid||a.sid===anchor.parent_sid||
    (a.parent_sid&&a.parent_sid===anchor.parent_sid)))
    .sort((a,b)=>Number(b.sid===anchor.parent_sid)-Number(a.sid===anchor.parent_sid));
}

function compareForks(anchor){
  const box=$("comparison"), other=$("otherBranch"), point=$("forkPoint"), columns=$("branches");
  const draft=$("mergeText"), target=$("mergeTarget"), note=$("mergeNote"), use=$("useMerge"), copy=$("copyMerge");
  const peers=forkPeers(anchor,data.agents);
  const label=a=>a.name+(a.closed_at?"（已关闭）":"");
  const join=(old,text)=>old?old+"\n\n"+text:text;
  let blocks=[], loading=false;
  $("anchorName").textContent=label(anchor);
  other.replaceChildren(...peers.map(a=>new Option(label(a),a.sid)));
  other.disabled=!peers.length;
  draft.value="";
  note.textContent="";
  function update(){
    const blank=!draft.value.trim();
    copy.disabled=blank;
    use.disabled=blank||!target.value||loading;
    for(const button of columns.querySelectorAll("[data-block]")){
      const added=draft.value.includes(blocks[button.dataset.block]);
      button.disabled=added;
      button.textContent=added?"已加入":"＋ 加入草稿";
    }
  }
  function branch(agent,turns,origin){
    const cards=turns.map((m,i)=>{
      const source=origin(m.thread);
      const questions=m.questions.map(q=>`<div class="forkQuestion"><b>${q.sender==="user"?"提问":esc(q.sender)}</b>${esc(q.text)}</div>`).join("");
      const hasAnswer=!!m.answer.trim();
      const citation=source+(m.thread===agent.thread?"":" · 由 "+agent.name+" 继承");
      const id=hasAnswer?blocks.push(`【来源 · ${citation} · 轮次 ${m.turn}】\n${m.answer}`)-1:null;
      return `<article>
        <div class="turnOrigin" title="${esc(m.turn)}">${i?"第 "+(i+1)+" 轮":"分歧起点"} · ${esc(citation)} · ${esc(m.turn.slice(-8))}</div>
        ${questions}<div class="forkAnswer">${hasAnswer?esc(m.answer):esc(states[m.state])+" · 无最终答复"}</div>
        ${hasAnswer?`<button data-block="${id}">＋ 加入草稿</button>`:""}
      </article>`;
    }).join("");
    return `<section><h3>${esc(label(agent))}<span>${turns.length} 轮</span></h3>
      ${cards||'<div class="hint">分叉后暂无已结束的轮次</div>'}</section>`;
  }
  async function load(){
    const peer=peers.find(a=>a.sid===other.value);
    const request=box.request=Symbol();
    columns.replaceChildren();
    blocks=[];
    $("mergePanel").hidden=true;
    point.title="";
    if(!peer){
      point.textContent="来源已移除，暂时没有可对照的同源分支。";
      return;
    }
    point.textContent="正在核对共同历史…";
    try{
      const result=await api({action:"compare_forks",sid:anchor.sid,other_sid:peer.sid});
      if(box.request!==request)return;
      const names=new Map(data.agents.map(a=>[a.thread,label(a)]));
      const origin=tid=>names.get(tid)||"已移除来源 "+tid;
      const p=result.point;
      point.textContent=`共同历史 ${result.shared} 轮 · ${origin(p.thread)} · 截至 ${p.turn.slice(-8)}「${p.preview}」`;
      point.title=p.turn;
      columns.innerHTML=branch(anchor,result.branches[0],origin)+branch(peer,result.branches[1],origin);
      const choices=[anchor,peer,...data.agents.filter(a=>a.sid!==anchor.sid&&a.sid!==peer.sid)].filter(a=>!a.closed_at);
      target.replaceChildren(...choices.map(a=>new Option("带回 · "+a.name,a.sid)));
      if(!choices.length)target.add(new Option("没有打开的会话",""));
      $("mergePanel").hidden=false;
      update();
    }catch(e){
      if(box.request===request)point.textContent=e.message;
    }
  }
  columns.onclick=e=>{
    const id=e.target.closest("button")?.dataset.block;
    if(id==null)return;
    draft.value=join(draft.value,blocks[id]);
    draft.scrollTop=draft.scrollHeight;
    note.textContent="已加入草稿";
    update();
  };
  draft.oninput=()=>{note.textContent="";update()};
  copy.onclick=async()=>{
    try{await navigator.clipboard.writeText(draft.value);note.textContent="草稿已复制"}
    catch{draft.select();note.textContent="请手动复制已选中的草稿"}
  };
  use.onclick=async()=>{
    const sid=target.value, request=box.request;
    loading=true;
    update();
    try{
      const {agents}=await api({action:"list"});
      if(box.request!==request||!box.open||target.value!==sid||!draft.value.trim())return;
      const agent=agents.find(a=>a.sid===sid);
      if(!agent||agent.closed_at||!data.agents.some(a=>a.sid===sid))throw Error("目标已关闭或移除，请选择其他会话");
      const old=sid===selected?$("prompt").value:drafts.get(sid);
      const text=join(old,draft.value);
      if(Array.from(text).length>50000)throw Error("追加后超过 50000 字，请精简草稿或复制全文");
      drafts.set(sid,text);
      selectAgent(sid);
      inCLI=false;
      box.close();
      await refresh();
      if(selected===sid){updateComposer();$("prompt").focus()}
    }catch(e){
      if(box.request===request){
        note.textContent=e.message;
        note.scrollIntoView({block:"nearest"});
      }
    }
    finally{loading=false;if(box.request===request)update()}
  };
  let previous=other.value;
  other.onchange=()=>{
    if(draft.value&&!confirm("切换分支会清空合并草稿，继续吗？")){other.value=previous;return}
    previous=other.value;
    draft.value=note.textContent="";
    load();
  };
  $("endCompare").onclick=()=>box.close();
  box.showModal();
  load();
}
