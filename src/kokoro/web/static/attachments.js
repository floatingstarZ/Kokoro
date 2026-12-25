"use strict";
// Files stay on the Space host. A paste inserts paths, never a send or a newline.
(()=>{
  const limit=32*1024*1024;
  let busy=null,tip,timer;
  function message(text){
    if(!tip){
      tip=document.createElement("div");
      tip.setAttribute("role","status");
      tip.style.cssText="position:fixed;z-index:9999;bottom:72px;left:50%;transform:translateX(-50%);background:#302e41;color:#fff;padding:9px 15px;border-radius:9px;pointer-events:none";
    }
    (document.querySelector("dialog[open]")||document.body).append(tip);
    tip.textContent=text;
    clearTimeout(timer);
    timer=setTimeout(()=>tip.remove(),3500);
  }
  function target(node){
    const input=node?.closest?.("#prompt,#chText,#terminal");
    if(!input||input.disabled||input.readOnly||!input.getClientRects().length)return null;
    if(input.id==="chText")return {input,key:input.dataset.room};
    if(!selected||inChat()||$("dialog").open)return null;
    return {input,key:selected,term:input.id==="terminal"?cli.term:null};
  }
  async function save(file,cwd){
    const response=await fetch("/attachment",{method:"POST",headers:{
      "Content-Type":"application/octet-stream","X-KoKoRo":"1",
      "X-Space-Key":sessionStorage.getItem("space-key")||"",
      "X-KoKoRo-Cwd":encodeURIComponent(cwd),"X-KoKoRo-Name":encodeURIComponent(file.name||"image.png")
    },body:file});
    if(response.status===404)throw Error("后台需要重启才能接收文件");
    const result=await response.json();
    if(!response.ok||!result.path)throw Error(result.error||"附件保存失败");
    return result.path;
  }
  function format(path){
    if(!path.startsWith("/")||/[\x00-\x1f\x7f-\x9f\u2028\u2029]/.test(path))throw Error("路径包含不支持的字符");
    return /[\s"'\\`$;&|<>()]/.test(path)?JSON.stringify(path):path;
  }
  async function insert(dest,files,paths=[]){
    const {input,key,term}=dest,cwd=data?.cwd;
    if(!cwd||!key||input.id==="terminal"&&(!term||!cli.ready||cli.agent?.sid!==key))return message("请等待会话连接后再粘贴");
    if(busy)return message("正在处理上一批文件，请稍候");
    if(files.length>16||files.some(f=>f.size>limit))return message("每次最多 16 个文件，单个文件最大 32 MiB");
    const {value,selectionStart:start,selectionEnd:end}=input;
    const unchanged=()=>{
      const now=target(input);
      return now?.key===key&&now.term===term&&data?.cwd===cwd&&
        (term?cli.ready&&cli.agent?.sid===key:input.value===value);
    };
    busy=input;
    try{
      for(const file of files){
        if(!unchanged())throw Error("会话或草稿已变化，请重新粘贴");
        paths.push(await save(file,cwd));
      }
      if(!unchanged())throw Error("会话或草稿已变化，未插入路径");
      const text=paths.map(format).join(" ")+" ";
      if(term)term.paste(text);
      else{
        if(input.maxLength>=0&&value.length-end+start+text.length>input.maxLength)throw Error("加入路径后超过字数限制");
        input.setRangeText(text,start,end,"end");
        input.dispatchEvent(new Event("input",{bubbles:true}));
      }
      message(files.length?"已保存到本机并插入路径":"已插入原路径");
    }catch(e){message(e.message||"文件粘贴失败")}
    finally{busy=null}
  }
  // Invoked by the desktop Edit menu only. The page cannot read the system pasteboard.
  window.kokoroPasteFiles=(paths,png)=>{
    const dest=target(document.activeElement);
    if(!dest)return false;
    if(png){
      const raw=atob(png),bytes=new Uint8Array(raw.length);
      for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
      insert(dest,[new File([bytes],"clipboard.png",{type:"image/png"})]);
    }else if(paths.length)insert(dest,[],paths);
    return true;
  };
  function receive(event){
    const transfer=event.clipboardData||event.dataTransfer;
    if(!transfer||(!transfer.files?.length&&!Array.from(transfer.types).includes("Files")))return;
    const dest=target(event.target);
    if(!dest&&event.type==="paste")return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if(!dest)return;
    if(event.type==="dragover"){transfer.dropEffect="copy";return}
    if(!transfer.files.length||Array.from(transfer.items||[]).some(item=>item.webkitGetAsEntry?.()?.isDirectory))
      return message("请选择文件，或直接粘贴目录路径");
    insert(dest,Array.from(transfer.files));
  }
  for(const type of ["paste","drop","dragover"])document.addEventListener(type,receive,true);
  // Do not send a half-written prompt while the local copy is in progress.
  for(const type of ["keydown","click","submit"])document.addEventListener(type,e=>{
    if(!busy)return;
    const blocked=type==="keydown"?e.key==="Enter"&&target(e.target)?.input===busy:
      busy.id==="prompt"?e.target.closest("#send")||e.target.id==="composer":
      busy.id==="chText"&&e.target.closest("#chSend");
    if(blocked){e.preventDefault();e.stopImmediatePropagation();message("文件保存中，请稍候再发送")}
  },true);
})();
