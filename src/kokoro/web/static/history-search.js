"use strict";

// Keep the ordinary reader mounted, with its own scroll position, reply link
// and incoming messages. A search window is always a single contiguous page.
const openMarkedRecord=(()=>{
  const pane=$("historyPane"),input=$("findText"),hits=$("findHits"),detail=$("findContext");
  const status=$("findNote"),entry=$("historyFind");
  const reader=$("scroll"),logSize=()=>document.documentElement.style.getPropertyValue("--log-size");
  let request,pages,page,context,chosen,returnTop,returnHit,bookmark;
  function note(text="",error=false){
    if(status.textContent!==text)status.textContent=text;
    status.hidden=!text;
    status.toggleAttribute("data-error",error);
  }
  function list(){
    release();
    request=context=chosen=null;
    if(transcript)delete transcript.syncSearch;
    $("findBack").textContent="‹ 返回结果";
    $("findTarget").textContent="回到命中";
    $("findReturn").hidden=detail.hidden=$("findBrowse").hidden=true;
    $("findForm").hidden=hits.hidden=false;
    $("findPages").hidden=!page?.hits.length&&!pages.length;
    detail.replaceChildren();
    if(!page)return note("搜索本会话全部问答，按回车键查看最新结果。");
    note(page.hits.length?"从新到旧 · 选择一条查看上下文":"没有匹配的记录。换个关键词或重新搜索。");
    // Keep the page and its cursor stable when the ordinary reader updates.
    transcript.syncSearch=()=>{
      if(!request&&page.tail!==transcript.rows.at(-1)){
        delete transcript.syncSearch;
        note(page.hits.length?"记录可能有更新，点“搜索”刷新结果。":"上次没有匹配记录，点“搜索”刷新结果。");
      }
    };
    transcript.syncSearch();
  }
  function reset(){
    pages=[];
    page=returnHit=null;
    hits.replaceChildren();
    $("findLabel").textContent=$("findCount").textContent="";
    $("findSubmit").disabled=!input.value.trim();
    list();
  }
  function close(focus=true){
    if(pane.hidden)return;
    pane.hidden=true;
    delete transcript.closeSearch;
    $("scroll").inert=$("logNav").inert=false;
    input.value="";
    reset();
    // Font controls can reflow the hidden reader many times. When the user
    // returns at the original size, restore the original offset within a turn.
    if(focus&&bookmark?.offsets&&bookmark.width===reader.clientWidth&&bookmark.font===logSize()){
      restoreReading(reader,bookmark.offsets);
      rememberReading();
    }
    bookmark=null;
    if(focus)entry.focus({preventScroll:true});
  }
  entry.hidden=false;
  entry.onclick=()=>open();
  function open(point){
    if(!transcript||inCLI)return;
    close(false);
    reset();
    if(!atBottom(reader))bookmark={offsets:visibleRecords(reader),width:reader.clientWidth,font:logSize()};
    transcript.closeSearch=()=>close(false);
    $("scroll").inert=$("logNav").inert=true;
    pane.hidden=false;
    if(!point)return input.focus();
    chosen={...point,point:true};
    $("findForm").hidden=hits.hidden=true;
    $("findReturn").hidden=false;
    $("findLabel").textContent=point.note||stamp(point.ts);
    $("findBack").textContent="‹ 记忆点";
    $("findTarget").textContent="回到标记";
    $("findBack").focus();
    browse("around",point.record);
  }
  $("findClose").onclick=()=>close();
  input.oninput=reset;
  async function get(body,accept){
    const token=request=Symbol(),sid=selected;
    const valid=()=>request===token&&sid===selected&&!inCLI&&!pane.hidden;
    note("正在查找…");
    try{
      const result=await api({...body,sid});
      if(!valid())return;
      note();
      accept(result);
    }catch(e){
      if(valid())note(e.name==="NetworkError"?"连接中断，请重试。":e.message,true);
    }
  }
  function part(key,label,fragment){
    if(!fragment)return "";
    const [left,match,right]=fragment;
    return '<span class="part" data-part="'+key+'"><b>'+label+'</b><span>'+
      esc(left)+'<mark>'+esc(match)+'</mark>'+esc(right)+'</span></span>';
  }
  function results(start=null,back=[]){
    const query=input.value.trim();
    if(!query)return;
    if(Array.from(query).length>160)return note("关键词最多 160 个字符。",true);
    const tail=start?page.tail:transcript.rows.at(-1);
    get({action:"history_search",query,start},result=>{
      pages=back;
      page={...result,tail};
      list();
      hits.innerHTML=page.hits.map((m,i)=>'<button class="findHit" type="button" data-hit="'+i+'">'+
        part("question","提问",m.question)+part("answer","答复",m.answer)+
        '<time>'+(m.record.startsWith("base:")?"继承 · ":"")+esc(stamp(m.ts))+'</time></button>').join("");
      hits.scrollTop=0;
      $("findPrev").disabled=!pages.length;
      $("findNext").disabled=!page.next;
      $("findCount").textContent="第 "+(pages.length+1)+" 页 · "+page.hits.length+" 条";
    });
  }
  $("findForm").onsubmit=e=>{e.preventDefault();results()};
  $("findNext").onclick=()=>results(page.next,[...pages,page.hits[0].record]);
  $("findPrev").onclick=()=>results(pages.at(-1),pages.slice(0,-1));
  $("findBack").onclick=()=>{
    if(chosen?.point)return $("marksBtn").click();
    list();
    hits.scrollTop=returnTop;
    returnHit.focus({preventScroll:true});
  };
  pane.addEventListener("keydown",e=>{
    if(e.key!=="Escape"||e.isComposing)return;
    e.preventDefault();
    if(detail.hidden||chosen?.point)close();else $("findBack").click();
  });

  function highlight(article,m){
    if(m.record!==chosen.record)return;
    article.classList.add("hit");
    if(chosen.point)return;
    const answer=chosen.field==="answer",text=answer?m.output:m.body;
    const start=text?.indexOf(chosen.match)??-1;
    if(start<0){
      page.tail=null;
      return note("记录已更新，请返回结果重新搜索。");
    }
    const part=article.querySelector(answer?".response p":".bubble"),fold=part.querySelector("details");
    const mark=document.createElement("mark");
    mark.textContent=chosen.match;
    const pieces=[text.slice(0,start),mark,text.slice(start+chosen.match.length)];
    if(fold){
      fold.open=true;
      fold.replaceChildren(fold.querySelector("summary"),...pieces);
    }else part.replaceChildren(...pieces);
  }
  function article(m){
    const fragment=document.createElement("template");
    fragment.innerHTML=renderMessage(m,current().name);
    const row=fragment.content.firstElementChild;
    for(const button of row.querySelectorAll(".meta button"))button.remove();
    highlight(row,m);
    return row;
  }
  // Keep the chosen text at its actual offset, even if the end of the page
  // prevented centering it. A manual scroll establishes a new reading place.
  let place;
  function remember(target){
    const box=detail.getBoundingClientRect();
    let row=target?.closest("article");
    if(!row){
      // A question appearing at the lower edge must not take over from a
      // long answer. Follow the middle of the view unless scrolled to the end.
      const middle=box.top+box.height/2;
      row=atBottom(detail)?detail.lastElementChild:
        [...detail.children].find(el=>el.getBoundingClientRect().bottom>middle);
    }
    if(row)place={row,mark:target?.matches("mark"),top:detail.scrollTop,
      y:(target||row).getBoundingClientRect().top-box.top};
  }
  function track(){
    if(!place||Math.abs(detail.scrollTop-place.top)<=1||!detail.clientHeight)return;
    // When the scroll range shrinks, a clamp to its new end can precede resize.
    if(detail.scrollTop<place.top&&atBottom(detail))return;
    remember();
  }
  function restore(){
    if(!place||!detail.clientHeight)return;
    const box=detail.getBoundingClientRect();
    const node=place.mark&&place.row.querySelector("mark")||place.row;
    const rect=node.getBoundingClientRect();
    const y=Math.min(place.y,Math.max(0,box.height-Math.min(40,rect.height)));
    // Retain the fractional offset so rounding cannot accumulate across frames.
    detail.scrollTop+=rect.top-box.top-y;
    place.top=detail.scrollTop;
  }
  const layout=new ResizeObserver(restore);
  detail.addEventListener("scroll",track);
  function release(){
    layout.disconnect();
    place=null;
  }
  // Only refresh displayed, unfinished rows from the existing reader. Never
  // issue a search or a history request in response to a state notification.
  function sync(changed){
    track();
    if(transcript.rows.at(-1)?.record!==context.at(-1).record)$("findNewer").disabled=false;
    for(let i=0;i<context.length;i++){
      const old=context[i];
      if(!["running","sending","queued","unknown"].includes(old.state))continue;
      const m=changed.findLast(row=>row.record===old.record);
      if(!m&&changed.at(-1)===transcript.rows.at(-1)){
        note(old.record===chosen.record?"记录已移出最近窗口，可点“"+$("findTarget").textContent+"”刷新。":
          "部分上下文可能已更新，请重新打开这一页。");
      }
      if(!m||m.focus||["state","body","output","activity"].every(k=>old[k]===m[k]))continue;
      context[i]=m;
      if(old.record===chosen.record&&!status.hasAttribute("data-error"))note();
      detail.children[i].replaceChildren(...article(m).childNodes);
    }
  }
  function browse(direction,record){
    const last=transcript.rows.at(-1);
    get({action:"history",[direction]:record,limit:21},result=>{
      if(chosen.point&&direction==="around"&&!result.messages.some(m=>m.record===record&&m.ts===chosen.ts))
        return note("找不到原来的记忆点，请核对会话记录。",true);
      if(!result.messages.length)return note("已到记录边界。");
      release();
      context=result.messages;
      $("findReturn").hidden=detail.hidden=$("findBrowse").hidden=false;
      $("findForm").hidden=hits.hidden=$("findPages").hidden=true;
      $("findOlder").disabled=!result.has_more;
      $("findNewer").disabled=result.has_newer===false;
      if(!chosen.point)$("findLabel").textContent=(chosen.field==="answer"?"答复":"提问")+" · "+input.value.trim();
      detail.replaceChildren(...context.map(article));
      transcript.syncSearch=sync;
      // A gap page can already have recovered a completion outside the latest 100.
      if(last!==transcript.rows.at(-1))sync(transcript.rows);
      detail.focus({preventScroll:true});
      const target=direction==="around"&&(detail.querySelector(".hit mark")||detail.querySelector(".hit"));
      if(target)target.scrollIntoView({block:chosen.point&&target.offsetHeight>detail.clientHeight?"start":"center"});
      else detail.scrollTop=direction==="before"?detail.scrollHeight:0;
      remember(target||null);
      layout.observe(detail);
      for(const row of detail.children)layout.observe(row);
    });
  }
  hits.onclick=e=>{
    const button=e.target.closest("[data-hit]");
    if(!button||!page)return;
    const hit=page.hits[Number(button.dataset.hit)];
    const field=e.target.closest("[data-part]")?.dataset.part||(hit.question?"question":"answer");
    chosen={record:hit.record,field,match:hit[field][1]};
    returnTop=hits.scrollTop;
    returnHit=button;
    browse("around",hit.record);
  };
  $("findOlder").onclick=()=>browse("before",context[0].record);
  $("findNewer").onclick=()=>browse("after",context.at(-1).record);
  $("findTarget").onclick=()=>browse("around",chosen.record);
  return open;
})();
