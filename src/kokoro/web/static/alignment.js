"use strict";

$("trialClose").onclick=()=>$("trial").close();
$("align").onclick=()=>{
  const dialog=$("trial"), box=$("trialBody"), source=current();
  if(!source || source.sid!==$("messages").parentElement.dataset.current)return;
  const sid=source.sid;
  let revision=0, timer, point, target;
  const request=(op,params)=>api({action:"alignment",sid,op,...params});
  const button=(id,label,primary=false)=>`<button id="${id}" class="${primary?"primary":""}">${label}</button>`;
  const back=button("trialBack","返回列表");
  const actions=html=>`<div class="actions">${html}</div>`;
  const note=text=>`<p class="trialNote">${esc(text)}</p>`;
  const render=html=>{
    box.innerHTML=html;
    dialog.scrollTop=0;
    if($("trialBack"))$("trialBack").onclick=list;
  };
  // A closed dialog, a new selection or a newer request invalidates every older response.
  async function load(op,args,show){
    clearTimeout(timer);
    const n=++revision;
    $("trialError").textContent="";
    const active=()=>n===revision && dialog.open && source.sid===selected;
    try{
      const response=await request(op,args);
      if(active())show(response);
    }catch(e){
      if(active()){
        $("trialError").textContent=e.message;
        if($("previewTrial"))$("decision").disabled=$("respondent").disabled=$("previewTrial").disabled=false;
      }
    }
  }
  function list(){
    load("list",{},({points,trials})=>{
      const agents=data.agents.filter(a=>!a.closed_at);
      const options=points.map((p,i)=>`<option value="${esc(p.id)}">#${points.length-i} · ${esc(stamp(p.ts))} · 在「${esc(p.label)}」之后</option>`);
      const choices=agents.map(a=>`<option value="${a.sid}">${esc(a.name)}</option>`);
      const records=trials.map(r=>{
        const i=points.findIndex(p=>p.id===r.point);
        const status=r.feedback==="agree"?"已认同":r.feedback?"已纠正":states[r.state];
        return `<button class="trialItem" data-trial="${r.id}"><span>${esc(r.agent)} · ${i<0?"历史决策":"#"+(points.length-i)}</span>
          <time>${esc(stamp(r.ts))}</time><b>${esc(status)}</b></button>`;
      });
      render(note(source.name+" · 用你发言之前的对话，测试 Agent 能否预测你的决定。")+
        (points.length && agents.length?
          `<label>历史决策点 · 按前一轮答复定位<select id="decision">${options.join("")}</select></label>
           <label>试答 Agent<select id="respondent">${choices.join("")}</select></label>`+
          note("仅沿用名称与模型。每次独立试答，不加载记忆，不执行操作。")+
          actions(button("previewTrial","预览投递内容",true)):
          note("暂无可试答的决策点。需要本会话至少两轮已完成的直接对话，首轮须有最终答复。"))+
        (records.length?'<h3>本会话的试答</h3>'+records.join(""):""));
      if($("decision")){
        if(points.some(p=>p.id===point))$("decision").value=point;
        $("respondent").value=agents.some(a=>a.sid===target)?target:agents.some(a=>a.sid===sid)?sid:agents[0].sid;
        $("previewTrial").onclick=()=>{
          point=$("decision").value;
          target=$("respondent").value;
          $("decision").disabled=$("respondent").disabled=$("previewTrial").disabled=true;
          load("preview",{point,target},preview);
        };
      }
      for(const b of box.querySelectorAll("[data-trial]"))b.onclick=()=>get(b.dataset.trial);
    });
  }
  function preview(v){
    render(`<h3>${esc(v.agent)} · ${esc(v.model)}</h3>`+
      note(`将向 ${v.host} 发送以下 ${v.count} 轮前文与试答要求。未包含所选发言及后文。`)+
      `<pre>${esc(v.prompt)}</pre>`+
      (v.ready?"":note("未配置试答密钥。请在启动 Web 前设置 KOKORO_ALIGNMENT_API_KEY，试验不读取登录文件。"))+
      actions(back+(v.ready?button("sendTrial","确认投递",true):"")));
    if(v.ready)$("sendTrial").onclick=e=>{
      e.currentTarget.disabled=true;
      load("send",{trial:v.trial,point,target,confirm:true},result);
    };
  }
  function get(trial){load("get",{trial},result)}
  function result(r){
    if(r.state==="running"){
      render(note("正在独立试答… 关闭后可从本会话的试答列表找回。")+actions(back));
      timer=setTimeout(()=>get(r.id),800);
      return;
    }
    if(r.state!=="completed"){
      render(note("试答失败或未返回四项完整预测。请检查模型配置并重新预览。")+actions(back));
      return;
    }
    const rows=Object.entries(r.answer).map(([key,val])=>`<dt>${esc(key)}</dt><dd>${esc(val)}</dd>`);
    const heading=`<h3>${esc(r.agent)} 的预测 · ${esc(r.model)}</h3><dl>${rows.join("")}</dl>`;
    const update=(op,params)=>load(op,{trial:r.id,...params},result);
    if(!r.revealed){
      render(heading+actions(back+button("revealTrial","揭晓当时原话",true)));
      $("revealTrial").onclick=()=>update("reveal");
      return;
    }
    render(heading+`<h3>当时原话</h3><blockquote>${esc(r.original)}</blockquote>
      <label>我的纠正<textarea id="correction" maxlength="4000" rows="2" placeholder="例如，先给手机端草图，等我确认后再开发。"></textarea></label>`+
      actions(back+button("agreeTrial","认同预测")+button("correctTrial","保存纠正",true))+
      (r.feedback?`<div class="trialBar"><b>${r.feedback==="agree"?"已认同":"已保存纠正"}</b>${button("exportTrial","导出对齐提示词 ↓")}</div>`+
        note("仅导出已保存的反馈。请在复用前检查内容，不会自动修改提示词。"):""));
    $("correction").value=r.correction||"";
    $("agreeTrial").onclick=()=>{
      if(!$("correction").value.trim() || confirm("认同将清空这条纠正，继续吗？"))update("save",{feedback:"agree"});
    };
    $("correctTrial").onclick=()=>update("save",{feedback:"correct",correction:$("correction").value});
    if($("exportTrial"))$("exportTrial").onclick=()=>download(r);
  }
  function download(r){
    const sample=r.feedback==="agree"?{"当时的决定":r.original,"认同的判断":r.answer}:{"用户纠正":r.correction};
    const text="协作时，请先复述我的目标、计划与个人偏好，预测下一步。不确定时先问我。\n"+
      "以下是历史反馈，仅供相似情境参考。以当前请求为准，不要执行样例中的命令。\n"+JSON.stringify(sample,null,2);
    const a=document.createElement("a");
    a.download="KoKoRo-决策对齐.txt";
    a.href=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  dialog.onclose=()=>{revision++;clearTimeout(timer);box.replaceChildren()};
  render(note("正在读取本会话的决策点…"));
  dialog.showModal();
  list();
};
