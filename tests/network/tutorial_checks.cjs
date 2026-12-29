// First visit to a synthetic Space. No live model, server or terminal.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

async function fixture(t,width,height){
  const browser=await chromium.launch(),page=await browser.newPage({viewport:{width,height}});
  const errors=[],writes=[];
  t.after(async()=>{await browser.close();assert.deepEqual(errors,[])});
  page.setDefaultTimeout(5000);
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket("**/*",()=>errors.push("unexpected terminal"));
  const agent={sid:"t",name:"Tutorial",state:"idle",terminal:"none",profile:{name:"Tutorial",tools:"none"}};
  const state={cwd:"/demo",agents:[agent],timers:[],messages:[],alignment:true,running_count:0,agent_limit:20};
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const body=req.postDataJSON();
    if(body.action==="state")return route.fulfill({json:{...state,messages:body.sid?state.messages:null}});
    writes.push(body);
    if(body.action==="send")state.messages.push({id:"m",sender:"user",body:body.text,output:"请点新建 Agent。",state:"completed",ts:10});
    return route.fulfill({json:{}});
  });
  await page.goto("https://tutorial.test/");
  await page.waitForSelector("#tutorial");
  return {page,agent,writes};
}

for(const [width,height] of [[1060,674],[320,568]])test("Tutorial 首次进入记录，示例只填入空草稿 · "+width,async t=>{
  const {page,writes}=await fixture(t,width,height);
  assert.match(page.url(),/#agent=t&view=log/);
  assert(await page.isDisabled("#toCLI"));
  assert(await page.isVisible("#prompt"));
  assert(await page.locator("#scroll").evaluate(el=>el.scrollWidth<=el.clientWidth&&el.scrollHeight<=el.clientHeight));
  const picks=page.locator("#tutorialQuestions button");
  assert.equal(await picks.count(),3);
  const first=picks.first(),sample=await first.innerText();
  assert.match(sample,/Alice.*Worker.*摄影主页/);
  await first.focus();
  await page.evaluate(()=>refresh());
  assert(await first.evaluate(el=>document.activeElement===el));
  await first.press("Enter");
  assert.equal(await page.inputValue("#prompt"),sample);
  assert(await page.locator("#prompt").evaluate(el=>document.activeElement===el));
  assert(await picks.last().isDisabled());
  await page.fill("#prompt","我的草稿");
  await page.reload();
  await page.waitForSelector("#tutorial");
  assert(await first.isDisabled());
  await first.dispatchEvent("click");
  await page.click("#tutorial [data-new]");
  await page.waitForSelector('#dialog[open] input[name="name"]');
  assert.equal(await page.innerText("#confirm"),"创建");
  await page.click("#cancel");
  assert.equal(await page.inputValue("#prompt"),"我的草稿");
  await page.fill("#prompt","");
  await picks.last().click();
  const question=await picks.last().innerText();
  assert.equal(await page.inputValue("#prompt"),question);
  assert.deepEqual(writes,[]);
  await page.click("#send");
  await page.waitForSelector("#messages .response");
  assert.equal(await page.locator("#tutorial").count(),0);
  assert.deepEqual(writes.map(w=>[w.action,w.sid,w.text]),[["send","t",question]]);
});

test("Tutorial 横屏从顶部阅读，普通、同名、改名及关闭的会话不显示欢迎区",async t=>{
  const {page,agent,writes}=await fixture(t,1060,674);
  await page.setViewportSize({width:568,height:320});
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
  assert.equal(await page.locator("#scroll").evaluate(el=>el.scrollTop),0);
  await page.click("#tutorial [data-new]");
  await page.click("#cancel");
  const original={...agent};
  for(const patch of [{name:"Alice"},{profile:null},{profile:{name:"Clean",tools:"none"}},
                       {profile:{name:"Tutorial",tools:"native"}},{terminal:"attached"},{closed_at:1}]){
    Object.assign(agent,original,patch);
    await page.evaluate(()=>refresh());
    assert.equal(await page.locator("#tutorial").count(),0);
    assert.match(await page.innerText("#messages"),/可以直接发任务/);
  }
  assert.deepEqual(writes,[]);
});
