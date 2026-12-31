(() => {
  'use strict';
  if (window !== window.top || location.origin !== __ORIGIN__) return;
  const project = __PROJECT__, key = 'kokoro.desktop.v1:' + project;
  const notify = (action, value) => window.webkit.messageHandlers.desktop.postMessage({ action, value });
  // Use the same final-answer IDs and read marks as the Web inbox. Never count
  // a transient idle state, a streaming delta or replies from before installation.
  let latest, pendingPoll=false, stateVersion=null, baseline, lastCount;
  function visibleConversation(){
    if(document.hidden || !document.hasFocus() || document.querySelector('dialog[open]') ||
       !document.getElementById('network')?.hidden || !selected)return null;
    if(inCLI){
      const buf=cli.term?.buffer.active;
      return cli.ready && cli.agent?.sid===selected && buf && buf.viewportY===buf.baseY ? selected : null;
    }
    const log=document.getElementById('scroll');
    if(log?.dataset.current!==selected || !log.clientHeight)return null;
    // The copy controls can change row height after scroll restoration.
    const answer=document.querySelector('#messages article:last-child .response p');
    if(!answer)return null;
    const r=answer.getBoundingClientRect(), frame=log.getBoundingClientRect();
    return r.bottom>frame.top && r.bottom<=frame.bottom+1 ? selected : null;
  }
  function dockCount(list,active){
    if(!list?.items || !list.scope)return;
    const prefix='kokoro:replies:'+list.scope, start='kokoro.desktop.dock:'+list.scope;
    const newest=list.items[0]?.seq || 0;
    if(baseline?.scope!==list.scope){
      // A hidden launch can precede the Web inbox's first visible render.
      if(localStorage.getItem(prefix)===null)localStorage.setItem(prefix,String(newest));
      const from=localStorage.getItem(start);
      baseline={scope:list.scope,seq:from===null?newest:Number(from)};
      if(from===null)localStorage.setItem(start,String(newest));
    }
    const floor=Math.max(baseline.seq,Number(localStorage.getItem(prefix)||0));
    const reading=active ? visibleConversation() : null;
    let count=0,changed=false;
    for(const item of list.items){
      const mark=prefix+':'+item.sid+':'+item.seq;
      if(item.seq<=floor || localStorage.getItem(mark))continue;
      if(item.sid===reading){
        localStorage.setItem(mark,'1');
        changed=true;
      }else count++;
    }
    if(changed){
      // Match the inbox's bounded retention for per-answer read receipts.
      const head=prefix+':'+reading+':';
      Object.keys(localStorage).filter(k=>k.startsWith(head))
        .sort((a,b)=>Number(b.slice(head.length))-Number(a.slice(head.length)))
        .slice(50).forEach(k=>localStorage.removeItem(k));
      renderInbox();
    }
    if(count!==lastCount){notify('badge',String(count));lastCount=count}
  }
  window.desktopDockTick=async active=>{
    if(typeof data==='undefined' || data?.cwd!==project)return;
    try{
      if(!document.hidden && document.getElementById('network')?.hidden && inbox?.items){
        latest=inbox;
        stateVersion=null;
        dockCount(inbox,active);
        return;
      }
      if(pendingPoll)return;
      pendingPoll=true;
      try{
        const res=await api({action:'state',reply_version:latest?.version||null,state_version:stateVersion});
        if(!document.hidden && document.getElementById('network')?.hidden && inbox?.items)return;
        if(!res.unchanged && res.cwd!==project)return;
        if(res.replies?.items)latest=res.replies;
        stateVersion=res.state_version||null;
        dockCount(latest,false);
      }finally{pendingPoll=false}
    }catch{stateVersion=null}
  };
  function report() { notify('route',location.hash); }
  const oldReplace = history.replaceState.bind(history);
  history.replaceState = (...args) => { oldReplace(...args); report(); };
  addEventListener('hashchange',report);
  try {
    const saved = localStorage.getItem(key);
    if (saved && !sessionStorage.getItem('kokoro:drafts')) sessionStorage.setItem('kokoro:drafts',saved);
  } catch {}
  function persist() {
    if (typeof data === 'undefined' || data?.cwd !== project || typeof drafts === 'undefined') return;
    try {
      const entries = [...drafts].filter(([sid,text]) => text && data.bySid.has(sid) && pending.get(sid)?.text !== text);
      if (entries.length) localStorage.setItem(key,JSON.stringify({cwd:project,entries}));
      else localStorage.removeItem(key);
    } catch { notify('warning','草稿未能写入本机'); }
  }
  addEventListener('input',persist);
  addEventListener('submit',persist);
  addEventListener('pagehide',persist);
  addEventListener('DOMContentLoaded',()=>{
    if(typeof openTab === 'function') window.openTab = (sid,reply=0,native=!reply&&inCLI) =>
      notify('open',agentHash(sid,native,reply));
    setupCopy();
    report();
  });
  function setupCopy(){
    const $id=id=>document.getElementById(id);
    const views=$id('views'),host=$id('terminal');
    if(!views || !host) return;
    const css=document.createElement('style');
    css.textContent=`
    .desktopCopy,#views .desktopCopy{font-size:12px;color:var(--accent);padding:3px 7px;border-radius:6px;white-space:nowrap;flex-shrink:0;-webkit-user-select:none;user-select:none}
    .desktopCopy:hover,#views .desktopCopy:hover,#views [aria-pressed=true]{background:#383450;color:#eeeaff}
    .response .desktopCopy{margin-left:8px;vertical-align:middle}
    #messages .bubble,#messages .response p,.ch-bubble{-webkit-user-select:text;user-select:text}
    #terminal.picking .xterm-screen,#terminal.picking .xterm-screen *{cursor:text!important}
    #views:has(#toLog.chosen) .desktopCopy{display:none}
    #desktopCopyStatus{position:fixed;bottom:64px;left:50%;transform:translateX(-50%);z-index:9999;border:1px solid #494460;background:#2e2b41;color:#f1edff;border-radius:10px;padding:8px 16px;font-size:13px;pointer-events:none}
    `;
    document.head.append(css);
    const status=document.createElement('div');
    status.id='desktopCopyStatus';
    status.setAttribute('role','status');status.hidden=true;
    let timer,success;
    function toast(message){
      const container=document.querySelector('dialog[open]')||document.body;
      if(status.parentNode!==container)container.append(status);
      status.textContent=message;status.hidden=false;
      clearTimeout(timer);timer=setTimeout(()=>status.hidden=true,1550);
    }
    window.desktopCopyResult=ok=>toast(ok?success:'未能写入剪贴板');
    function copy(value,label='已复制'){
      if(!value)return toast('暂无可复制内容');
      success=label;
      notify('copy',value);
    }
    function control(label,title,fn){
      const b=document.createElement('button');
      b.type='button';b.textContent=label;b.className='desktopCopy';b.title=title;
      b.setAttribute('aria-label',title);
      b.addEventListener('mousedown',e=>e.preventDefault());
      b.onclick=e=>{e.stopPropagation();fn(b)};
      return b;
    }
    const selection=()=>!host.closest('[hidden]') && !document.querySelector('dialog[open]') &&
      typeof cli!=='undefined' && cli.agent?.sid===selected && cli.term?.getSelection() || '';
    window.desktopTerminalSelection=selection;
    const pick=control('选择文字','终端选取文字，也可按住 ⌥ 拖选，再按 ⌘C',()=>{
      const active=host.classList.toggle('picking');
      pick.setAttribute('aria-pressed',String(active));
      pick.textContent=active?'结束选择':'选择文字';
      cli.focus();
    });
    const reply=control('复制回复','复制最近一条已完成的回复，或终端选中的文字',async()=>{
      const text=selection();
      if(text)return copy(text,'已复制选段');
      const sid=selected;
      if(!sid || reply.disabled)return;
      reply.disabled=true;
      try {
        const state=await api({action:'state',panel:'',sid});
        if(selected!==sid || state.cwd!==project || !inCLI || document.querySelector('dialog[open]'))return;
        const answer=state.messages?.findLast(m=>m.state==='completed'&&m.output);
        if(answer)copy(answer.output,'已复制最近一条完整回复');
        else toast('暂无完整回复，可选择终端文字');
      }catch{toast('读取回复失败，可选择终端文字')}
      finally{reply.disabled=false;cli.focus()}
    });
    pick.id='desktopPick';reply.id='desktopReply';
    views.append(pick,reply);
    function bindTerminal(){
      const term=cli.term;
      if(!term || term===bindTerminal.current)return;
      bindTerminal.current=term;
      host.classList.remove('picking');
      pick.setAttribute('aria-pressed','false');pick.textContent='选择文字';
      term.options.macOptionClickForcesSelection=true;
      term.options.altClickMovesCursor=false;
      term.onSelectionChange(()=>{reply.textContent=term.hasSelection()?'复制选段':'复制回复'});
      reply.textContent='复制回复';
    }
    new MutationObserver(bindTerminal).observe(host,{childList:true});
    bindTerminal();
    // Use xterm's macOS selection mode, including when the CLI tracks pointer events.
    host.addEventListener('mousedown',e=>{
      if(e.button===0 && host.classList.contains('picking') && !e.altKey)
        Object.defineProperty(e,'altKey',{value:true,configurable:true});
    },true);
    function decorate(root){
      if(root.nodeType!==1)return;
      const targets='.question .meta,.response>div>b,.ch-post .ch-body';
      for(const node of [...(root.matches(targets)?[root]:[]),...root.querySelectorAll(targets)]){
        const row=node.closest('article,.ch-post');
        if(!row || node.dataset.desktopCopy)continue;
        node.dataset.desktopCopy='1';
        if(node.matches('.meta'))node.append(control('复制','复制提问',()=>{
          const m=row._message;
          copy(m?chatText(m):row.querySelector('.bubble')?.textContent);
        }));
        else if(node.matches('b'))node.after(control('复制','复制回答',()=>{
          copy(row._message?row._message.output:row.querySelector('.response p')?.textContent);
        }));
        else node.append(control('复制','复制消息',()=>{
          const bubble=node.querySelector('.ch-bubble');
          const content=bubble?.querySelector('.ch-long')||bubble;
          copy(row.post?.body??[...(content?.childNodes||[])].filter(n=>n.nodeType===3).map(n=>n.data).join(''));
        }));
      }
    }
    for(const root of [$id('messages'),$id('findContext'),$id('chat')].filter(Boolean)){
      decorate(root);
      new MutationObserver(events=>{
        for(const event of events)for(const child of event.addedNodes)decorate(child);
      }).observe(root,{subtree:true,childList:true});
    }
  }
})();
