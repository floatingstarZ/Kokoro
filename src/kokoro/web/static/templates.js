"use strict";
(()=>{
  const presets=[
    ["接着推进","请核对最近的目标、工作树和未完成的委托。选最有价值的一步继续做，避免重复派工。完成后给出验证结果和剩余风险。"],
    ["独立验收","请独立验证上一次改动。先从用户入口实际走一遍，再跑相关回归。列出通过项、可复现的问题和未覆盖的场景，先不要改代码。"],
    ["调研选型","找两个相近项目，对照我的目标比较做法、代价和局限。附上原始资料链接，推荐一个能用最小实验验证的方案。"],
    ["交接总结","请整理目标、已做的决策及原因、当前分支与提交、验证结果、阻塞和下一步，让下一位 Agent 能接手。省略凭据和私人路径。"]
  ];
  function openTemplates(){
    const sid=selected,input=$("prompt"),draft=input.value;
    if(!current()||inCLI)return;
    const prefix="kokoro:template:"+JSON.stringify(data.cwd)+":";
    show("任务模板",`<small>点选后追加到草稿，由你确认发送。自建模板仅保存在当前浏览器的此项目下，请勿保存密钥。</small>
      <div id="templateList"></div>
      ${draft.trim()?'<div id="templateSave"><input aria-label="模板名称" placeholder="模板名称" maxlength="32"><button type="button">保存当前草稿</button></div>':'<small>先写一段草稿，就可以在这里保存为模板。</small>'}`,"");
    const list=$("templateList");
    function renderList(){
      const items=[...presets];
      try{
        for(const key of Object.keys(localStorage).sort()){
          if(key.startsWith(prefix))items.push([key.slice(prefix.length),localStorage.getItem(key),key]);
        }
      }catch{$("error").textContent="本地存储不可用，仍可使用内置模板。"}
      list.innerHTML=items.map(([title,text,key],i)=>`<div>
        <button type="button" data-use="${i}"><b>${esc(title)}</b><span>${esc(text)}</span></button>
        ${key?'<button type="button" data-remove="'+i+'" aria-label="删除模板 '+esc(title)+'">删除</button>':""}
      </div>`).join("");
      list.onclick=e=>{
        const button=e.target.closest("button");
        if(!button)return;
        const {use,remove}=button.dataset;
        if(remove!=null){
          const [title,,key]=items[remove];
          if(confirm("删除模板「"+title+"」？"))save(key,null);
          return;
        }
        if(sid!==selected||!current()||current().closed_at||inCLI){
          $("error").textContent="会话已变化，请重新打开模板。";
          return;
        }
        $("dialog").close();
        input.value+=(input.value&&!input.value.endsWith("\n")?"\n":"")+items[use][1];
        input.dispatchEvent(new Event("input"));
        input.focus();
      };
    }
    function save(key,text){
      try{
        if(text){
          if(localStorage.getItem(key)!=null)throw Error();
          localStorage.setItem(key,text);
        }else localStorage.removeItem(key);
      }catch{
        $("error").textContent="操作失败，请检查名称是否重复或浏览器存储是否可用。";
        return;
      }
      $("error").textContent=text?"已保存模板":"已删除模板";
      renderList();
      if(text)list.scrollTop=list.scrollHeight;
    }
    renderList();
    if($("templateSave")){
      const field=$("templateSave").querySelector("input");
      const button=$("templateSave").querySelector("button");
      button.onclick=()=>{
        const title=field.value.trim();
        if(!title)return field.focus();
        save(prefix+title,draft);
      };
      field.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing){e.preventDefault();button.click()}};
    }
  }
  $("templatesBtn").onclick=openTemplates;
  $("prompt").addEventListener("keydown",e=>{
    if((e.ctrlKey||e.metaKey)&&e.key==="/"&&!e.isComposing){e.preventDefault();openTemplates()}
  });
})();
