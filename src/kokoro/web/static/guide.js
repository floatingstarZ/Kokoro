"use strict";
function renderTutorial(list){
  // Keep focus on the selected question across state refreshes.
  if($("tutorial"))return;
  const questions=[
    ["workerIcon","怎么创建 Alice，让她带两个 Worker 做一个摄影主页？"],
    ["panel","怎么同时查看几位 Agent 的进度？"],
    ["searchIcon","离开一会儿后，去哪里找最新回复？"]
  ];
  list.innerHTML=`<div id="tutorial" class="intro">
    <h1>${icon("logo")}你好，我是 Tutorial</h1>
    <p>我只解答 KoKoRo 的使用问题。<span>选择示例填入草稿，确认后再发送。</span></p>
    <fieldset id="tutorialQuestions" aria-label="示例问题">
      ${questions.map(([symbol,text])=>`<button type="button">${icon(symbol)}${text}${icon("pencil")}</button>`).join("")}
    </fieldset>
    <div>准备好开始项目了？<button type="button" data-new aria-haspopup="dialog">${icon("plus")}新建 Agent</button></div>
  </div>`;
  const picks=$("tutorialQuestions"),input=$("prompt");
  picks.disabled=!!input.value;
  picks.onclick=e=>{
    const choice=e.target.closest("button");
    if(!choice||input.value||drafts.get(selected))return;
    input.value=choice.textContent;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    input.focus();
  };
}

(()=>{
  const examples=[
    ["打个招呼","你好！请只回复「收到」，不用执行任何命令。"],
    ["熟悉项目","请先读项目的 README 和目录结构，告诉我从哪里开始，以及如何验证它能运行。先不要改文件。"],
    ["分工计划","我希望新用户能顺利跑通这个项目。请先复述目标，建议两项分工和验收方法。等我确认后再行动。"]
  ];

  function openGuide(){
    if(!data)return;
    const agent=current(), creating=!agent||!!agent.closed_at;
    const target=creating?
      '<label>给新 Agent 取名<input name="name" value="向导" maxlength="32" required autocomplete="off"></label>':
      '当前会话 · <strong>'+esc(agent.name)+'</strong>';
    const hasDraft=sid=>drafts.get(sid)||(sid===selected&&$("prompt").value);
    const blocked=!creating&&hasDraft(agent.sid);
    const action=creating?"创建并填入草稿":"在记录中填入草稿";
    const note=blocked?"已保留原草稿。请先处理它，再使用示例。":
      inCLI&&agent?"填入草稿将切换到记录，请先保存终端中的输入。":"";
    show("新手入门",`<div id="guide">
      <div id="guideNote" role="status">${note}</div>
      <div class="guideStep"><b>01</b><div>${target}</div></div>
      <div class="guideStep"><b>02</b><div>选一句开场白
        <div class="guidePicks">${examples.map(([label],i)=>
          `<button type="button" aria-pressed="${!i}">${label}</button>`).join("")}</div>
        <p id="guidePreview" aria-live="polite">${esc(examples[0][1])}</p>
      </div></div>
      <div class="guideStep"><b>03</b><div>在「记录」里确认发送
        <p>示例只填入草稿。你可以再修改，发送后看回复和完成状态。</p>
      </div></div>
      <div class="guideSafety"><strong>Full Access</strong> · Agent 能执行命令、联网、读写项目外的文件。只在可信环境使用，发送可能产生费用。</div>
      <div class="guideHints">
        <details><summary>怎么同时看几个 Agent？</summary>
          <p>点侧栏会话旁的箭头，在新标签页看「记录」。也可用「并排看」一起跟进。每个原生终端同时只允许一个窗口输入。</p>
        </details>
        <details><summary>怎么让 Agent 帮我推进项目？</summary>
          <p>先告诉主 Agent 你的目标和取舍。回复完成后，点会话旁的「… → 创建 Goal 代理」。普通分身先复述计划，Goal 分身会立即派工。到协作星图查看委托和回信。</p>
        </details>
      </div>
    </div>`,blocked?"":action,async fields=>{
      const sample=$("guidePreview");
      let recipient=current();
      if(creating){
        const name=fields.name.trim();
        if(!name)throw Error("请填写名称");
        if(data.agents.some(a=>a.name===name))throw Error("名称已存在，请换一个");
        recipient=await api({action:"create",name});
        if(!sample.isConnected||!$("dialog").open)return;
        $("search").value="";
      }
      if(!recipient?.sid||recipient.closed_at||(!creating&&recipient.sid!==agent.sid))
        throw Error("会话已变化，请重新打开新手入门");
      if(hasDraft(recipient.sid))throw Error("请先处理原草稿，再使用示例");
      drafts.set(recipient.sid,sample.textContent);
      selectAgent(recipient.sid);
      inCLI=false;
    });
    for(const tip of document.querySelectorAll(".guideHints details")){
      tip.ontoggle=()=>{if(tip.open)tip.scrollIntoView({block:"nearest"})};
    }
    const picks=document.querySelectorAll(".guidePicks button");
    picks.forEach((choice,i)=>choice.onclick=()=>{
      for(const b of picks)b.setAttribute("aria-pressed",b===choice);
      $("guidePreview").textContent=examples[i][1];
    });
  }
  $("guideBtn").onclick=$("guideStart").onclick=openGuide;
})();
