const assert=require("node:assert/strict"), {chromium}=require("playwright");
async function launch(browser,width,dark=false){
  const mobile=width<=700,ctx=await browser.newContext({viewport:{width,height:mobile?640:780},locale:"zh-CN",isMobile:mobile,hasTouch:mobile,colorScheme:dark?"dark":"light"});
  const p=await ctx.newPage(),errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.setDefaultTimeout(5000);
  await p.addInitScript(key=>sessionStorage.setItem("space-key",key),process.env.TAB_KEY);
  await p.goto(process.argv[2]+"/#agent=a&view=log");
  await p.waitForSelector('#scroll[data-current="a"]');
  const legacy="【聊天 #1】旧格式\n"+JSON.stringify({title:"示例群",message:"第一行\n第二行"})+"\n投递说明";
  assert.deepEqual(await p.evaluate(body=>[
    chatText({id:"chat-job-old",body}),
    chatText({id:"ordinary",body}),
    chatText({id:"chat-job-new",body:"【群聊 · 示例群】主人\n"+body}),
    chatText({id:"chat-job-incomplete",body:"【聊天 #1】"}),
  ],legacy),["【示例群】\n第一行\n第二行",legacy,"【群聊 · 示例群】主人\n"+legacy,"【聊天 #1】"]);
  if(mobile)await p.click("#toggle");
  await p.click("#chatBtn");
  const api=async(data,peer=false)=>{
    const r=await ctx.request.post(process.argv[2]+(peer?"/peer":"/api"),{
      headers:{"X-KoKoRo":"1",...(peer?{"X-Codex-Thread":"thread-b"}:{"X-Space-Key":process.env.TAB_KEY})},data
    });
    assert.equal(r.status(),200);
    return r.json();
  };
  const shot=name=>process.env.WATCH_SHOTS&&p.screenshot({path:process.env.WATCH_SHOTS+"/"+name+"-"+p.viewportSize().width+".png"});
  const done=async()=>{await ctx.close();assert.deepEqual(errors,[])};
  const open=()=>p.locator(".ch-row").filter({hasText:"发布前夜"}).first().click();
  const back=async()=>{if(mobile)await p.click("#chBack")};
  return {p,open,back,api,shot,done};
}
async function exercise(browser,width){
  const {p,open,back,shot,done}=await launch(browser,width);
  assert.equal(await p.getAttribute("#chGroups","aria-pressed"),"true");
  assert.equal(await p.locator("[data-dm]").count(),0);
  await p.fill("#chFind","向导");await open();
  await p.waitForSelector("#chNotice");
  assert.match(await p.innerText("#chPresence"),/我 · 离线/);
  assert.match(await p.innerText("#chPresence"),/安装检查 · 运行中/);
  assert(await p.locator("#chNotice").textContent().then(t=>t.includes("进展")));
  const intro=p.locator(".ch-post").filter({hasText:"大家好"});
  assert.match(await intro.innerText(),/安装检查 · 排队中/);
  const receipt=text=>p.locator(".ch-post.mine").filter({hasText:text}).locator(".ch-status").innerText();
  assert.match(await receipt("介绍一下"),/向导 · 已回复/);
  assert.match(await receipt("可以不回"),/向导 · 已结束，未单独回复/);
  if(width===320){
    await intro.locator(".ch-reply").tap();
    await p.tap("#chAt");
    await p.setViewportSize({width,height:340});
    await p.waitForSelector("#chPicker [data-at=b]");
    assert(await p.evaluate(()=>{
      const feed=document.getElementById("chFeed").getBoundingClientRect();
      const list=document.getElementById("chPicker");
      return feed.height>=50&&feed.bottom<=list.getBoundingClientRect().top&&list.scrollHeight>list.clientHeight&&
        ["chQuoteOpen","chText","chSend"].every(id=>document.getElementById(id).getBoundingClientRect().bottom<=innerHeight);
    }));
    assert.match(await p.textContent("#chQuoteOpen"),/^向导 · 大家好.*引用 #\d+$/u);
    await shot("short-mention");
    await p.tap("#chQuoteOpen");
    await p.waitForSelector("#chOriginal .ch-original-text:has-text('大家好')");
    await p.tap("#chOriginal [data-hide]");
    await p.tap("#chAt");await p.tap("#chCancelQuote");
    assert(!await p.isVisible("#chQuote"));
    await p.fill("#chText","");
    await intro.locator(".ch-reply").tap();
    await p.tap("#chAlsoAt");
    assert.equal(await p.inputValue("#chText"),"@向导 ");
    await p.tap("#chCancelQuote");
    await p.setViewportSize({width,height:640});
    await p.waitForSelector("#chNotice");
    await p.fill("#chText","");
    await p.tap("#chAt");
    await p.tap('#chPicker [data-at="b"]');
    assert.equal(await p.inputValue("#chText"),"@安装检查 ");
  }
  await p.fill("#chText","@");
  await p.click('[data-at="a"]#chPicker button, #chPicker [data-at="a"]');
  assert.equal(await p.inputValue("#chText"),"@向导 ");
  await p.fill("#chText","@向导 测试 <img src=x onerror=alert(1)> "+width);
  await p.click("#chSend");
  await p.waitForSelector(".ch-post.mine");
  await p.locator(".ch-bubble").filter({hasText:String(width)}).waitFor();
  assert.equal(await p.locator("#chFeed img").count(),0);
  await back();
  for(const sid of ["a","b"]){
    await p.selectOption("#chWho",sid);await open();
    const own=p.locator(".ch-post.mine");
    await own.first().waitFor();
    assert.equal(await own.count(),1);
    assert.match(await own.textContent(),sid==="a"?/大家好/:/轮到我/);
    assert(await p.isHidden("#chWrite"));
    assert.match(await p.innerText("#chPresence"),/主人 · 离线/);
    const right=await own.locator(".ch-bubble").boundingBox();
    const left=await p.locator(".ch-post:not(.mine) .ch-bubble").first().boundingBox();
    const feed=await p.locator("#chFeed").boundingBox();
    assert(Math.abs(feed.x+feed.width-right.x-right.width-(left.x-feed.x))<1);
    // A long bubble can extend past the opposite bubble's left edge on narrow screens.
    const avatar=await own.locator(".ch-face").boundingBox();
    assert(avatar.x>right.x+right.width && avatar.x>feed.x+feed.width/2);
    assert.equal(await p.locator("#chPresence .offline").evaluate(el=>getComputedStyle(el).backgroundColor),"rgba(0, 0, 0, 0)");
    assert(await p.evaluate(()=>document.getElementById("chat").scrollWidth<=document.getElementById("chat").clientWidth));
    if(process.env.WATCH_SHOTS)await p.screenshot({path:process.env.WATCH_SHOTS+"/chat-"+width+sid+".png"});
    await back();
  }
  // The three widths share a Space. The private-chat flow below gives e a
  // group, so use a non-member and wait for a settled list, not its spinner.
  await p.selectOption("#chWho","x109");
  await p.waitForSelector("#chRooms .ch-empty:has-text('还没有加入群聊')");
  assert.equal(await p.locator("#chFirst,#chCreate:visible").count(),0);
  assert(!await p.locator("#chRooms").innerText().then(t=>t.includes("发布前夜")));
  await p.selectOption("#chWho","user");
  await p.click("#chCreate");
  const filter=q=>p.fill("#chSearch",q);
  const pick=s=>p.check('#chOptions input[value="'+s+'"]');
  const confirm=()=>p.click("#chChoose .primary");
  await p.fill('#chChoose [name=title]',"新群"+width);
  await filter("文档");await pick("c");
  await filter("体验");await pick("d");
  if(width<=390){
    await p.setViewportSize({width,height:360});await filter("");
    assert.equal(await p.locator("#chOptions input:checked").count(),2);
    const area=await p.locator("#chOptions").boundingBox();
    const first=await p.locator("#chOptions label").first().boundingBox();
    const button=await p.locator("#chChoose .primary").boundingBox();
    assert(first.y>=area.y&&first.y+first.height<=area.y+area.height);
    assert(button.y>=area.y+area.height&&button.y+button.height<=360);
    assert(await p.isEnabled("#chChoose .primary"));
    await p.setViewportSize({width,height:640});
  }
  await filter("测评10");await p.click("#chBatch");
  assert.equal(await p.locator("#chChips button").count(),12);
  await p.click("#chBatch");
  await filter("找不到的人");
  assert.match(await p.innerText("#chOptions"),/没有匹配/);
  await p.click('#chChips [data-drop="c"]');
  await filter("文档");await pick("c");await filter("");
  if(process.env.WATCH_SHOTS)await p.screenshot({path:process.env.WATCH_SHOTS+"/choose"+width+".png"});
  assert(await p.locator("#chChoose").evaluate(el=>el.scrollWidth<=el.clientWidth&&el.scrollHeight<=el.clientHeight));
  await confirm();
  await p.waitForSelector("#chTitle:text-is('新群"+width+" (3) ›')");
  await p.click("#chMore");
  await p.click("#chAdd");
  assert(await p.isDisabled('#chOptions [value="c"]'));
  await filter("向导");await pick("a");await confirm();
  await p.waitForSelector("#chCount:has-text('4')");
  await p.fill("#chLookup","向导");
  assert.equal(await p.locator("#chRoster>div").count(),1);
  await p.fill("#chLookup","");
  if(process.env.WATCH_SHOTS)await p.screenshot({path:process.env.WATCH_SHOTS+"/members"+width+".png"});
  await p.click("#chRemove");await pick("a");await confirm();
  await p.waitForSelector("#chConfirm[open]");
  assert.match(await p.innerText("#chConfirm"),/向导/);
  await p.keyboard.press("Escape");
  assert(await p.isVisible("#chChoose"));
  assert(await p.isChecked('#chOptions [value="a"]'));
  await confirm();await p.click("#chProceed");
  await p.waitForSelector("#chCount:has-text('3')");
  await p.fill("#chManage [name=title]","改名"+width);
  await p.click("#chRename");
  await p.waitForSelector("#chTitle:has-text('改名"+width+"')");
  await p.click("#chTitle");
  await p.fill("#chManage textarea","今晚八点");
  await p.click("#chManage .primary");
  await p.waitForSelector("#chNotice:has-text('今晚八点')");
  await back();
  await p.click("#chContacts");
  assert.equal(await p.locator("#chRooms .ch-group").count(),0);
  await p.locator('[data-dm=e], .ch-row:has-text("发布助手")').first().click();
  await p.waitForSelector("#chTitle:text-is(\"发布助手\")");
  await p.waitForSelector("#chWrite");
  await p.fill("#chText","私聊测试"+width);await p.click("#chSend");
  await p.locator(".ch-bubble").filter({hasText:"私聊测试"+width}).waitFor();
  await p.click("#chMore");
  assert(await p.isChecked('#chOptions [value="e"]'));
  await filter("文档");await pick("c");await confirm();
  await p.waitForSelector("#chTitle:has-text('发布助手、文档校对')");
  assert.equal(await p.locator("#chFeed .ch-post").count(),0);
  await p.click(".ch-main [data-exit]");
  await p.goto(process.argv[2]+"/#chat");
  await p.waitForSelector("#chat[open]");
  assert.equal(await p.inputValue("#chWho"),"user");
  await done();
}

// Hold a real reply in transit. The backend and all side effects still run in
// the disposable test Space. Other requests, including state polls, continue.
async function hold(p,match,beforeSend=false){
  let release,notify,finish;
  const gate=new Promise(resolve=>release=resolve);
  const hit=new Promise((resolve,reject)=>{
    const timeout=setTimeout(()=>reject(new Error("Missing request: "+match)),5000);
    timeout.unref();
    notify=()=>{clearTimeout(timeout);resolve()};
  });
  const completed=new Promise(resolve=>finish=resolve);
  let held=false;
  const handler=async route=>{
    if(held||!match(route.request().postDataJSON()))return route.fallback();
    held=true;
    const response=beforeSend?null:await route.fetch();
    notify();
    const drop=await gate;
    if(drop)await route.abort("failed");
    else await route.fulfill({response:response||await route.fetch()});
    finish();
  };
  await p.route("**/api",handler);
  return {hit,release:async(drop=false)=>{release(drop);await completed;await p.unroute("**/api",handler)}};
}
const refresh=p=>p.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
async function history(browser){
  const {p,open,api,shot,done}=await launch(browser,1220);
  const index=async as_sid=>(await api({action:"chat-inbox",as_sid})).rooms;
  const group=async sid=>(await index(sid)).find(r=>r.title==="发布前夜");
  const room=(await group()).id;
  const other=(await index()).find(r=>r.title==="另一组").id;
  const post=text=>api({action:"chat-send",room,text},true);
  const ids=()=>p.locator("#chFeed [data-post]").evaluateAll(a=>a.map(x=>Number(x.dataset.post)));
  const bottom=()=>p.locator("#chFeed").evaluate(f=>Math.abs(f.scrollHeight-f.clientHeight-f.scrollTop)<=1);
  const marks=[];
  p.on("request",req=>{
    if(req.url().endsWith("/api")&&req.postDataJSON().mark)marks.push(req.postDataJSON());
  });
  await p.waitForSelector("#chFeed [data-ref]");
  assert.equal((await ids()).length,50);
  assert(await bottom());
  assert.equal((await group()).unread,126);
  await shot("history-preview");
  const slow=await hold(p,q=>q.action==="chat-inbox"&&q.room===room&&!q.mark);
  await open();
  await slow.hit;
  await p.click(".ch-row:has-text('另一组')");
  await p.waitForSelector("#chTitle:has-text('另一组')");
  await slow.release();
  assert.equal((await group()).unread,126);
  assert.equal(await p.locator("#chFeed [data-post]").count(),0);
  const marked=await hold(p,q=>q.room===room&&q.mark);
  await open();
  await p.waitForSelector("#chFeed [data-ref]");
  await marked.hit;
  // A mark response has no unread count. Keep the badge until an index arrives.
  const counts=await hold(p,q=>q.action==="chat-inbox"&&!q.room);
  await marked.release();await counts.hit;
  const shown=await p.locator("#chRooms .chosen em").allTextContents();
  await counts.release();
  assert.deepEqual(shown,["126"]);
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  assert.equal((await group()).unread,0);
  assert.equal(marks.length,1);
  assert(await bottom());
  await p.click("#chFeed [data-ref]");
  await p.waitForSelector("#chOriginal .ch-original-text:has-text('跨页提问')");
  await p.keyboard.press("Escape");
  assert.equal((await ids()).length,50);
  // Both automatic prepends must keep the same partially visible record at the same y.
  const position=()=>p.evaluate(()=>{
    const f=document.getElementById("chFeed"),y=f.getBoundingClientRect().top;
    const row=[...f.querySelectorAll("[data-post]")].find(e=>e.getBoundingClientRect().bottom>y);
    return [row.dataset.post,row.getBoundingClientRect().top-y];
  });
  for(const n of [101,128]){
    const earlier=await hold(p,q=>q.before&&q.room===room);
    await p.locator("#chFeed").evaluate(f=>f.scrollTop=88);
    await earlier.hit;
    const [id,top]=await position();
    if(n===101){
      await post("翻页时到达");await refresh(p);
      await p.waitForSelector(".ch-bubble:has-text('翻页时到达')");
      assert.equal((await group()).unread,1);
    }
    await earlier.release();
    await p.waitForFunction(n=>document.querySelectorAll("#chFeed [data-post]").length===n,n);
    const [newID,y]=await position();
    assert.equal(newID,id);
    assert(Math.abs(top-y)<=1);
  }
  await p.locator("#chFeed").evaluate(f=>f.scrollTop=940);
  await p.waitForSelector("#chLatest:visible");
  await p.evaluate(()=>{
    const row=document.querySelectorAll(".ch-bubble")[12];
    const range=new Range();range.selectNodeContents(row);getSelection().removeAllRanges();getSelection().addRange(range);
  });
  const selected=await p.evaluate(()=>String(getSelection()));
  const before=await position();
  const stale=await hold(p,q=>q.action==="chat-inbox"&&!q.room);
  await refresh(p);await stale.hit;
  for(let i=0;i<53;i++){
    if(i%10===0)await api({action:"chat-send",room:other,text:"其他房间的消息"});
    await post("突发消息 "+i);
  }
  await refresh(p);
  await p.waitForSelector(".ch-bubble:has-text('突发消息 52')");
  await stale.release();
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  assert.equal(await p.textContent("#chRooms .chosen em"),"54");
  assert.deepEqual(await position(),before);
  assert.equal(await p.evaluate(()=>String(getSelection())),selected);
  const all=await ids();
  assert.equal(all.length,181);
  assert.match(await p.textContent('#chFeed [data-ref="'+all[0]+'"][data-resolved]'),/跨页提问/);
  assert(!(await p.textContent("#chFeed")).includes("其他房间的消息"));
  assert(all.every((v,i)=>!i||all[i-1]<v));
  assert.equal((await group()).unread,54);
  assert.match(await p.innerText("#chLatest"),/54/);
  await shot("history-anchor");
  await p.click("#chLatest");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  assert.equal((await group()).unread,0);
  assert(await bottom());
  await p.locator("#chFeed").evaluate(f=>f.scrollTop=0);
  await p.waitForSelector("#chLatest:visible");
  const first=p.locator(".ch-post").first();
  assert.match(await first.innerText(),/安装检查 · 排队中/);
  await api({action:"chat-reply",post:all[0],text:"现在核对完了"},true);
  await refresh(p);
  await p.waitForSelector(".ch-status:has-text('安装检查 · 已回复')");
  assert.match(await first.innerText(),/安装检查 · 已回复/);
  assert.equal((await group()).unread,1);
  assert.equal((await ids()).length,182);
  await p.click("#chLatest");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  await p.fill("#chText","正在选人 @");await p.waitForSelector("#chPicker [data-at]");
  await post("点名候选遮挡中");await refresh(p);
  const covered=p.locator(".ch-bubble:has-text('点名候选遮挡中')");
  await covered.waitFor();
  assert(await covered.evaluate(el=>{
    const r=el.getBoundingClientRect();
    return $("chPicker").contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  }));
  await p.waitForTimeout(400); // Past the settled-bottom acknowledgement delay.
  assert.equal((await group()).unread,1);
  await p.keyboard.press("Escape");await refresh(p);
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  assert.equal((await group()).unread,0);
  // A late acknowledgement must not consume a post sent after we left.
  const late=await hold(p,q=>q.room===room&&q.mark,true);
  const visible=await post("切换前看到的消息");await refresh(p);
  await late.hit;
  assert.equal(marks.at(-1).seen_through,visible.id);
  await p.click(".ch-row:has-text('另一组')");
  await p.waitForSelector("#chTitle:has-text('另一组')");
  await post("切走后才到的消息");
  await late.release();
  assert.equal((await group()).unread,1);
  await open();await p.waitForSelector(".ch-bubble:has-text('切走后才到的消息')");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  assert.equal((await group()).unread,0);
  await p.fill("#chText","保留这条草稿");await p.click("#chTrace");
  await p.waitForSelector(".ch-event:has-text('两位成员的协作')");
  assert(!(await p.innerText("#chFeed")).includes("其他组的协作"));
  assert(!await p.isVisible("#chWrite"));
  assert.equal(await p.locator(".ch-event").count(),50);
  await p.locator("#chFeed").evaluate(el=>el.scrollTop=0);
  const ninth=p.locator('[data-refid="formal-8"] summary');
  assert.match(await ninth.innerText(),/排队中/);
  const seq=await ninth.evaluate(el=>el.parentElement.parentElement.post.seq);
  await api({action:"drop",sid:"a",name:"向导",id:"formal-8"});
  const reads=[];
  p.on("request",r=>{
    if(!r.url().endsWith("/api"))return;
    const {action,room,before,mark,as_sid}=r.postDataJSON();
    if(action==="chat-trace"&&before)reads.push({room,before,mark,as_sid});
  });
  await ninth.press("Enter");
  await ninth.filter({hasText:"已取消"}).waitFor();
  assert(await ninth.evaluate(el=>el.parentElement.open&&document.activeElement===el));
  assert.deepEqual(reads,[{room,before:seq+1,mark:false,as_sid:undefined}]);
  await shot("trace-cancelled");
  await p.keyboard.press("Escape");
  await p.waitForSelector("#chPresence");
  assert.equal(await p.inputValue("#chText"),"保留这条草稿");
  await p.click("#chMore");await post("弹窗遮挡中");await refresh(p);
  await p.waitForSelector(".ch-bubble:has-text('弹窗遮挡中')",{state:"attached"});
  await p.waitForTimeout(400);
  assert.equal((await group()).unread,1);
  await p.keyboard.press("Escape");
  await p.waitForSelector("#chManage",{state:"hidden"});
  await p.selectOption("#chWho","a");
  await p.waitForSelector("#chReadOnly");
  await p.waitForSelector("#chFeed .ch-post");
  const n=(await group("a")).unread;
  const previous=await hold(p,q=>q.room===room&&q.as_sid==="a");
  await refresh(p);await previous.hit;
  await p.click("#chMore");await p.waitForSelector("#chManage[open]");
  await api({action:"chat-remove",room,members:["a"]});await refresh(p);
  await p.waitForSelector("#chRooms .ch-empty");
  await previous.release();
  assert.equal(await p.locator("#chat dialog[open],#chManage>*").count(),0);
  assert.doesNotMatch(await p.textContent("#chat"),/发布前夜|弹窗遮挡中|突发消息/);
  await shot("revoked");
  assert.equal(await p.locator("#chFeed [data-post]").count(),0);
  assert(!await p.isVisible("#chNotice"));
  assert.equal(marks.some(q=>q.as_sid),false);
  assert(n>0);
  await api({action:"chat-add",room,members:["a"]});await refresh(p);
  await open();await p.waitForSelector(".ch-system");
  assert.equal(await p.locator(".ch-post").count(),0);
  assert.equal(await p.textContent("#chError"),"");
  await p.click("#chMore");
  assert.equal(await p.locator("#chAdd,#chRemove,#chRename,#chManage textarea").count(),0);
  await api({action:"chat-rename",room,title:"长记录与跨页引用"});await refresh(p);
  await p.waitForSelector(".ch-group-name:has-text('长记录与跨页引用')");
  assert.match(await p.textContent("#chTitle"),/长记录与跨页引用 \(3\)/);
  await p.keyboard.press("Escape");
  await p.click("#chContacts");
  await p.waitForSelector(".ch-row:has-text('仅限双方的私聊')");
  await p.selectOption("#chWho","user");
  await p.waitForSelector("[data-dm]");
  assert(!(await p.innerText("#chRooms")).includes("仅限双方的私聊"));
  await done();
}
async function members(browser){
  const {p,api,open,shot,done}=await launch(browser,390,true);
  const list=async()=>(await api({action:"chat-inbox"})).rooms;
  const room=(await list()).find(r=>r.title==="发布前夜").id;
  const read=async()=>(await api({action:"chat-inbox",room})).posts;
  const actions=[];
  p.on("request",r=>{
    if(r.url().endsWith("/api")&&r.postDataJSON().action.startsWith("chat-"))actions.push(r.postDataJSON());
  });
  await p.fill("#chFind","向导");await open();
  await p.waitForSelector("#chNotice");
  await p.click("#chMore");
  await p.check("#chManage [name=notify]");
  await p.fill("#chLookup","安装");await p.press("#chLookup","Enter");
  assert(await p.isVisible("#chManage"));
  assert.equal((await read()).length,2);
  assert(!actions.some(x=>x.action==="chat-send"));
  await p.click("#chManage .primary");
  await p.waitForSelector("#chConfirm[open]");
  assert.match(await p.innerText("#chConfirm"),/通知 2 人/);
  await p.keyboard.press("Escape");
  assert.equal((await read()).length,2);
  const lost=await hold(p,q=>q.kind==="announce");
  await p.click("#chManage .primary");await p.click("#chProceed");
  await lost.hit;await lost.release(true);
  await p.waitForSelector("#chManage [role=alert]:has-text('未确认')");
  await api({action:"chat-add",room,members:["d"]});await refresh(p);
  await p.waitForSelector("#chCount:has-text('4')");
  await p.click("#chManage .primary");
  assert.match(await p.innerText("#chConfirm"),/原名单.*2 人.*不会重复唤醒/);
  assert.equal(await p.innerText("#chConfirm .ch-review"),"向导、安装检查");
  await shot("notice-retry");
  await p.click("#chProceed");
  await p.waitForSelector("#chManage",{state:"hidden"});
  const delivered=(await read()).filter(post=>post.kind==="announce");
  assert.equal(delivered.length,1);
  const attempts=actions.filter(q=>q.kind==="announce");
  assert.equal(attempts.length,2);
  assert.deepEqual(attempts[1],attempts[0]);
  await api({action:"chat-remove",room,members:["d"]});await refresh(p);
  await p.waitForSelector("#chTitle:has-text('(3)')");
  assert.deepEqual(delivered[0].targets.map(t=>t.sid).sort(),["a","b"]);
  await p.click("#chMore");
  await p.click("#chAdd");
  const options=p.locator("#chOptions input");
  assert.equal(await options.first().getAttribute("value"),"c");
  assert.deepEqual(await options.evaluateAll(items=>items.slice(-2).map(e=>[e.value,e.checked,e.disabled])),
    [["a",true,true],["b",true,true]]);
  await p.fill("#chSearch","安装检查");await p.press("#chSearch","Enter");
  assert.match(await p.innerText("#chOptions"),/已在群内/);
  assert(!await p.isVisible("#chBatch"));
  assert.equal(await p.locator("#chChips button").count(),0);
  await p.fill("#chSearch","文档");await p.keyboard.press("Escape");
  assert(!await p.isVisible("#chChoose"));
  assert(await p.isVisible("#chManage"));
  await p.fill("#chLookup","向导");await p.keyboard.press("Escape");
  assert(!await p.isVisible("#chManage"));
  await p.keyboard.press("Escape");
  assert(await p.locator("#chRooms .ch-row").first().evaluate(el=>el===document.activeElement));
  assert.equal(await p.inputValue("#chFind"),"向导");
  await open();await p.click("#chMore");await p.click("#chAdd");
  const filter=q=>p.fill("#chSearch",q);
  await filter("验收人员10");await p.press("#chSearch","ArrowDown");
  await p.keyboard.press("ArrowDown");await p.keyboard.press("Enter");
  assert.deepEqual(await p.locator("#chChips button").allTextContents(),["验收人员101 ×"]);
  await p.keyboard.press("ArrowUp");await p.keyboard.press("ArrowUp");
  assert(await p.locator("#chSearch").evaluate(el=>el===document.activeElement));
  await p.click("#chClear");
  await filter("文档");await p.press("#chSearch","Enter");
  assert(await p.locator("#chSearch").evaluate(el=>el===document.activeElement));
  await p.keyboard.insertText("体验");await p.press("#chSearch","Enter");
  await filter("验收人员10");await p.click("#chBatch");
  assert.equal(await p.locator("#chChips button").count(),12);
  await p.click("#chSelected");
  assert.equal(await p.locator("#chOptions input:checked").count(),12);
  await p.click('#chOptions [value="d"]');
  assert.equal(await p.locator("#chOptions input").count(),11);
  await p.click("#chSelected");
  assert.equal(await p.inputValue("#chSearch"),"验收人员10");
  await p.click("#chBatch");
  assert.deepEqual(await p.locator("#chChips button").allTextContents(),["文档校对 ×"]);
  await p.click("#chClear");await filter("验收人员");await p.click("#chBatch");
  assert.equal(await p.locator("#chChips button").count(),127);
  await shot("bulk-selected");
  await p.setViewportSize({width:320,height:380});
  assert((await p.locator("#chOptions").boundingBox()).height>=80);
  await p.setViewportSize({width:390,height:760});
  await p.click("#chChoose .primary");
  await p.waitForSelector("#chCount:has-text('130')");
  await p.click("#chManage [data-hide]");
  await p.click(".ch-system summary");
  await api({action:"chat-send",room,text:"批量变更后仍可刷新"},true);await refresh(p);
  await p.waitForSelector(".ch-bubble:has-text('仍可刷新')");
  assert(await p.isVisible(".ch-system details[open]"));
  assert.equal(await p.innerText("#chError"),"");
  await p.click(".ch-system summary");
  await p.fill("#chText","@所有人 开始测试");await p.click("#chSend");
  await p.waitForSelector(".ch-receipts");
  assert.match(await p.innerText(".ch-receipts summary"),/排队中 129/);
  await p.click(".ch-receipts summary");
  assert.equal(await p.locator(".ch-receipts span").count(),129);
  assert(await p.locator("#chFeed").evaluate(el=>el.scrollWidth<=el.clientWidth));
  const fits=()=>p.waitForFunction(()=>{
    const feed=document.querySelector("#chFeed").getBoundingClientRect();
    const list=document.querySelector(".ch-receipts[open]")?.getBoundingClientRect();
    return list&&list.top>=feed.top&&list.bottom<=feed.bottom;
  });
  await fits();
  assert(!await p.isVisible("#chLatest"));
  await shot("bulk-receipts");
  // A short viewport still needs the header and the first row on opening.
  await p.click(".ch-receipts summary");
  await p.setViewportSize({width:320,height:360});
  await p.tap(".ch-receipts summary");
  await fits();
  await shot("short-receipts");
  await p.setViewportSize({width:390,height:760});
  const labels=await p.locator(".ch-receipts span").allTextContents();
  assert.equal(new Set(labels).size,129);
  for(const i of [0,64,128]){
    const entry=p.locator(".ch-receipts span").nth(i);
    await entry.evaluate(el=>el.scrollIntoView({block:"center"}));
    assert(await entry.evaluate(el=>{
      const r=el.getBoundingClientRect(),parent=el.parentElement;
      return r.top>=parent.querySelector("summary").getBoundingClientRect().bottom-1&&
        r.bottom<=parent.getBoundingClientRect().bottom+1&&el.scrollWidth<=el.clientWidth;
    }));
  }
  await p.locator(".ch-receipts").evaluate(list=>list.scrollTop=610);
  await api({action:"chat-reply",post:(await read()).at(-1).id,text:"已经收到"},true);
  await refresh(p);
  await p.waitForSelector(".ch-receipts[open] summary:has-text('已回复 1')");
  assert.equal(await p.locator(".ch-receipts").evaluate(list=>list.scrollTop),610);
  await p.click("#chBack");assert.equal(await p.inputValue("#chFind"),"向导");
  await p.fill("#chFind","");
  await p.click("#chContacts");await p.fill("#chFind","验收人员");
  await p.locator("#chRooms").evaluate(f=>f.scrollTop=1520);
  const row=p.locator("#chRooms [data-dm=x25]");
  await row.scrollIntoViewIfNeeded();
  const scroll=await p.locator("#chRooms").evaluate(f=>f.scrollTop);
  await row.click();await p.waitForSelector("#chWrite");
  await p.click("#chBack");
  assert.equal(await p.inputValue("#chFind"),"验收人员");
  assert.equal(await p.locator("#chRooms").evaluate(f=>f.scrollTop),scroll);
  await p.click("#chGroups");await p.setViewportSize({width:1240,height:800});
  await open();await p.waitForSelector("#chNotice");
  const delay=await hold(p,q=>q.room&&q.room!==room&&q.action==="chat-inbox");
  await p.click(".ch-row:has-text('另一组')");await delay.hit;
  assert.equal(await p.textContent("#chNotice"),"");
  assert(await p.isDisabled("#chMore"));
  await delay.release();await p.waitForSelector("#chNotice:has-text('只在另一组')");
  await p.click("#chMore");
  assert.equal(await p.inputValue("#chManage textarea"),"只在另一组可见的公告");
  await p.click("#chManage [data-hide]");
  await p.click(".ch-row:has-text('批量空群')");
  await p.waitForSelector("#chTitle:has-text('(103)')");
  await p.click("#chMore");
  assert.equal(await p.inputValue("#chManage textarea"),"");
  assert.equal(await p.textContent("#chNotice"),"");
  const large=(await list()).find(r=>r.title==="批量空群").id;
  const n=actions.filter(a=>a.action==="chat-send").length;
  await p.fill("#chManage textarea","这只是草稿");
  for(const checked of [false,true]){
    await p.setChecked("#chManage [name=notify]",checked);
    await p.fill("#chLookup","验收人员012");await p.press("#chLookup","Enter");
    assert(!await p.isVisible("#chConfirm"));
    assert.equal(await p.inputValue("#chManage textarea"),"这只是草稿");
  }
  await shot("search-103");
  await p.click("#chManage [data-hide]");
  assert.equal(actions.filter(a=>a.action==="chat-send").length,n);
  const actual=await api({action:"chat-inbox",room:large,as_sid:"x12"});
  assert.equal(actual.notice,"");
  assert.equal(actual.posts.length,1);
  assert(actual.posts[0].kind==="membership"&&actual.posts[0].body.length>180);
  await p.click("#chCreate");await filter("文档");await p.press("#chSearch","Enter");
  await p.press("#chChoose [name=title]","Enter");
  assert.equal(actions.filter(a=>a.action==="chat-create").length,0);
  const create=await hold(p,q=>q.action==="chat-create");
  await p.dblclick("#chChoose .primary");await create.hit;
  await p.keyboard.press("Enter");
  const old=await hold(p,q=>q.action==="chat-inbox"&&!q.room&&!q.as_sid);
  await create.release();await old.hit;
  await p.waitForSelector("#chChoose",{state:"hidden"});
  await p.selectOption("#chWho","a");
  await p.waitForSelector("#chRooms .ch-row");await old.release();
  assert.equal(actions.filter(a=>a.action==="chat-create").length,1);
  assert.equal((await list()).filter(r=>r.title).length,17);
  assert.deepEqual(await p.locator("#chRooms b").allTextContents(),["发布前夜"]);
  await p.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().as_sid==="a");
  await shot("after-create");
  assert.equal(await p.inputValue("#chWho"),"a");
  assert(!(await p.innerText("#chRooms")).includes("另一组"));
  assert.deepEqual(await p.locator("#chRooms b").allTextContents(),["发布前夜"]);
  assert(!await p.isVisible("#chWrite"));
  await done();
}

async function composer(browser){
  const {p,api,open,shot,done}=await launch(browser,1220);
  const actions=[];
  p.on("request",r=>{
    if(r.url().endsWith("/api")&&r.postDataJSON().action.startsWith("chat-"))actions.push(r.postDataJSON());
  });
  const sends=()=>actions.filter(a=>a.action==="chat-send");
  const room=(await api({action:"chat-inbox"})).rooms[0].id;
  const posts=async()=>(await api({action:"chat-inbox",room})).posts;
  const value=()=>p.inputValue("#chText"),type=text=>p.fill("#chText",text);
  const press=key=>p.press("#chText",key);
  const sent=()=>p.waitForFunction(()=>document.querySelector("#chText").value==="");
  await open();
  const reply=".ch-post:has-text('入群前的记录') .ch-reply";
  await p.waitForSelector("#chFeed [data-at=z]");
  assert(await p.isDisabled("#chFeed [data-at=z]"));
  await p.click("#chAt");
  assert.equal(await p.locator("#chPicker [data-at=z]").count(),0);
  assert.equal(await p.locator("#chPicker [data-at=all]").count(),1);
  await type("");
  await p.focus(reply);await p.keyboard.press("Enter");
  assert(await p.isVisible("#chQuote"));
  await p.click("#chAlsoAt");
  assert.equal(await value(),"@安装检查 ");
  await press("Escape");
  assert(!await p.isVisible("#chQuote"));
  await type("");
  await p.click(reply);
  await p.click("#chQuoteOpen");
  await p.waitForSelector("#chOriginal .ch-original-text:has-text('入群前的记录')");
  await p.keyboard.press("Escape");await p.focus("#chText");

  // Chromium composition, followed by a keyCode 229 event as sent by some IMEs.
  const ime=await p.context().newCDPSession(p);
  await ime.send("Input.imeSetComposition",{text:"第一行",selectionStart:3,selectionEnd:3});
  await p.keyboard.press("Enter");
  await ime.send("Input.insertText",{text:"第一行"});
  assert.equal((await value()).trim(),"第一行");
  assert.equal(sends().length,0);
  await type("第一行");
  await p.dispatchEvent("#chText","keydown",{key:"Enter",keyCode:229,bubbles:true,cancelable:true});
  await press("Shift+Enter");await p.keyboard.insertText("第二行");
  assert.equal(await value(),"第一行\n第二行");
  assert.equal(sends().length,0);
  await press("Enter");await sent();
  const quoted=(await posts()).at(-1);
  assert.match(quoted.body,/^「引用 #\d+」\n第一行\n第二行$/);
  assert.deepEqual(quoted.targets,[]);
  await p.waitForSelector(".ch-bubble [data-ref]:has-text('安装检查')");

  // The quoted source predates c's membership. It must not be copied to the
  // post body, leaked from the owner's cache, or accessible by opening a link.
  await p.selectOption("#chWho","c");
  await p.waitForSelector("#chReadOnly");
  await p.waitForSelector(".ch-bubble [data-ref]");
  const begin=actions.length;
  await p.click(".ch-bubble [data-ref]");
  await p.waitForSelector("#chOriginal:has-text('无法查看')");
  assert(!(await p.textContent("#chat")).includes("入群前的记录"));
  await p.keyboard.press("Escape");
  assert.equal(await p.locator(".ch-reply").count(),0);
  await refresh(p);
  await p.click("#chContacts");
  await p.waitForSelector("#chRooms .ch-empty:has-text('暂无私聊')");
  assert.equal(await p.locator("#chRooms [data-dm]").count(),0);
  assert(actions.slice(begin).every(a=>a.action==="chat-inbox"&&a.as_sid==="c"&&!a.mark));
  await p.selectOption("#chWho","user");
  await p.click("#chGroups");await open();
  await p.waitForSelector("#chPresence");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});

  await p.click("#chAt");await press("Tab");await p.keyboard.press("Escape");
  assert(!await p.isVisible("#chPicker"));
  assert(await p.isVisible("#chat"));
  await type("请核对，@验收");
  assert.equal(await p.locator("#chPicker button").count(),2);
  await press("ArrowDown");await press("ArrowDown");
  await p.evaluate(()=>{
    window.changes=[];
    const observer=new MutationObserver(entries=>window.changes.push(...entries.map(m=>m.type)));
    for(const id of ["chRows","chWrite"])observer.observe(document.getElementById(id),{subtree:true,childList:true,attributes:true,characterData:true});
    window.stopWatching=()=>{observer.disconnect();return window.changes};
  });
  const unchanged=p.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().room===room);
  await refresh(p);await (await unchanged).finished();
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  assert.deepEqual(await p.evaluate(()=>window.stopWatching()),[]);
  assert(await p.locator("#chText").evaluate(el=>el===document.activeElement));
  await shot("mention");
  await press("Enter");
  assert.equal(await value(),"请核对，@验收协作组-数据清理.记录核验_1 ");
  assert.equal(sends().length,1);
  await p.check("#chUrgent");
  assert(await p.isEnabled("#chSend"));
  await p.click("#chAt");await p.click('#chPicker [data-at="a"]');
  assert(await p.isDisabled("#chSend"));
  assert.match(await p.innerText("#chHint"),/一位/);
  await press("Enter");
  await type("请核对，@验收协作组-数据清理.记录核验_1 确认");
  await press("Enter");await sent();
  assert.equal(sends().length,2);
  assert.equal(sends()[1].kind,"urgent");
  assert.deepEqual(sends()[1].targets,["r1"]);
  assert.equal((await posts()).at(-1).targets[0].sid,"r1");
  assert(!await p.isChecked("#chUrgent"));

  // The first request succeeded but its acknowledgement was lost. A manual
  // retry reuses its nonce and must not overwrite the next draft.
  const slow=await hold(p,a=>a.action==="chat-send"&&a.room===room);
  await type("待核对的记录");await press("Enter");await slow.hit;
  await type("下一条草稿");await press("Enter");
  assert(await p.isDisabled("#chSend"));
  assert.equal(sends().length,3);
  await p.click("#chContacts");await p.click('[data-dm="a"]');
  await p.waitForSelector("#chWrite");
  assert.equal(await value(),"");
  await type("仅限私聊的草稿");
  await slow.release(true);
  assert(!await p.isVisible("#chFailed"));
  assert.equal(await value(),"仅限私聊的草稿");
  await press("Enter");await sent();
  assert.deepEqual(sends()[3].targets,["a"]);
  await type("向导的私密草稿");
  await p.click("#chGroups");await open();
  await p.waitForSelector("#chFailed:has-text('待核对的记录')");
  assert.equal(await value(),"下一条草稿");
  await p.waitForSelector(".ch-bubble:has-text('待核对的记录')");
  await shot("retry");
  await p.click("#chRetry");
  await p.waitForSelector("#chSend:enabled");
  assert.equal(sends()[4].request_id,sends()[2].request_id);
  assert.equal((await posts()).filter(r=>r.body==="待核对的记录").length,1);
  assert.equal(await value(),"下一条草稿");
  const pending=await hold(p,a=>a.action==="chat-send");
  await press("Enter");await pending.hit;
  await p.keyboard.insertText("继续输入");await pending.release();
  await p.waitForSelector("#chSend:enabled");
  assert.equal(await value(),"继续输入");
  await api({action:"chat-send",room,text:"长记录"+"LibreOffice导入".repeat(80)},true);
  await refresh(p);
  await p.waitForSelector(".ch-long");
  await p.click(".ch-long summary");
  await p.waitForSelector("#chLatest:visible");
  assert(await p.locator("#chFeed").evaluate(f=>f.scrollWidth<=f.clientWidth));
  await p.click("#chLatest");
  assert(await p.locator("#chFeed").evaluate(f=>Math.abs(f.scrollHeight-f.clientHeight-f.scrollTop)<2));
  // Selected names must not follow a reassignment to a different SID.
  const oldName="验收协作组-数据清理.记录核验_0";
  await type("@验收");await p.click("#chPicker [data-at=r0]");
  await p.keyboard.insertText("请核对");
  const beforeRename=sends().length;
  await api({action:"rename",sid:"r0",name:oldName,new_name:"原验收人"});
  await api({action:"rename",sid:"r1",name:"验收协作组-数据清理.记录核验_1",new_name:oldName});
  await p.waitForFunction(name=>data.bySid.get("r1").name===name,oldName,{timeout:8000});
  await p.keyboard.insertText("一遍");await press("Enter");
  assert(await p.isDisabled("#chSend"));
  assert.match(await p.innerText("#chHint"),/重新点名/);
  assert.equal(sends().length,beforeRename);
  await type("@原验");await press("Enter");await p.keyboard.insertText("请核对");
  await press("Enter");await sent();
  assert.deepEqual(sends().at(-1).targets,["r0"]);
  // A send can commit before its response arrives. Editing the text during
  // that interval must not reassign a retained mention to the new namesake.
  await type("@原验");await p.click("#chPicker [data-at=r0]");
  await p.keyboard.insertText("请核对");
  const receipt=await hold(p,q=>q.action==="chat-send");
  await press("Enter");await receipt.hit;
  const submitted=sends().length;
  await api({action:"rename",sid:"r0",name:"原验收人",new_name:"复核人"});
  await api({action:"rename",sid:"r1",name:oldName,new_name:"原验收人"});
  await p.waitForFunction(()=>$("chHint").textContent.includes("重新点名"),null,{timeout:8000});
  await press("End");await p.keyboard.insertText("新增项");
  await receipt.release();
  await p.waitForFunction(()=>$("chSend").textContent==="发送");
  assert.equal(await value(),"@原验收人 请核对新增项");
  assert.match(await p.innerText("#chHint"),/重新点名/);
  assert(await p.isDisabled("#chSend"));
  await press("Enter");
  assert.deepEqual((await posts()).at(-1).targets.map(t=>t.sid),["r0"]);
  assert.equal(sends().length,submitted);
  await type("");await type("@原验");await p.click("#chPicker [data-at=r1]");
  await p.keyboard.insertText("请核对新增项");await press("Enter");await sent();
  assert.deepEqual((await posts()).at(-1).targets.map(t=>t.sid),["r1"]);
  // Quoting the announcement must not inherit its mentions or create a reply.
  const source=await api({action:"chat-send",room,kind:"notice",text:"@所有人 @不存在 @向导 明天复查",targets:[]});
  await refresh(p);
  const quote='[data-quote="'+source.id+'"]',preview="主人 · ＠所有人 ＠不存在 ＠向导 明天复查 引用 #"+source.id;
  await p.click(quote);
  assert.equal(await p.textContent("#chQuoteOpen"),preview);
  assert.match(await p.innerText("#chHint"),/全群可见 · 引用不点名/);
  await p.click("#chCancelQuote");
  assert(!await p.isVisible("#chQuote"));
  await p.click(quote);await type("我已读过");await press("Enter");await sent();
  await p.waitForSelector('.ch-bubble [data-ref="'+source.id+'"][data-resolved]');
  assert.equal(await p.textContent('.ch-bubble [data-ref="'+source.id+'"]'),preview);
  await p.click(quote);await type("@安装");
  const previous=sends().length;
  await press("Enter");
  assert.equal(sends().length,previous);
  assert.equal(await value(),"@安装检查 ");
  assert.match(await p.innerText("#chHint"),/全群可见 · 点名 1 人/);
  await shot("quote");
  await p.keyboard.insertText("一起核对");await press("Enter");await sent();
  const [plain,directed]=(await posts()).slice(-2);
  assert.deepEqual(plain.targets,[]);
  assert.deepEqual(directed.targets.map(t=>t.sid),["b"]);
  assert.equal(directed.body,"「引用 #"+source.id+"」\n@安装检查 一起核对");
  assert.equal(plain.reply,null);assert.equal(directed.reply,null);

  // Chrome's final input can still be composing. Committing pinyin must give
  // the same recipients as inserting the corresponding text directly.
  const options=()=>p.locator("#chPicker [data-at]").evaluateAll(rows=>rows.map(el=>el.dataset.at));
  const phonetic=text=>ime.send("Input.imeSetComposition",{text,selectionStart:text.length,selectionEnd:text.length});
  await p.click(quote);await type("@前端");
  const matches=await options(),beforeIME=sends().length;
  assert.deepEqual(matches,["f","g","h"]);
  await phonetic("sheji");await phonetic("");
  assert.deepEqual(await options(),matches);
  await type("@");assert.equal((await options()).length,9);
  await phonetic("qianduan");assert(!await p.isVisible("#chPicker"));
  await ime.send("Input.insertText",{text:"前端"});
  assert.equal(await value(),"@前端");
  assert.deepEqual(await options(),matches);
  await press("ArrowDown");await press("Enter");
  assert.equal(await value(),"@前端设计 ");
  assert(await p.isVisible("#chQuote"));
  assert.equal(sends().length,beforeIME);
  await press("Enter");await sent();
  assert.deepEqual(sends().at(-1).targets,["f"]);
  assert.deepEqual((await posts()).at(-1).targets.map(t=>t.sid),["f"]);
  await ime.detach();
  // A key can arrive before selectionchange is delivered.
  await type("@安装 @前端");
  await p.locator("#chText").evaluate(el=>{
    el.setSelectionRange(3,3);
    for(const key of ["ArrowDown","Enter"])el.dispatchEvent(new KeyboardEvent("keydown",{key,bubbles:true,cancelable:true}));
  });
  assert.equal(await value(),"@安装检查  @前端");
  assert.equal(sends().length,beforeIME+1);
  // A live roster update can move an option or remove it completely.
  const remove=async(sid,count)=>{
    await api({action:"chat-remove",room,members:[sid]});await refresh(p);
    await p.waitForSelector("#chTitle:has-text('("+count+")')");
  };
  const selected=()=>p.locator('#chPicker [aria-selected="true"]').getAttribute("data-at");
  await type("@前端");await press("ArrowDown");await press("ArrowDown");
  assert.equal(await selected(),"g");
  await remove("f",9);
  assert.deepEqual(await options(),["g","h"]);
  assert.equal(await selected(),"g");
  await press("Enter");assert.equal(await value(),"@前端复核 ");
  await press("Enter");await sent();
  assert.deepEqual((await posts()).at(-1).targets.map(t=>t.sid),["g"]);
  const prior=sends().length;
  await type("@");await press("ArrowDown");assert.equal(await selected(),"a");
  await remove("a",8);
  assert(!(await options()).includes("a"));
  assert.equal(await p.locator('#chPicker [aria-selected="true"]').count(),0);
  await press("Enter");assert.equal(await value(),"@");
  await press("Escape");await press("Enter");
  assert(await p.isDisabled("#chSend"));
  assert.equal(await value(),"@");
  await type("请核对 @文");assert.equal(await selected(),"c");
  await remove("c",7);
  assert.deepEqual(await options(),[]);
  await press("Enter");assert.equal(await value(),"请核对 @文");
  assert.equal(sends().length,prior);
  await type("请核对 @安装");await p.click("#chPicker [data-at=b]");
  await press("Enter");await sent();
  const latest=(await posts()).at(-1);
  assert.equal(latest.body,"请核对 @安装检查");
  assert.deepEqual(latest.targets.map(t=>t.sid),["b"]);
  await p.click("#chContacts");await p.fill("#chFind","仅限私聊");
  assert.equal(await p.locator("#chRooms .ch-row").count(),1);
  await p.press("#chFind","ArrowDown");
  assert(await p.locator("#chRooms .ch-row").evaluate(el=>el===document.activeElement));
  await p.keyboard.press("Enter");
  await p.waitForSelector("#chWrite");
  assert.equal(await value(),"向导的私密草稿");
  await p.selectOption("#chWho","b");
  assert.equal(await value(),"");
  assert(!await p.isVisible("#chWrite"));
  assert(!(await p.textContent("#chat")).includes("仅限私聊"));
  await done();
}
async function shortFeed(browser,width,height){
  const {p,open,api,done}=await launch(browser,width);
  const room=(await api({action:"chat-inbox"})).rooms[0].id;
  const size=height=>p.setViewportSize({width,height});
  const checkBottom=async()=>{
    await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    const gap=await p.locator("#chFeed").evaluate(f=>f.scrollHeight-f.clientHeight-f.scrollTop);
    assert(Math.abs(gap)<=2,"unexpected bottom gap: "+gap);
    assert(!await p.isVisible("#chLatest"));
  };
  await size(height);await open();await p.waitForSelector("#chFeed .ch-post");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  await checkBottom();
  // Tap @ directly, without first focusing the textarea.
  await p.tap("#chAt");await checkBottom();
  await p.tap("#chPicker [data-at=a]");await checkBottom();
  await p.keyboard.insertText("短屏点名 "+width);await p.tap("#chSend");
  await p.waitForSelector('.mine:has-text("短屏点名 '+width+'")');await checkBottom();
  await size(740);await p.tap("#chText");await size(340);
  await p.tap("#chAt");await p.keyboard.press("Escape");
  await p.fill("#chText","正常输入 "+width);await checkBottom();
  await p.keyboard.press("Enter");await p.waitForSelector('.mine:has-text("正常输入 '+width+'")');
  await size(height);await checkBottom();
  // The same resizes must not pull a reader away from earlier posts.
  await p.locator("#chFeed").evaluate(f=>f.scrollTop-=1250);
  await p.waitForSelector("#chLatest");
  const anchor=()=>p.locator("#chFeed").evaluate(f=>{
    const y=f.getBoundingClientRect().top;
    const el=[...f.querySelectorAll("[data-post]")].find(e=>e.getBoundingClientRect().top>=y);
    return [el.dataset.post,Math.round(el.getBoundingClientRect().top-y)];
  });
  const before=await anchor();
  await p.tap("#chAt");await p.keyboard.press("Escape");await p.fill("#chText","");
  await Promise.all(Array.from({length:6},(_,i)=>api({action:"chat-send",room,text:"新到 "+width+"-"+i},true)));
  await refresh(p);await p.waitForSelector("#chLatest:has-text('6 条新消息')");
  assert.deepEqual(await anchor(),before);
  assert.equal((await api({action:"chat-inbox"})).rooms[0].unread,6);
  await p.tap("#chLatest");await checkBottom();
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  // A touch may end over the next member if a refresh replaces the row
  // under the finger. Chromium then synthesizes a click at the old position.
  await p.tap("#chAt");
  const option=p.locator("#chPicker [data-at=a]");
  const {x,y,width:w,height:h}=await option.boundingBox();
  const touch=await p.context().newCDPSession(p);
  await touch.send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[{x:x+w/2,y:y+h/2}]});
  await api({action:"chat-remove",room,members:["a"]});await refresh(p);
  await option.waitFor({state:"detached"});
  await touch.send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});
  await touch.detach();
  assert.equal(await p.inputValue("#chText"),"@");
  assert(await p.isDisabled("#chSend"));
  await p.tap("#chPicker [data-at=b]");
  assert.equal(await p.inputValue("#chText"),"@安装检查 ");
  // A visible cancellation for someone no longer in this group is final.
  await checkBottom();
  await p.locator("#chFeed").evaluate(f=>f.scrollTop=0);
  const old=p.locator('.ch-post:has-text("旧点名")');
  await old.scrollIntoViewIfNeeded();
  assert.match(await old.innerText(),/已取消/);
  const extra=[];
  p.on("request",r=>{
    if(r.url().endsWith("/api")&&r.postDataJSON().before)extra.push(r.postDataJSON().before);
  });
  await api({action:"chat-send",room,text:"回执核对 "+width},true);
  await refresh(p);await p.waitForSelector('.ch-post:has-text("回执核对 '+width+'")');
  assert.deepEqual(extra,[]);
  await api({action:"chat-add",room,members:["a"]});
  await done();
}
async function entry(browser){
  const p=await browser.newPage(),calls=[],errors=[];
  p.setDefaultTimeout(5000);
  p.on("pageerror",e=>errors.push(e.message));
  await p.addInitScript(key=>sessionStorage.setItem("space-key",key),process.env.TAB_KEY);
  // Terminate every socket in this fixture. Only the workbench may send a hello.
  await p.routeWebSocket("**/*",ws=>ws.onMessage(raw=>{
    const hello=JSON.parse(raw);
    if(!hello.sid)return;
    calls.push([new URL(ws.url()).pathname,hello.sid,hello.if_free]);
    ws.send(JSON.stringify({cols:hello.cols,rows:hello.rows,ready:true}));
  }));
  const url=process.argv[2]+"/#chat",ready=()=>p.waitForSelector("#chat[open] [data-room]");
  await p.goto(url);await ready();
  await p.selectOption("#chWho","a");await ready();
  await p.evaluate(()=>refresh());
  assert.equal(p.url(),url);
  await p.reload();await ready();
  assert.equal(await p.evaluate(()=>sessionStorage.getItem("agent:"+data.cwd)),null);
  await p.click("#chCreate");await p.keyboard.press("Escape");
  await ready();assert.deepEqual(calls,[]);
  await p.keyboard.press("Escape");await p.waitForFunction(()=>cli.ready);
  assert.deepEqual(calls,[["/terminal","a",true]]);
  for(const byHash of [true,false]){
    if(byHash)await p.goto(url);
    else await p.click("#chatBtn");
    await ready();await p.evaluate(()=>refresh());
    assert(await p.evaluate(()=>cli.ready));
    await p.locator("#chat [data-exit]:visible").first().click();
    await p.waitForFunction(()=>location.hash==="#agent=a"&&cli.ready);
  }
  await p.click("#toLog");await p.waitForSelector('#scroll[data-current="a"]');
  await p.fill("#prompt","工作台草稿");
  await p.goto(url);await ready();await p.keyboard.press("Escape");
  await p.waitForFunction(()=>location.hash==="#agent=a&view=log");
  assert.equal(await p.inputValue("#prompt"),"工作台草稿");
  const pending=await hold(p,q=>q.action==="state"&&!q.sid&&!q.state_version);
  await p.click("#toCLI");await pending.hit;
  await p.click("#chatBtn");await ready();await pending.release();
  await p.evaluate(()=>refresh());
  assert.deepEqual(calls,[["/terminal","a",true]]);
  await p.keyboard.press("Escape");await p.waitForFunction(()=>cli.ready);
  assert.equal(calls.length,2);

  // The first snapshot may arrive after #agent=a has changed to #chat.
  // Neither falling back to the log nor a late response may swallow the hash.
  for(const fields of [{terminal:"attached"},{closed_at:1}]){
    await p.evaluate(()=>history.replaceState(null,"","#agent=a"));
    const state=async route=>{
      if(route.request().postDataJSON().action!=="state")return route.fallback();
      const response=await route.fetch(),json=await response.json();
      if(json.agents)Object.assign(json.agents.find(a=>a.sid==="a"),fields);
      await route.fulfill({response,json});
    };
    await p.route("**/api",state);
    const initial=await hold(p,q=>q.action==="state"&&!q.sid&&!q.state_version);
    await p.reload();await initial.hit;
    await p.goto(url);await ready();await initial.release();
    await p.evaluate(()=>refresh());
    assert.equal(p.url(),url);assert(await p.isVisible("#chat[open]"));
    await p.keyboard.press("Escape");
    await p.waitForFunction(()=>location.hash==="#agent=a&view=log");
    assert.equal(calls.length,2);
    await p.unroute("**/api",state);
  }
  assert.deepEqual(errors,[]);
  await p.close();
}
async function firstGroup(browser){
  const {p,api,shot,done}=await launch(browser,1220);
  await p.waitForSelector("#chFirst");
  assert(!await p.locator("#chat").getByText("选择群聊").isVisible());
  await shot("first");
  await p.fill("#chFind","不存在");
  assert(!await p.isVisible("#chFirst"));
  assert.match(await p.innerText("#chRooms"),/没有匹配/);
  await p.fill("#chFind","");
  await p.click("#chGoContacts");
  await p.waitForSelector("#chRooms [data-dm]");
  assert.equal((await api({action:"chat-inbox"})).rooms.length,0);
  await p.click("#chGroups");await p.click("#chFirst");
  await p.waitForSelector("#chChoose[open]");await p.keyboard.press("Escape");
  await p.selectOption("#chWho","a");await p.waitForSelector("#chRooms .ch-empty:has-text('还没有加入群聊')");
  assert.equal(await p.locator("#chat :is(#chCreate,#chFirst,#chGoContacts):visible").count(),0);
  await p.selectOption("#chWho","user");await p.waitForSelector("#chFirst");
  await p.setViewportSize({width:320,height:340});
  await p.waitForSelector("#chRooms #chFirst");await shot("first");
  await p.click("#chFirst");await p.check("#chOptions [value=a]");
  await p.click("#chChoose .primary");await p.waitForSelector("#chPresence");
  assert.match(await p.innerText("#chTitle"),/向导/);
  await p.click("#chBack");
  assert(!await p.isVisible("#chFirst"));
  assert.equal(await p.locator("#chRooms .ch-row").count(),1);
  await done();
}
// The first scroll can arrive on either side of the scroll event for
// opening the view, before ResizeObserver reports the initial layout.
async function firstScroll(browser){
  const {p,open,done}=await launch(browser,1220);
  const pages=[];
  p.on("request",r=>{
    if(!r.url().endsWith("/api"))return;
    const {action,before}=r.postDataJSON();
    if(action==="chat-trace"&&before)pages.push(before);
  });
  await open();await p.waitForSelector("#chPresence");
  await p.fill("#chText","保留草稿");
  for(const frame of [false,true]){
    await p.evaluate(frame=>{
      const rows=$("chRows"),feed=$("chFeed");
      new MutationObserver((_,observer)=>{
        if(rows.childElementCount!==50||!rows.querySelector(".ch-event"))return;
        observer.disconnect();
        window.firstPage={before:rows.firstElementChild.post.seq,gap:feed.scrollHeight-feed.clientHeight-feed.scrollTop};
        const up=()=>{feed.scrollTop=0};
        if(frame)requestAnimationFrame(up);else up();
      }).observe(rows,{childList:true});
    },frame);
    await p.click("#chTrace");
    await p.waitForSelector('[data-refid="formal-8"] summary');
    const {before,gap}=await p.evaluate(()=>window.firstPage);
    assert(Math.abs(gap)<=1);
    assert.deepEqual(pages.splice(0),[before]);
    assert.equal(await p.locator(".ch-event").count(),62);
    assert(await p.isVisible("#chLatest"));
    await p.click("#chTrace");await p.waitForSelector("#chPresence");
    assert.equal(await p.inputValue("#chText"),"保留草稿");
  }
  await done();
}
// A fast swipe into the top edge can still be rebounding after the first
// frame at the bottom. Check the last bubble again across a normal poll.
async function quickReturn(browser,width,height){
  const {p,open,api,done}=await launch(browser,width);
  await p.setViewportSize({width,height});
  const inbox=async()=>(await api({action:"chat-inbox"})).rooms[0];
  const room=(await inbox()).id,feed=p.locator("#chFeed");
  const touch=await p.context().newCDPSession(p);
  await open();await p.waitForSelector("#chFeed .ch-post");
  await feed.evaluate(f=>f.scrollTop=120);
  await p.waitForSelector("#chLatest");
  await Promise.all(Array.from({length:6},(_,i)=>api({action:"chat-send",room,text:"集合时间 "+height+"-"+i},true)));
  await refresh(p);await p.waitForSelector("#chLatest:has-text('6 条新消息')");
  assert.equal((await inbox()).unread,6);
  const r=await feed.boundingBox(),x=r.x+r.width*.75,y=r.y+21;
  const finger=(type,dy)=>touch.send("Input.dispatchTouchEvent",{type,touchPoints:type==="touchEnd"?[]:[{x,y:y+dy}]});
  await finger("touchStart",0);
  for(let i=1;i<=5;i++)await finger("touchMove",(r.height-55)*i/5);
  await p.waitForTimeout(60);await finger("touchEnd");
  await p.waitForTimeout(105);
  assert.equal(await feed.evaluate(f=>f.scrollTop),0);
  await p.tap("#chLatest");
  await p.waitForTimeout(900);
  await p.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().room===room);
  const gap=await feed.evaluate(f=>f.scrollHeight-f.clientHeight-f.scrollTop);
  assert(Math.abs(gap)<=1,"gap after one tap: "+gap);
  assert(!await p.isVisible("#chLatest"));
  assert(await feed.evaluate(f=>{
    const last=$("chRows").lastElementChild.querySelector(".ch-bubble").getBoundingClientRect();
    const area=f.getBoundingClientRect();
    return last.top>=area.top&&last.bottom<=area.bottom;
  }));
  assert.equal((await inbox()).unread,0);
  await touch.detach();await done();
}
async function usage(browser,width){
  const {p,open,back,done}=await launch(browser,width,width===320);
  await p.waitForFunction(()=>document.getElementById("chCost").textContent.includes("$4.41"));
  await open();
  await p.waitForSelector("#chPresence [data-usage]");
  assert.match(await p.innerText("#chPresence"),/110K tokens · ≈ \$0.5160/);
  await p.locator("#chPresence [data-usage]").first().click();
  assert.match(await p.innerText("#cuTotal"),/525.1K tokens · ≈ \$4.41\*/);
  assert.match(await p.innerText("#cuRows"),/暂无报价/);
  assert.match(await p.innerText("#cuRows"),/暂无用量记录/);
  await p.click("#chUsage summary");
  assert.equal(await p.locator(".cu-scroll").evaluate(el=>el.scrollWidth-el.clientWidth),0);
  await p.click("#chUsage [data-hide]");
  await back();await p.click("#chCost");await p.waitForSelector("#cuRows .cu-row");
  await p.keyboard.press("Escape");
  await p.selectOption("#chWho","a");
  await p.waitForSelector("#chCost",{state:"hidden"});
  await done();
}
(async()=>{
  const browser=await chromium.launch();
  try{
    if(process.argv[3]==="usage")for(const w of [1220,320])await usage(browser,w);
    else if(process.argv[3]==="entry")await entry(browser);
    else if(process.argv[3]==="short")for(const [w,h] of [[320,568],[390,430]])await shortFeed(browser,w,h);
    else if(process.argv[3]==="first")await firstGroup(browser);
    else if(process.argv[3]==="history")await history(browser);
    else if(process.argv[3]==="first-scroll")await firstScroll(browser);
    else if(process.argv[3]==="quick-return")for(const [w,h] of [[390,844],[320,568],[390,430]])await quickReturn(browser,w,h);
    else if(process.argv[3]==="members")await members(browser);
    else if(process.argv[3]==="compose")await composer(browser);
    else for(const width of [1220,390,320])await exercise(browser,width);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
