// The shared Android UI with an in-memory bridge. No external page, service or account.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");

test("Android handshake, permissions, pause and resume",async t=>{
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:360,height:720}});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on("pageerror",err=>errors.push(err.message));
  const root=path.join(__dirname,"../../src/kokoro/web/mobile");
  const native=path.join(__dirname,"../../android/app/src/main/assets/native.js");
  await page.route("**/*",route=>{
    const name=new URL(route.request().url()).pathname.slice(1);
    if(name==="index.html"){
      const body=fs.readFileSync(path.join(root,name),"utf8")
        .replace('<script defer src="/mqtt.min.js"></script>',"").replace("/wire.js","/native.js");
      return route.fulfill({contentType:"text/html",body});
    }
    if(name==="native.js")return route.fulfill({path:native});
    if(!/^(app|panels|style)\.(css|js)$/.test(name))return route.abort();
    return route.fulfill({path:path.join(root,name)});
  });
  await page.addInitScript(()=>{
    window.actions=[];
    window.access="read";
    window.KoKoRo={request(id,json){
      const {action}=JSON.parse(json);
      actions.push(action);
      const view={
        agents:[{name:"测试安卓",sid:"a",state:"idle"}],initial_sid:"a",writable:access==="write",
        messages:[{id:"m",ts:1,body:"test",sender:"user",state:"completed",output:"模拟回信"}]
      };
      queueMicrotask(()=>mobileResult(id,access==="paused"?{error:"已暂停"}:view));
    }};
  });
  await page.goto("https://mobile.invalid/index.html");
  const refresh=mode=>page.evaluate(m=>{
    window.access=m;
    window.dispatchEvent(new Event("online"));
  },mode);
  const message=page.getByText("模拟回信",{exact:true});
  await message.waitFor();
  assert.deepEqual(await page.evaluate(()=>actions),["list"]);
  assert.equal(await page.locator("#compose").isVisible(),false);
  await refresh("write");
  await page.locator("#compose").waitFor();
  assert((await page.locator("#msg").boundingBox()).height>=34);
  await page.locator("#msg").fill("草稿");
  await page.locator("#who").click();
  await page.locator("#sheet").waitFor();
  await refresh("paused");
  await page.getByText(/已暂停/).waitFor();
  assert.equal(await page.locator("#sheet").isVisible(),false);
  assert.equal(await page.locator("#compose").isVisible(),false);
  assert.equal(await message.count(),0);
  await refresh("read");
  await message.waitFor();
  assert.equal(await page.locator("#compose").isVisible(),false);
  assert.equal(await page.evaluate(()=>actions.includes("send")),false);
  for(const tab of [1,2,3,0]){
    await page.locator('#tabs [data-tab="'+tab+'"]').click();
    if(tab){
      const panel=page.locator("#mp"+tab);
      await panel.waitFor();
      await refresh("paused");
      await page.getByText(/已暂停/).waitFor();
      assert.equal(await panel.count(),0);
      await refresh("read");
      await page.locator("#tabs").waitFor();
      assert.equal(await page.locator("#tabs [aria-current]").getAttribute("data-tab"),String(tab));
      await panel.waitFor();
    }else await message.waitFor();
    assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
  }
  await refresh("write");
  await page.locator("#compose").waitFor();
  assert.equal(await page.locator("#msg").inputValue(),"草稿");
  assert.equal(await page.evaluate(()=>actions.includes("send")),false);
  assert.deepEqual(errors,[]);
});
