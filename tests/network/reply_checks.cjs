// Invoked by tabs_checks.py with an isolated real Web server and native CLI.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");

(async()=>{
  const browser=await chromium.launch(),ctx=await browser.newContext(),errors=[];
  ctx.setDefaultTimeout(10000);
  ctx.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
  const shot=async(p,name)=>{
    if(process.env.TAB_SHOTS)await p.screenshot({path:path.join(process.env.TAB_SHOTS,name+".png")});
  };
  const count=(p,n)=>p.waitForFunction(n=>{
    const el=document.getElementById("replyCount");
    return n?!el.hidden&&Number(el.textContent)===n:el.hidden;
  },n);
  const popup=async(p,selector)=>{
    const [q]=await Promise.all([ctx.waitForEvent("page"),p.click(selector)]);
    await q.waitForURL(/#agent=/);
    assert(!q.url().includes(process.env.TAB_KEY));
    assert(await q.evaluate(()=>window.opener===null));
    return q;
  };
  const write=async(p,text)=>{
    await p.fill("#prompt",text);
    await p.click("#send");
    await p.waitForFunction(()=>!document.getElementById("prompt").value);
  };
  try{
    const a=await ctx.newPage();
    await a.goto(process.argv[2]+"/#key="+process.env.TAB_KEY);
    await a.waitForFunction(()=>cli.ready);
    await a.click("#repliesBtn");
    await a.waitForSelector("#replyList button");
    await count(a,0);
    assert.equal(await a.innerText(".replyText"),"offline-ok");
    await a.click("#cancel");
    await a.evaluate(()=>window.original=cli.socket);
    await a.getByRole("button",{name:"会话操作 qa"}).click();
    const b=await popup(a,"text=在新标签页打开");
    await b.click("#toLog");
    await write(b,"first-qa");
    await count(a,1);
    await a.click("#terminal");
    await a.keyboard.type("dev-cli",{delay:55});
    await a.waitForTimeout(450);
    await a.keyboard.press("Enter");
    await count(b,2);
    await write(b,"second-qa");
    await count(a,3);
    await a.click("#terminal");
    await a.keyboard.type("keep-terminal",{delay:50});
    await a.click("#repliesBtn");
    await a.waitForSelector("#replyList button:nth-child(4)");
    const names=()=>a.locator(".replyHead b").allTextContents();
    assert.deepEqual(await names(),["qa","dev","qa","dev"]);
    const answer="验证完成，3 项通过。<test>";
    assert.deepEqual(await a.locator(".replyText").allTextContents(),[answer,answer,answer,"offline-ok"]);
    assert.equal(await a.locator(".replyHead em").count(),3);
    console.log("history baseline, qa / dev CLI / qa, identical finals retained, no prompt or tool text");
    await b.reload();
    await count(b,3);
    await b.getByRole("button",{name:"会话操作 qa"}).click();
    await b.getByText("重命名",{exact:true}).click();
    await b.fill('[name="new_name"]',"复核");
    await b.click("#confirm");
    await a.waitForSelector('.replyHead b:text-is("复核")');
    assert.deepEqual(await names(),["复核","dev","复核","dev"]);
    await b.fill("#prompt","keep-log");
    await shot(a,"replies");
    // Headless Chromium keeps all tabs visible. Exercise the hidden lifecycle
    // explicitly, without replacing the network, storage, or terminal.
    await ctx.addInitScript(seq=>{
      if(location.hash.endsWith("&reply="+seq))Object.defineProperty(document,"hidden",{value:true,configurable:true});
    },await a.getAttribute("#replyList button:nth-child(3)","data-reply"));
    const c=await popup(a,"#replyList button:nth-child(3)");
    await c.waitForSelector(".located");
    assert.equal(await c.innerText(".located .bubble"),"first-qa");
    assert.equal(await c.locator(".xterm").count(),0);
    await count(c,0);
    await count(a,3);
    assert.equal(await c.evaluate(()=>document.hidden),true);
    await c.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event("visibilitychange"))});
    await count(a,2);
    await count(b,2);
    assert(await c.locator(".located .response").evaluate(el=>{
      const r=el.getBoundingClientRect(),s=el.closest("#scroll").getBoundingClientRect();
      return r.top>=s.top&&r.top<s.bottom;
    }));
    assert.equal(await c.innerText(".located .response p"),answer);
    assert.equal(await b.inputValue("#prompt"),"keep-log");
    assert.equal(await c.title(),"复核 · KoKoRo");
    assert.equal(await a.locator("#replyList button:nth-child(3) em").count(),0);
    assert.equal(await a.locator("#replyList button:first-child em").count(),1);
    await shot(c,"located");
    await c.setViewportSize({width:320,height:630});
    await c.reload();
    await c.waitForSelector(".located");
    await c.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event("visibilitychange"))});
    await count(c,2);
    assert.equal(await c.innerText(".located .bubble"),"first-qa");
    await shot(c,"located-narrow");
    await c.click("#toggle.hasReplies");
    await c.click("#repliesBtn");
    await c.waitForSelector("#readAll");
    assert(await c.locator("#dialog").evaluate(el=>el.scrollWidth<=el.clientWidth));
    await shot(c,"replies-narrow");
    const d=await popup(c,"#replyList button:nth-child(2)");
    await d.waitForSelector(".located");
    assert.equal(await d.innerText(".located .bubble"),"dev-cli");
    assert.equal(await d.locator(".xterm").count(),0);
    await count(a,1);
    assert(await a.evaluate(()=>cli.ready&&cli.socket===window.original));
    await d.close();
    await c.click("#readAll");
    await count(a,0);
    await count(b,0);
    await b.click("#repliesBtn");
    assert.equal(await b.locator(".replyHead em").count(),0);
    const marks=await b.evaluate(()=>Object.entries(localStorage));
    assert(marks.length>=3&&marks.every(([k,v])=>
      /^kokoro:replies:[a-f0-9]{24}(:[a-f0-9]{32}:\d+)?$/.test(k)&&/^\d+$/.test(v)));
    await c.close();
    await a.click("#cancel");
    assert(await a.evaluate(()=>cli.ready&&cli.socket===window.original));
    await a.waitForFunction(()=>document.querySelector(".xterm-rows").innerText.includes("keep-terminal"));
    assert.deepEqual(errors,[]);
    console.log("rename, hidden target, exact earlier turn, refresh, shared reads, 320 px, both drafts and owner retained");
  }catch(e){
    for(const [i,p] of ctx.pages().entries())await shot(p,"reply-failure-"+i);
    throw e;
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
