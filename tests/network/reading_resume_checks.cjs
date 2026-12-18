// Run via reading_resume_checks.py. Drive the unmodified Web, mock only the native PTY.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");
const [, ,url,size]=process.argv, small=size==="narrow", shots=process.env.READING_SHOTS;
const viewport=small?{width:360,height:740}:{width:1366,height:850};
const a="结算-对账",b="结算-退款",c="结算-导出",draft="核对蓝桥差额后再导出";

(async()=>{
  const browser=await chromium.launch({args:["--disable-background-networking","--no-proxy-server"]});
  try{
    const ctx=await browser.newContext({viewport,locale:"zh-CN",serviceWorkers:"block"});
    ctx.setDefaultTimeout(5000);
    const errors=[],sockets=[];
    ctx.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
    await ctx.route("**/*",r=>new URL(r.request().url()).origin===url?r.continue():r.abort());
    await ctx.routeWebSocket("**/*",ws=>ws.onMessage(msg=>{
      if(typeof msg!=="string")return;
      const {cols,rows,sid}=JSON.parse(msg);
      if(!sid)return;
      sockets.push(sid);
      ws.send(JSON.stringify({cols,rows,ready:true}));
      ws.send(Buffer.from("  模拟终端 · 已隔离\r\n\r\n  › "));
    }));
    const p=await ctx.newPage();
    const painted=()=>p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    const shot=async name=>{
      if(shots)await p.screenshot({path:path.join(shots,size+"-after-"+name+".png")});
    };
    const row=name=>p.locator("button.agent").filter({hasText:name});
    const nav=async()=>{if(!await p.isVisible("aside"))await p.click("#toggle")};
    const pick=async name=>{await nav();await row(name).click()};
    const ready=async(name,terminal=false)=>{
      await p.locator("#current>b").filter({hasText:name}).waitFor();
      await p.waitForSelector(terminal?"#terminal .xterm":"#messages article");
      if(terminal)await p.waitForSelector("#termStatus",{state:"hidden"});
      else assert.equal(await p.innerText("#messages article:last-child .response b"),name);
    };
    const write=async text=>{await p.click("#prompt");await p.keyboard.type(text,{delay:12})};
    const wheel=async dy=>{
      await p.locator("#scroll").hover();
      await p.mouse.wheel(0,dy);
      await p.waitForTimeout(100);
    };
    const position=(page,n)=>page.locator("#scroll").evaluate((el,n)=>{
      const row=[...el.querySelectorAll("article")].find(r=>r.querySelector(".bubble").textContent.startsWith("第 "+n+" 组"));
      const rect=row.getBoundingClientRect(),y=rect.top-el.getBoundingClientRect().top;
      return {y,visible:y<el.clientHeight&&y+rect.height>0};
    },n);
    const bottom=async page=>assert(await page.locator("#scroll").evaluate(el=>
      el.scrollHeight-el.clientHeight-el.scrollTop<=1));
    await p.goto(url+"/#key="+process.env.TAB_KEY);
    await ready("总览",true);
    await nav();
    await p.locator("nav").hover();
    await p.mouse.wheel(0,790);
    await p.click("#searchBtn");
    await p.keyboard.type("结算");
    await pick(a);
    await ready(a,true);
    const sid=await row(a).getAttribute("data-sid"),other=await row(b).getAttribute("data-sid");
    const api=async data=>{
      const res=await ctx.request.post(url+"/api",{headers:{"X-KoKoRo":"1","X-Space-Key":process.env.TAB_KEY},data});
      assert.equal(res.status(),200);
      return res.json();
    };
    const incoming=text=>api({action:"send",name:a,sid,text});
    await p.click("#toLog");
    await ready(a);
    await bottom(p);
    await wheel(small?-6255:-4942);
    const target=small?27:48;
    const delta=(await position(p,76)).y-target;
    if(Math.abs(delta)>2)await wheel(Math.round(delta));
    await write(draft);
    const before=await position(p,76);
    assert(before.visible);
    const check=async label=>{
      await ready(a);
      const now=await position(p,76);
      assert(now.visible&&Math.abs(now.y-before.y)<=2,JSON.stringify({label,before,now}));
      assert.equal(await p.inputValue("#prompt"),draft);
      console.log(size,label,before.y,"->",now.y);
    };
    await shot("reading");
    await pick(b);
    await ready(b,true);
    await p.click("#toLog");
    await ready(b);
    assert.equal(await p.inputValue("#prompt"),"");
    await write("退款先保留");
    await shot("other");
    await pick(a);
    await check("resume");
    assert.equal(sockets.filter(id=>id===sid).length,1);
    await shot("back");

    await pick(b);
    await ready(b);
    assert.equal(await p.inputValue("#prompt"),"退款先保留");
    await incoming("新增 101");
    await pick(a);
    await check("truncated while away");
    await incoming("新增 102");
    await p.getByText("新增 102",{exact:true}).waitFor();
    assert.equal(await p.locator("#messages article").count(),100);
    await check("truncated while reading");
    await shot("incoming");

    // Hold a B response across the next A selection, then deliver it late.
    let unblock,started;
    const gate=new Promise(r=>unblock=r),waiting=new Promise(r=>started=r);
    await p.route("**/api",async route=>{
      if(route.request().postDataJSON().sid===other){started();await gate}
      await route.continue();
    });
    await pick(b);
    await waiting;
    await pick(a);
    await check("rapid");
    const late=p.waitForResponse(r=>r.url()===url+"/api"&&r.request().postDataJSON().sid===other);
    unblock();
    await (await late).finished();
    await p.unrouteAll({behavior:"wait"});
    await check("late response");
    await pick(b);
    await ready(b);
    assert.equal(await p.inputValue("#prompt"),"退款先保留");
    // A transient state failure must leave the bookmark available for retry.
    let fail=true;
    await p.route("**/api",r=>{
      if(fail&&r.request().postDataJSON().sid===sid){
        fail=false;
        return r.fulfill({status:503,json:{error:"模拟离线",code:"internal_error"}});
      }
      return r.continue();
    });
    await pick(a);
    await p.locator("#notice").filter({hasText:"正在重试"}).waitFor();
    await check("retry");
    await p.unrouteAll({behavior:"wait"});
    await pick(c);
    await ready(c,true);
    const resized=small?{width:920,height:700}:{width:390,height:720};
    await p.setViewportSize(resized);
    await pick(a);
    await ready(a);
    const wrapped=await position(p,76);
    assert(wrapped.visible);
    await shot("reflow");
    const client=await ctx.newCDPSession(p);
    await client.send("Emulation.setPageScaleFactor",{pageScaleFactor:1.25});
    const zoom=await p.evaluate(()=>visualViewport.scale);
    assert.equal(zoom,1.25);
    assert(await p.locator(".response p").filter({hasText:"蓝桥批次"}).evaluate(el=>{
      const r=el.getBoundingClientRect();
      return r.top>=visualViewport.offsetTop&&r.bottom<=visualViewport.offsetTop+visualViewport.height;
    }));
    await shot("zoom");
    await client.send("Emulation.setPageScaleFactor",{pageScaleFactor:1});
    console.log(size,"reflow",wrapped,"zoom",zoom);
    await pick(b);
    await ready(b);
    await p.setViewportSize(viewport);
    await pick(a);
    await check("return after reflow");
    await p.setViewportSize(resized);
    await painted();
    await shot("active-resize");
    const active=await position(p,76);
    console.log(size,"active resize",active);
    assert(active.visible);
    await p.setViewportSize(viewport);
    await painted();
    await check("active resize back");
    // A jump after the viewport change takes priority over the old anchor.
    if(!small){
      await p.setViewportSize(resized);
      await p.locator("#scroll").evaluate(el=>el.scrollTop=el.scrollHeight);
      await painted();
      await bottom(p);
      await p.setViewportSize(viewport);
      await painted();
      await bottom(p);
      await wheel(Math.round((await position(p,76)).y-before.y));
      await check("return from end");
    }
    await p.click("#toCLI");
    await ready(a,true);
    await pick(b);
    await ready(b);
    await pick(a);
    await ready(a,true);
    await p.click("#toLog");
    await check("explicit terminal then log");

    // A second tab starts at the end, with neither the draft nor the bookmark.
    await nav();
    const [tab]=await Promise.all([ctx.waitForEvent("page"),row(a).click({modifiers:["ControlOrMeta"]})]);
    await tab.waitForSelector("#messages article");
    await bottom(tab);
    assert.equal(await tab.inputValue("#prompt"),"");
    await tab.click("#prompt");
    await tab.keyboard.type("另一页草稿");
    await tab.close();
    await p.bringToFront();
    await pick(b);
    await ready(b);
    await pick(a);
    await check("tab independent");

    // Jump via an explicit URL to another reply in this same tab.
    await pick(b);
    await ready(b);
    const state=await api({action:"state",reply_version:null});
    const item=state.replies.items.find(r=>r.sid===sid&&r.preview.includes("第 91 组"));
    await p.goto(url+"/#agent="+sid+"&view=log&reply="+item.seq);
    await p.locator(".located .response").waitFor();
    assert((await position(p,91)).visible);
    await shot("explicit");
    await pick(b);
    await ready(b);
    await pick(a);
    await ready(a);
    assert((await position(p,91)).visible);
    await p.click("#toLog");
    await p.locator(".located").waitFor({state:"detached"});
    await wheel(-100000);
    const head=await position(p,"03");
    assert(head.visible);
    await pick(b);
    await ready(b);
    for(let i=103;i<=107;i++)await incoming("新增 "+i);
    await pick(a);
    await ready(a);
    assert.match(await p.innerText("#messages article:first-child .bubble"),/第 03 组/);
    const resumed=await position(p,"03");
    assert(resumed.visible&&Math.abs(resumed.y-head.y)<=1,JSON.stringify({head,resumed}));
    assert.equal(await p.locator("#scroll").evaluate(s=>s.scrollTop),0);
    await shot("retained");
    await wheel(100000);
    await bottom(p);
    await pick(b);
    await ready(b);
    await incoming("新增 108");
    await pick(a);
    await ready(a);
    await bottom(p);
    await incoming("新增 109");
    await p.getByText("新增 109",{exact:true}).waitFor();
    await bottom(p);
    assert.equal(await p.inputValue("#prompt"),draft);
    await p.click("#send");
    await p.locator(".bubble").filter({hasText:draft}).waitFor();
    assert.equal(await p.inputValue("#prompt"),"");
    await bottom(p);
    await shot("sent");
    await pick("结算-旧版");
    await ready("结算-旧版");
    assert(!await p.isVisible("#prompt"));
    assert.deepEqual(errors,[]);
    console.log(size,"explicit reply, retention, follow, send, archive OK");
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
