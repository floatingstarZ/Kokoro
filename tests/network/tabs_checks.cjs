// Invoked by tabs_checks.py. No mocked requests or terminal frames.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const path=require("node:path");

(async()=>{
  const browser=await chromium.launch();
  try{
    const ctx=await browser.newContext(), errors=[], url=process.argv[2]+"/";
    ctx.setDefaultTimeout(10000);
    ctx.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
    ctx.on("request",r=>{if(r.url().includes(process.env.TAB_KEY))errors.push("key in URL")});
    const shot=async(p,name)=>{
      if(process.env.TAB_SHOTS)await p.screenshot({path:path.join(process.env.TAB_SHOTS,name+".png")});
    };
    const row=(p,name)=>p.locator("button.agent").filter({hasText:name});
    const check=async(p,name)=>{
      await p.locator('#current>b:text-is("'+name+'")').waitFor();
      assert.equal(await p.title(),name+" · KoKoRo");
      assert.equal(await p.locator(".active .identity b").innerText(),name);
      const sid=await row(p,name).getAttribute("data-sid");
      assert.equal(new URLSearchParams(new URL(p.url()).hash.slice(1)).get("agent"),sid);
      assert.ok(!p.url().includes(process.env.TAB_KEY));
    };
    const screen=(p,s)=>p.waitForFunction(text=>{
      const buf=cli.term?.buffer.active;
      if(!cli.ready||!buf)return false;
      for(let i=0;i<buf.length;i++)if(buf.getLine(i).translateToString().includes(text))return true;
      return false;
    },s);
    const popup=async click=>{
      const [p]=await Promise.all([ctx.waitForEvent("page"),click()]);
      await p.waitForURL(/#agent=/);
      assert.equal(await p.evaluate(()=>window.opener===null),true);
      return p;
    };
    const log=async(p,msg)=>{
      await p.locator("#prompt").fill(msg);
      await p.click("#send");
    };
    const completed=async(p,name)=>{
      await p.locator("#messages .response p").filter({hasText:"offline-ok"}).nth(1).waitFor();
      assert.deepEqual(await p.locator("#messages .bubble").allTextContents(),[name+"-cli",name+"-log"]);
    };
    const a=await ctx.newPage();
    await a.goto(url+"#key="+process.env.TAB_KEY);
    await check(a,"dev");
    await screen(a,"OpenAI Codex");
    await a.evaluate(()=>window.firstSocket=cli.socket);
    const records=await popup(()=>a.getByRole("button",{name:"新标签页查看 qa 的记录"}).click());
    await check(records,"qa");
    await records.waitForSelector("#prompt");
    assert.equal(await records.locator(".xterm").count(),0);
    assert.ok(await a.evaluate(()=>cli.ready&&cli.socket===window.firstSocket));
    await records.close();
    await a.getByRole("button",{name:"会话操作 qa"}).click();
    const b=await popup(()=>a.getByText("在新标签页打开").click());
    await check(b,"qa");
    await screen(b,"OpenAI Codex");
    await b.reload();
    await check(b,"qa");
    await screen(b,"OpenAI Codex");
    await b.evaluate(()=>cli.socket.close());
    await b.click("#retry");
    await screen(b,"OpenAI Codex");
    await a.click("#terminal");
    await a.keyboard.type("dev-cli");
    await b.keyboard.type("qa-cli");
    await Promise.all([screen(a,"dev-cli"),screen(b,"qa-cli")]);
    const c=await popup(()=>row(b,"dev").click({modifiers:["ControlOrMeta"]}));
    await check(c,"dev");
    await c.getByText(/其他窗口正在使用/).waitFor();
    await c.click("#toCLI");
    await c.waitForSelector("#toLog.chosen");
    assert.equal(await c.locator(".xterm").count(),0);
    assert.ok(await a.evaluate(()=>cli.ready&&cli.socket===window.firstSocket));
    console.log("separate PTYs, reload, socket reconnect, same-Agent input protected");
    // As in web_checks.test_terminal, let Codex end its paste burst before Enter.
    await new Promise(resolve=>setTimeout(resolve,400));
    await Promise.all([a,b].map(p=>p.locator(".xterm-helper-textarea").press("Enter")));
    await Promise.all([screen(a,"offline-ok"),screen(b,"offline-ok")]);
    await c.locator("#messages .response p").filter({hasText:"offline-ok"}).waitFor();
    await shot(a,"dev-cli");
    await shot(b,"qa-cli");
    await shot(c,"dev-shared");
    await b.click("#toLog");
    await Promise.all([log(c,"dev-log"),log(b,"qa-log")]);
    await Promise.all([completed(c,"dev"),completed(b,"qa")]);
    await screen(a,"dev-log");
    await b.reload();
    await completed(b,"qa");
    await check(b,"qa");
    await shot(b,"qa-log");
    await shot(c,"dev-log");
    // Start two viewers together from the log, so neither can rely on an old snapshot.
    const d=await popup(()=>row(c,"qa").click({button:"middle"}));
    await completed(d,"qa");
    await check(d,"qa");
    assert.equal(await d.locator(".xterm").count(),0);
    await Promise.all([b,d].map(p=>p.click("#toCLI")));
    await Promise.all([b,d].map(p=>p.waitForFunction(()=>cli.ready||
      (!document.getElementById("bottom").hidden&&document.getElementById("notice").textContent.includes("其他窗口")))));
    const owner=await b.evaluate(()=>cli.ready)?b:d;
    const observer=owner===b?d:b;
    assert.ok(await observer.isVisible("#prompt"));
    assert.equal(await observer.locator(".xterm").count(),0);
    await observer.close();
    await screen(owner,"qa-log");
    await owner.close();
    console.log("concurrent Web attach kept one input owner and one log viewer");
    await c.fill("#prompt","dev draft");
    await row(c,"qa").click();
    await check(c,"qa");
    await screen(c,"qa-log");
    await c.click("#toLog");
    await c.waitForSelector("#prompt");
    assert.equal(await c.inputValue("#prompt"),"");
    await row(c,"dev").click();
    await c.waitForSelector("#prompt");
    assert.equal(await c.inputValue("#prompt"),"dev draft");
    await c.close();
    assert.ok(await a.evaluate(()=>cli.ready&&cli.socket===window.firstSocket));
    await a.keyboard.type("still-here");
    await screen(a,"still-here");
    console.log("CLI and log messages, per-SID drafts, switch and close preserved original socket");
    const guest=await ctx.newPage();
    await guest.goto(a.url());
    await guest.locator("#notice").filter({hasText:"完整地址"}).waitFor();
    assert.equal(await guest.locator(".agent").count(),0);
    await a.goto(url+"#agent=missing");
    await a.locator("#notice").filter({hasText:"不存在"}).waitFor();
    assert.equal(await a.locator(".active").count(),0);
    assert.deepEqual(errors,[]);
    console.log("unauthenticated tab denied, missing SID never selects another agent");
  }catch(e){
    if(process.env.TAB_SHOTS)for(const [i,page] of browser.contexts()[0].pages().entries())
      await page.screenshot({path:path.join(process.env.TAB_SHOTS,"failed-"+i+".png")});
    throw e;
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
