// Invoked by tabs_checks.py against an isolated Space and native Codex threads.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");

(async()=>{
  const browser=await chromium.launch(),ctx=await browser.newContext({viewport:{width:1120,height:760}});
  ctx.setDefaultTimeout(10000);
  const errors=[];
  ctx.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
  const shot=async(p,name)=>{
    if(process.env.TAB_SHOTS)await p.screenshot({path:path.join(process.env.TAB_SHOTS,name+".png")});
  };
  const position=p=>p.locator("#scroll").evaluate(s=>({
    top:s.scrollTop,gap:s.scrollHeight-s.clientHeight-s.scrollTop,
    question:s.querySelector("article:last-child .bubble").getBoundingClientRect().top-s.getBoundingClientRect().top,
    bottom:s.getBoundingClientRect().bottom,
    last:s.querySelector("article:last-child .response p").getBoundingClientRect().bottom
  }));
  const send=async(p,text)=>{
    await p.fill("#prompt",text);
    await p.click("#send");
    await p.waitForFunction(()=>!document.getElementById("prompt").value);
  };
  const complete=(p,n)=>p.waitForSelector("#messages article:nth-child("+n+") .meta:has-text('已完成')");
  const popup=async(a,which)=>{
    const [p]=await Promise.all([ctx.waitForEvent("page"),a.click("#replyList button:"+which+"-child")]);
    await p.waitForSelector(".located");
    return p;
  };
  const flags=p=>p.locator("#replyList button").evaluateAll(btns=>btns.slice(0,3).map(b=>!!b.querySelector("em")));
  try{
    const a=await ctx.newPage();
    await a.goto(process.argv[2]+"/#key="+process.env.TAB_KEY);
    await a.click("#toLog");
    await complete(a,5);
    await send(a,"read-me");
    await complete(a,6);
    await a.fill("#prompt","other draft");
    await a.click("#repliesBtn");
    const early=await popup(a,"last"),p=await popup(a,"first");
    await early.reload();
    await early.waitForSelector(".located");
    assert.equal(await early.innerText(".located .bubble"),"earlier-0");
    const anchor=await position(early);
    assert(anchor.gap>300);
    assert.equal(await p.innerText(".located .bubble"),"read-me");
    assert((await position(p)).gap<=1);
    await shot(p,"bottom");
    await send(p,"ask-next");
    await p.waitForSelector("article:last-child .response p:text-is('正在处理…')");
    const running=await position(p);
    assert.equal(await p.innerText("article:last-child .bubble"),"ask-next");
    await shot(p,"running");
    await Promise.all([a,early,p].map(q=>complete(q,7)));
    const done=await position(p);
    assert.equal(await p.innerText("article:last-child .response p"),"offline-ok");
    assert.equal(await p.innerText(".located .bubble"),"read-me");
    console.log("bottom follow", {running,done,ordinary:await position(a),early:anchor.top,after:(await position(early)).top});
    assert.equal((await position(early)).top,anchor.top);
    await shot(p,"continued");
    await shot(early,"reading");
    await a.waitForSelector("#replyList button:nth-child(7)");
    assert.deepEqual(await flags(a),[true,false,false]);
    await shot(a,"read-one");

    // A different Agent fills the entire window, then its removal reveals dev again.
    await a.evaluate(async()=>{
      for(let i=0;i<50;i++)await api({action:"send",name:"qa",text:"roll-"+i});
    });
    await a.waitForFunction(()=>{
      const names=[...document.querySelectorAll(".replyHead b")];
      return names.length===50&&names.every(n=>n.textContent==="qa");
    },null,{timeout:45000});
    await shot(a,"rolled-out");
    await a.evaluate(async()=>{
      const {sid,name}=data.agents.find(x=>x.name==="qa");
      await api({action:"close",sid});
      await api({action:"delete",sid,name});
    });
    await a.waitForSelector('.replyHead b:text-is("dev")');
    const back=await flags(a);
    await shot(a,"returned");
    // Reload a different target, so the test never re-marks read-me by opening it.
    await early.reload();
    await early.waitForSelector(".located");
    await early.click("#repliesBtn");
    const reloaded=await flags(early);
    await shot(early,"returned-reload");
    console.log("new flags [unread, read, baseline]",{back,reloaded});
    await early.click("#cancel");
    await p.locator("#scroll").evaluate(s=>s.scrollTop-=145);
    const scrolled=await position(p);
    assert(scrolled.gap>100);
    await early.setViewportSize({width:320,height:630});
    await early.locator("#scroll").evaluate(s=>s.scrollTop=s.scrollHeight);
    await send(early,"ask-long\nline two\nline three\nline four");
    await Promise.all([early,p,a].map(q=>complete(q,8)));
    const long=await position(early);
    assert((await early.innerText("#messages article:last-child .response p")).includes("long answer"));
    await shot(early,"long-narrow");
    console.log("manual end, long follow",long);
    const afterScroll=await position(p);
    console.log("user scrolled",scrolled.top,"after background answer",afterScroll.top);
    assert.equal(afterScroll.top,scrolled.top);
    assert.equal(await a.inputValue("#prompt"),"other draft");
    assert.deepEqual(errors,[]);
    assert.deepEqual({back,reloaded},{back:[true,false,false],reloaded:[true,false,false]});
    assert(running.question>=0&&done.question>=0);
    for(const m of [running,done,long])assert(m.gap<=1&&m.last<=m.bottom+1);
    assert.deepEqual(await flags(a),[true,true,false]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
