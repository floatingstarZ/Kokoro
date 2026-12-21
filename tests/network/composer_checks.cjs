// Isolated tab storage and record composer. No live sessions or network.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

async function fixture(t){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const context=await browser.newContext({viewport:{width:320,height:568}});
  const lab={cwd:"/demo",sent:[],errors:[],fail:false};
  context.setDefaultTimeout(5000);
  context.on("page",p=>p.on("pageerror",e=>lab.errors.push(e.message)));
  await context.routeWebSocket("**/*",()=>lab.errors.push("unexpected terminal"));
  await context.route("**/*",route=>{
    const r=route.request(),file=new URL(r.url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const body=r.postDataJSON();
    if(body.action==="state")return route.fulfill({json:{
      cwd:lab.cwd,agents:["a","b"].map(sid=>({sid,name:sid,state:"idle",thread:sid,terminal:"attached"})),
      messages:[],timers:[],alignment:true,running_count:0,agent_limit:20
    }});
    lab.sent.push(body);
    return route.fulfill({status:lab.fail?503:200,json:lab.fail?{error:"未知结果"}:{}});
  });
  t.after(()=>assert.deepEqual(lab.errors,[]));
  lab.open=async()=>{
    const p=await context.newPage();
    await p.goto("https://composer.test/#agent=a&view=log");
    await p.waitForSelector("#prompt");
    return p;
  };
  return lab;
}
async function reload(p){
  await p.reload();
  await p.waitForSelector("#prompt");
}

test("不同会话草稿刷新恢复，新标签不继承，成功后清空",async t=>{
  const lab=await fixture(t),p=await lab.open();
  await p.fill("#prompt","A 的草稿");
  await p.evaluate(()=>choose("b"));
  await p.fill("#prompt","B\n第二行");
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),"B\n第二行");
  assert.equal(await p.locator('[data-sid="a"] .hasDraft').count(),1);
  const popup=p.context().waitForEvent("page");
  await p.evaluate(()=>openTab("a",0,false));
  const q=await popup;
  await q.waitForSelector("#prompt");
  assert.equal(await q.inputValue("#prompt"),"");
  await p.evaluate(()=>choose("a"));
  assert.equal(await p.inputValue("#prompt"),"A 的草稿");
  await p.click("#send");
  await p.waitForFunction(()=>!$("prompt").value);
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),"");
  assert.deepEqual(lab.sent.map(m=>m.text),["A 的草稿"]);
  lab.cwd="/different";
  await reload(p);
  assert.equal(await p.locator(".hasDraft").count(),0);
});

test("结果未确认时刷新不会把已尝试投递的内容当新草稿",async t=>{
  const lab=await fixture(t),p=await lab.open();
  lab.fail=true;
  await p.fill("#prompt","请勿重复派工");
  await p.click("#send");
  await p.getByText("未知结果",{exact:true}).waitFor();
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),"");
  assert.equal(lab.sent.length,1);
});

test("模板只追加，跨标签复用、按项目隔离，窄屏可操作",async t=>{
  const lab=await fixture(t),p=await lab.open();
  const message="<img src=x>\n验证这次发布";
  await p.fill("#prompt",message);
  await p.press("#prompt","Control+/");
  assert.ok(await p.evaluate(()=>$("dialog").scrollWidth<=$("dialog").clientWidth));
  await p.fill("#templateSave input",'"<svg>');
  await p.click("#templateSave button");
  await p.getByText("已保存模板").waitFor();
  assert.equal(await p.locator("#templateList img,#templateList svg").count(),0);
  await p.click("#templateSave button");
  await p.getByText(/检查名称是否重复/).waitFor();
  await p.getByText("独立验收",{exact:true}).click();
  assert.ok((await p.inputValue("#prompt")).startsWith(message+"\n请独立"));
  assert.ok(await p.evaluate(()=>$("send").getBoundingClientRect().right<=innerWidth));
  const q=await lab.open();
  await q.click("#templatesBtn");
  await q.click("[data-use='4']");
  assert.equal(await q.inputValue("#prompt"),message);
  lab.cwd="/other";
  const other=await lab.open();
  await other.click("#templatesBtn");
  assert.equal(await other.locator("[data-remove]").count(),0);
  lab.cwd="/demo";
  await q.click("#templatesBtn");
  q.once("dialog",d=>d.accept());
  await q.click("[data-remove]");
  assert.equal(await q.locator("[data-remove]").count(),0);
  assert.deepEqual(lab.sent,[]);
});
