// Local UI with a synthetic Space. No application server, terminal or model.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

async function fixture(t,width,existing=false,onCreate){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width,height:width===320?568:780}});
  page.setDefaultTimeout(4500);
  const writes=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket("**/*",()=>errors.push("unexpected native terminal"));
  t.after(()=>assert.deepEqual(errors,[]));
  const agent={sid:"a",name:"向导",state:"idle",terminal:"none"};
  const state={cwd:"/demo",timers:[],agents:existing?[agent]:[],messages:[],running_count:0,agent_limit:20};
  await page.route("**/*",async route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const body=req.postDataJSON();
    if(body.action==="state")return route.fulfill({json:state});
    writes.push(body);
    if(body.action==="create"){
      if(body.name==="user")return route.fulfill({status:400,json:{error:"名称不可用"}});
      agent.name=body.name;
      state.agents.push(agent);
      if(onCreate)await onCreate();
      return route.fulfill({json:agent});
    }
    if(body.action==="send")state.messages.push({id:"m",sender:"user",body:body.text,output:"收到",state:"completed",ts:10});
    return route.fulfill({json:{}});
  });
  await page.goto("https://guide.test/"+(existing?"#agent=a&view=log":""));
  await page.waitForSelector(existing?"#prompt":"#welcome");
  return {page,writes,agent};
}

for(const width of [1200,320])test("新手入门只创建并填草稿，用户确认后才发送 · "+width,async t=>{
  const {page,writes}=await fixture(t,width);
  assert(await page.locator("#welcome [data-new]").isVisible());
  await page.click("#guideStart");
  assert.match(await page.innerText("#guide"),/Full Access/);
  for(const item of await page.locator("#guide summary").all()){
    await item.click();
    assert(await item.locator("..").locator("p").isVisible());
    await page.waitForFunction(()=>document.querySelector("#guide details[open]").getBoundingClientRect().bottom
      <=document.querySelector("#fields").getBoundingClientRect().bottom+1);
    const button=await page.locator("#confirm").boundingBox();
    assert(button.y+button.height<=page.viewportSize().height);
    await item.click();
  }
  await page.click("#cancel");
  assert.deepEqual(writes,[]);
  await page.click("#guideStart");
  await page.fill("#guide input","user");
  await page.click("#confirm");
  await page.getByText("名称不可用").waitFor();
  await page.fill("#guide input","小助手");
  await page.getByText("熟悉项目",{exact:true}).click();
  const sample=await page.innerText("#guidePreview");
  assert.match(sample,/README/);
  assert(await page.locator("#dialog").evaluate(el=>el.scrollWidth<=el.clientWidth));
  await page.click("#confirm");
  await page.waitForSelector("#prompt");
  assert.match(await page.innerText("#current"),/小助手/);
  assert.equal(await page.inputValue("#prompt"),sample);
  assert.deepEqual(writes.map(w=>w.action),["create","create"]);
  await page.fill("#prompt","请回复收到");
  await page.click("#send");
  await page.locator(".response p").waitFor();
  assert.equal(writes.length,3);
  assert.equal(writes[2].text,"请回复收到");
  assert.equal(writes[2].sid,"a");
});

test("创建结果先被轮询读到时保持记录视图，不接入终端",{timeout:15000},async t=>{
  const started=Promise.withResolvers(),release=Promise.withResolvers();
  const {page,writes}=await fixture(t,1200,false,()=>{started.resolve();return release.promise});
  await page.click("#guideStart");
  await page.click("#confirm");
  await started.promise;
  await page.evaluate(()=>refresh());
  assert(await page.isVisible("#prompt"));
  assert.equal(await page.inputValue("#prompt"),"");
  release.resolve();
  await page.waitForSelector("#guide",{state:"hidden"});
  assert.match(await page.inputValue("#prompt"),/收到/);
  assert.deepEqual(writes.map(w=>w.action),["create"]);
});

test("已有会话不自动打开教程，重看时既有草稿和发送目标受保护",async t=>{
  const {page,writes,agent}=await fixture(t,1200,true);
  assert.equal(await page.locator("#dialog").isVisible(),false);
  await page.fill("#prompt","原有草稿");
  await page.click("#guideBtn");
  assert(await page.isHidden("#confirm"));
  await page.keyboard.press("Escape");
  assert.equal(await page.inputValue("#prompt"),"原有草稿");
  await page.fill("#prompt","");
  await page.click("#guideBtn");
  await page.locator("#prompt").evaluate(el=>{el.value="晚到的草稿";el.dispatchEvent(new Event("input"))});
  await page.click("#confirm");
  assert.match(await page.innerText("#error"),/原草稿/);
  assert.equal(await page.inputValue("#prompt"),"晚到的草稿");
  await page.click("#cancel");
  await page.fill("#prompt","");
  await page.click("#guideBtn");
  await page.click("#confirm");
  await page.waitForSelector("#guide",{state:"hidden"});
  assert.match(await page.inputValue("#prompt"),/收到/);
  await page.fill("#prompt","");
  await page.click("#guideBtn");
  agent.closed_at=1;
  await page.evaluate(()=>refresh());
  await page.click("#confirm");
  assert.match(await page.innerText("#error"),/会话已变化/);
  assert.deepEqual(writes,[]);
});
