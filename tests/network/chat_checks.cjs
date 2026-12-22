const assert=require("node:assert/strict"), {chromium}=require("playwright");
async function launch(browser,width,dark=false){
  const mobile=width<=700,ctx=await browser.newContext({viewport:{width,height:mobile?640:780},locale:"zh-CN",isMobile:mobile,hasTouch:mobile,colorScheme:dark?"dark":"light"});
  const p=await ctx.newPage(),errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.setDefaultTimeout(5000);
  await p.addInitScript(key=>sessionStorage.setItem("space-key",key),process.env.TAB_KEY);
  await p.goto(process.argv[2]+"/#agent=a&view=log");
  await p.waitForSelector('#scroll[data-current="a"]');
  if(mobile)await p.click("#toggle");
  await p.click("#chatBtn");
  const api=async(data,peer=false)=>{
    const r=await ctx.request.post(process.argv[2]+(peer?"/peer":"/api"),{
      headers:{"X-KoKoRo":"1",...(peer?{"X-Codex-Thread":"thread-b"}:{"X-Space-Key":process.env.TAB_KEY})},data
    });
    assert.equal(r.status(),200);
    return r.json();
  };
  const shot=name=>process.env.WATCH_SHOTS&&p.screenshot({path:process.env.WATCH_SHOTS+"/"+name+"-"+width+".png"});
  const done=async()=>{await ctx.close();assert.deepEqual(errors,[])};
  const open=()=>p.locator(".ch-row").filter({hasText:"发布前夜"}).first().click();
  const back=async()=>{if(mobile)await p.click("#chBack")};
  return {p,open,back,api,shot,done};
}
async function exercise(browser,width){
  const {p,open,back,done}=await launch(browser,width);
  assert.equal(await p.getAttribute("#chGroups","aria-pressed"),"true");
  assert.equal(await p.locator("[data-dm]").count(),0);
  await p.fill("#chFind","向导");await open();
  await p.waitForSelector("#chNotice");
  assert.match(await p.innerText("#chPresence"),/我 · 离线/);
  assert.match(await p.innerText("#chPresence"),/安装检查 · 运行中/);
  assert(await p.locator("#chNotice").textContent().then(t=>t.includes("进展")));
  const intro=p.locator(".ch-post").filter({hasText:"大家好"});
  assert.match(await intro.innerText(),/安装检查 · 排队中/);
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
  await p.selectOption("#chWho","e");
  await p.waitForSelector("#chRooms .ch-empty");
  assert(!await p.locator("#chRooms").innerText().then(t=>t.includes("发布前夜")));
  await p.selectOption("#chWho","user");
  await p.click("#chCreate");
  const filter=q=>p.fill("#chSearch",q);
  const pick=s=>p.check('#chOptions input[value="'+s+'"]');
  const confirm=()=>p.click("#chChoose .primary");
  await p.fill('#chChoose [name=title]',"新群"+width);
  await filter("文档");await pick("c");
  await filter("体验");await pick("d");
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
async function hold(p,match){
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
    const response=await route.fetch();
    notify();
    const drop=await gate;
    if(drop)await route.abort("failed");
    else await route.fulfill({response});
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
  await open();
  await p.waitForSelector("#chFeed [data-ref]");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  assert.equal((await group()).unread,0);
  assert.equal(marks.length,1);
  assert(await bottom());
  // Both automatic prepends must keep the same partially visible record at the same y.
  const position=()=>p.evaluate(()=>{
    const f=document.getElementById("chFeed"),y=f.getBoundingClientRect().top;
    const row=[...f.querySelectorAll("[data-post]")].find(e=>e.getBoundingClientRect().bottom>y);
    return [row.dataset.post,row.getBoundingClientRect().top-y];
  });
  for(const n of [100,127]){
    const earlier=await hold(p,q=>q.before&&q.room===room);
    await p.locator("#chFeed").evaluate(f=>f.scrollTop=88);
    await earlier.hit;
    const [id,top]=await position();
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
  for(let i=0;i<53;i++)await post("突发消息 "+i);
  await refresh(p);
  await p.waitForSelector(".ch-bubble:has-text('突发消息 52')");
  assert.deepEqual(await position(),before);
  assert.equal(await p.evaluate(()=>String(getSelection())),selected);
  const all=await ids();
  assert.equal(all.length,180);
  assert(all.every((v,i)=>!i||all[i-1]<v));
  assert.equal((await group()).unread,53);
  assert.match(await p.innerText("#chLatest"),/53/);
  await shot("history-anchor");
  await p.click("#chLatest");
  await p.waitForSelector("#chRooms .chosen em",{state:"detached"});
  assert.equal((await group()).unread,0);
  assert(await bottom());
  await p.click("#chMore");await post("弹窗遮挡中");await refresh(p);
  await p.waitForSelector(".ch-bubble:has-text('弹窗遮挡中')",{state:"attached"});
  assert.equal((await group()).unread,1);
  await p.keyboard.press("Escape");
  await p.waitForSelector("#chManage",{state:"hidden"});
  await p.selectOption("#chWho","a");
  await p.waitForSelector("#chReadOnly");
  await p.waitForSelector("#chFeed .ch-post");
  const n=(await group("a")).unread;
  await refresh(p);
  await api({action:"chat-remove",room,members:["a"]});await refresh(p);
  await p.waitForSelector("#chRooms .ch-empty");
  assert.equal(await p.locator("#chFeed [data-post]").count(),0);
  assert(!await p.isVisible("#chNotice"));
  assert.equal(marks.some(q=>q.as_sid),false);
  assert(n>0);
  await api({action:"chat-add",room,members:["a"]});await refresh(p);
  await open();await p.waitForSelector(".ch-system");
  assert.equal(await p.locator(".ch-post").count(),0);
  await p.click("#chContacts");
  await p.waitForSelector(".ch-row:has-text('仅限双方的私聊')");
  await p.selectOption("#chWho","user");
  await p.waitForSelector("[data-dm]");
  assert(!(await p.innerText("#chRooms")).includes("仅限双方的私聊"));
  await done();
}
(async()=>{
  const browser=await chromium.launch();
  try{
    if(process.argv[3]==="history")await history(browser);
    else for(const width of [1220,390,320])await exercise(browser,width);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
