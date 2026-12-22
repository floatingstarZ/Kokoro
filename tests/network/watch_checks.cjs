// Driven by watch_checks.py on an isolated loopback server.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const origin = process.argv[2];
const box = sid => "#watchList input[value="+sid+"]";

async function exercise(browser, width) {
  const mobile = width === 320;
  const context = await browser.newContext({
    viewport:{width,height:mobile?568:800}, locale:"zh-CN", isMobile:mobile, hasTouch:mobile
  });
  context.setDefaultTimeout(5000);
  const errors=[], reads=[];
  let mode="";
  context.on("page", tab => {
    tab.on("pageerror", err=>errors.push(err.message));
    tab.on("websocket", ()=>errors.push("unexpected terminal connection"));
  });
  const p=await context.newPage();
  await p.addInitScript(key=>sessionStorage.setItem("space-key",key),process.env.TAB_KEY);
  await p.route(origin+"/api", async route=>{
    const q=route.request().postDataJSON();
    reads.push(q);
    if (mode==="offline") return route.abort();
    if (mode) {
      const res=await route.fetch(), json=await res.json();
      if(mode==="legacy")delete json.watch;
      if(mode==="removed")json.agents=json.agents.filter(a=>a.sid!=="b");
      if(mode==="stream"&&json.watch)json.watch.b.output="进度\n".repeat(50)+"<img src=x>";
      return route.fulfill({response:res,json});
    }
    return route.continue();
  });
  const open=async()=>{
    await p.locator('#scroll[data-current="a"]').waitFor();
    if(mobile)await p.click("#toggle");
    await p.click("#watchBtn");
  };
  await p.goto(origin+"/#agent=a&view=log");
  await p.fill("#prompt","未发送的草稿");
  await open();
  assert.ok(reads.every(q=>!("watch" in q)));
  await p.fill("#watchFilter","安装");
  assert.equal(await p.locator("#watchList label").count(),1);
  await p.check(box("b"));
  await p.fill("#watchFilter","");
  for(const sid of "cde")await p.check(box(sid));
  await p.getByText("整理本周发布说明。",{exact:true}).waitFor();
  assert.deepEqual(reads.at(-1).watch,["b","c","d","e"]);
  assert.ok(await p.isDisabled(box("a")));
  const text=await p.innerText("#watchCards");
  assert.match(text,/运行中.*1 条排队/);
  assert.match(text,/正在核对启动入口/);
  assert.doesNotMatch(text,/下一项排队任务|private/);
  for(const id of ["dialog","watchPanel","watchCards","watchList"]){
    assert.ok(await p.locator("#"+id).evaluate(el=>el.scrollWidth<=el.clientWidth+1),id);
  }
  if(process.env.WATCH_SHOTS)await p.screenshot({path:path.join(process.env.WATCH_SHOTS,"watch-"+width+".png")});
  await p.uncheck(box("e"));
  assert.ok(await p.isEnabled(box("a")));
  const [popup]=await Promise.all([context.waitForEvent("page"),p.click("[data-watch=c]")]);
  await popup.locator('#scroll[data-current="c"]').waitFor();
  assert.ok(popup.url().endsWith("#agent=c&view=log"));
  assert.equal(await popup.evaluate(()=>window.opener),null);
  await popup.close();
  await p.click("#cancel");
  await p.evaluate(()=>refresh());
  assert.ok(!("watch" in reads.at(-1)));
  assert.equal(await p.inputValue("#prompt"),"未发送的草稿");
  await p.reload();
  await open();
  await p.locator("[data-watch=d]").waitFor();
  assert.deepEqual(reads.at(-1).watch,["b","c","d"]);
  for(mode of ["legacy","offline",""]) {
    await p.evaluate(poll=>refresh(poll),mode==="");
    if(mode==="legacy")assert.match(await p.innerText("#watchCards"),/未提供摘要/);
    else if(mode==="offline")assert.match(await p.innerText("#watchStatus"),/连接中断/);
    else {
      assert.equal(reads.at(-1).state_version,null);
      assert.match(await p.innerText("#watchStatus"),/只读/);
      assert.match(await p.innerText("#watchCards"),/正在核对启动入口/);
    }
  }
  const [cached]=await Promise.all([p.waitForResponse(origin+"/api"),p.evaluate(()=>refresh(true))]);
  assert.equal((await cached.json()).unchanged,true);
  assert.match(await p.innerText("#watchStatus"),/只读/);
  mode="stream";
  await p.focus("[data-watch=c]");
  await p.evaluate(()=>refresh());
  const body=p.locator("#watchBody0");
  assert.ok(await body.evaluate(el=>el.scrollTop>0&&atBottom(el)));
  assert.equal(await body.locator("img").count(),0);
  assert.equal(await p.evaluate(()=>document.activeElement.dataset.watch),"c");
  await body.evaluate(el=>el.scrollTop=25);
  await p.evaluate(()=>refresh());
  assert.equal(await body.evaluate(el=>el.scrollTop),25);
  mode="removed";
  await p.evaluate(()=>refresh());
  assert.equal(await p.locator("[data-watch=b]").count(),0);
  assert.equal(await p.innerText("#watchCount"),"2");
  assert.ok(reads.every(q=>q.action==="state"&&q.sid==="a"));
  assert.deepEqual(errors,[]);
  await context.close();
}

(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [1280,320])await exercise(browser,width)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
