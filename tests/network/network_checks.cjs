// node --test network_checks.cjs. Isolated browser, no runner or model.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const serveStatic=require("./static.cjs");
const {chromium}=require("playwright");

async function fixture(t,prepare){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage();
  page.setDefaultTimeout(4500);
  const errors=[],requests=[];
  const task={id:"a",sender:"开发",name:"复核",sender_sid:"1",target_sid:"2",preview:"<b>核对</b>",state:"running",return_result:1,ts:1};
  const data={cwd:"/test",agents:[
    {sid:"1",name:"开发",state:"idle"},
    {sid:"2",name:"复核",state:"running",owner_sid:"1",owner_name:"开发"},
    {sid:"3",name:"分支",state:"idle",parent_sid:"1",parent_name:"开发"},
    {sid:"4",name:"归档",state:"closed",closed_at:1}
  ],timers:[],network:true,flow:[task,{...task,id:"direct",sender:"user",sender_sid:null},{...task,id:"t",timer_id:"daily",sender_sid:null}]};
  prepare?.(data,task);
  page.on("pageerror",err=>errors.push(err.message));
  await page.routeWebSocket(/.*/,()=>errors.push("unexpected terminal"));
  await page.route("**/*",route=>{
    const file=new URL(route.request().url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const body=route.request().postDataJSON();
    requests.push(body);
    if(data.offline)return route.abort();
    return route.fulfill({json:data});
  });
  await page.goto("http://map.test/#network");
  await page.locator(".star").first().waitFor();
  return {page,data,task,requests,errors};
}

test("继承上下文的独立本体与来源平级，保留分叉记录和各自的子会话",async t=>{
  const {page,errors}=await fixture(t,data=>{
    data.agents.push(
      {sid:"5",name:"新本体",state:"idle",parent_sid:"1",parent_name:"开发",memory:{source:"1"},pinned:1},
      {sid:"6",name:"执行",state:"idle",owner_sid:"5",parent_sid:"1"}
    );
  });
  assert.equal(await page.locator('#orbits .fork[data-from="1"][data-to="5"]').count(),1);
  assert.equal(await page.locator('.star.hub[data-star="5"]').count(),1);
  await page.goto("http://map.test/#agent=5&view=log");
  const roots=page.locator("#agents > .node > .agent-row > .agent[data-sid]");
  await roots.first().waitFor();
  const ids=()=>roots.evaluateAll(rows=>rows.map(row=>row.dataset.sid));
  assert.deepEqual(await ids(),["5","1"]);
  assert.equal(await page.locator('#agents [data-sid="5"] .origin').textContent(),"分叉自 开发");
  await page.locator('#agents [data-fold="1"]').click();
  assert.deepEqual(await ids(),["5","1"]);
  assert.equal(await page.locator('#agents [data-sid="3"]').count(),0);
  assert.equal(await page.locator('#agents [data-sid="6"]').count(),1);
  assert.equal(await page.locator('#agents [data-memory="5"]').count(),1);
  assert.deepEqual(errors,[]);
});

test("星图只读，区分归属、分叉、待回信和提前回信",async t=>{
  const {page,data,task,requests,errors}=await fixture(t);
  const count=selector=>page.locator(selector).count();
  assert.equal(await count(".star"),3);
  assert.equal(await count(".ownership"),1);
  assert.equal(await count("#orbits .fork"),1);
  assert.equal(await count(".letterRow"),1);
  assert.equal(await count(".excerpt b"),0);
  assert.equal(await count(".packet"),1);
  await page.locator("#dueMail").click();
  await page.getByText("开发 等待 复核 回信 · 运行中").waitFor();
  data.flow.unshift({id:"b",sender:"复核",name:"开发",sender_sid:"2",target_sid:"1",preview:"已核对",state:"queued",reply_to:"a",ts:2});
  await page.getByText("回信排队中").waitFor();
  assert.equal(await count(".letterRow"),1);
  data.flow[0].state="cancelled";
  await page.locator(".netEmpty").waitFor();
  assert.equal(await page.locator("#dueCount").innerText(),"0");
  data.flow.shift();
  task.answered=true;
  task.state="running";
  await page.locator("#allMail").click();
  await page.getByText("运行中",{exact:true}).first().waitFor();
  assert.equal(await page.locator("#dueCount").innerText(),"0");
  data.offline=true;
  await page.locator("#netLive.lost").waitFor();
  data.offline=false;
  await page.locator("#netLive:not(.lost)").waitFor();
  assert.equal(await page.locator("#dueCount").innerText(),"0");
  assert(requests.every(q=>q.action==="state"&&q.panel==="network"&&!q.sid));
  assert.deepEqual(errors,[]);
});

test("星图在手机上筛选、缩放、返回主页和从侧栏进入",async t=>{
  const {page,data,errors}=await fixture(t);
  await page.setViewportSize({width:360,height:720});
  await page.locator('[data-star="3"] .core').click();
  await page.getByText("未启动 · 分叉自 开发").waitFor();
  assert.equal(await page.locator(".letterRow").count(),0);
  await page.locator("#unfocus").click();
  await page.locator("#zoomIn").click();
  assert.equal(await page.locator("#fit").innerText(),"125%");
  await page.locator("#fit").click();
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  data.agents=[];
  data.flow=[];
  await page.locator(".netHome").click();
  await page.locator("#toggle").click();
  await page.locator("#networkLink").click();
  await page.locator("#emptyMap").waitFor();
  assert.equal(await page.locator("aside").isVisible(),false);
  assert.deepEqual(errors,[]);
});

const stars=page=>page.locator(".star").evaluateAll(nodes=>nodes.map(n=>n.dataset.star).sort());
const letters=page=>page.locator(".letterRow").evaluateAll(rows=>rows.map(r=>r.dataset.result).sort());

test("聚焦团队只沿归属向下，消息两端均在组内，查看成员不切换团队",async t=>{
  const {page,requests,errors}=await fixture(t,(data,task)=>{
    Object.assign(data.agents[0],{owner_sid:"6",owner_name:"上级"});
    // A grandchild may appear before its owner in the snapshot.
    data.agents.unshift(
      {sid:"5",name:"校验",state:"idle",owner_sid:"2",owner_name:"复核"},
      {sid:"6",name:"上级",state:"idle"}
    );
    data.flow.push(
      {...task,id:"internal",sender:"复核",name:"校验",sender_sid:"2",target_sid:"5",state:"completed"},
      {...task,id:"out",name:"分支",target_sid:"3"},
      {...task,id:"in",sender:"上级",name:"开发",sender_sid:"6",target_sid:"1"}
    );
  });
  await page.locator('[data-star="1"] .core').click();
  assert.deepEqual(await stars(page),["1","2","3","5","6"]);
  assert.deepEqual(await letters(page),["a","in","out"]);
  const fullBox=await page.locator("#atlas").getAttribute("viewBox");
  await page.locator("#zoomIn").click({clickCount:4});
  assert.equal(await page.locator("#fit").innerText(),"200%");
  await page.getByRole("button",{name:"聚焦团队"}).click();
  assert.deepEqual(await stars(page),["1","2","5"]);
  assert.equal(await page.locator("#fit").innerText(),"100%");
  assert.notEqual(await page.locator("#atlas").getAttribute("viewBox"),fullBox);
  assert(await page.locator("#atlas").evaluate(svg=>{
    const box=svg.getBoundingClientRect(),team=svg.querySelector("#orbits").getBoundingClientRect();
    return team.left>=box.left&&team.right<=box.right&&team.top>=box.top&&team.bottom<=box.bottom;
  }));
  assert.equal(await page.locator(".ownership").count(),2);
  assert.equal(await page.locator("#orbits .fork").count(),0);
  assert.equal(await page.locator(".signal").count(),2);
  assert.deepEqual(await page.locator("#netCounts b").allTextContents(),["3","1","1"]);
  assert.deepEqual(await letters(page),["a","internal"]);
  assert.equal(await page.locator("#dueCount").innerText(),"1");
  await page.locator("#dueMail").click();
  assert.deepEqual(await letters(page),["a"]);
  await page.locator("#allMail").click();
  await page.locator('[data-star="5"] .core').click();
  await page.locator("#inspector").getByText("校验",{exact:true}).waitFor();
  assert.equal(await page.locator("#mapTitle").innerText(),"团队 · 开发");
  assert.deepEqual(await stars(page),["1","2","5"]);
  assert.deepEqual(await letters(page),["internal"]);
  await page.locator("#unfocus").click();
  assert.deepEqual(await letters(page),["a","internal"]);
  await page.getByRole("button",{name:"返回全图"}).click();
  assert.equal(await page.locator("#atlas").getAttribute("viewBox"),fullBox);
  assert.deepEqual(await stars(page),["1","2","3","5","6"]);
  assert.deepEqual(await letters(page),["a","in","internal","out"]);
  assert(requests.every(q=>q.action==="state"&&q.panel==="network"&&q.flow&&!q.sid));
  assert.deepEqual(errors,[]);
});

test("聚焦团队实时纳入新 Worker，解除归属移出整支，根关闭后返回全图",async t=>{
  const {page,data,task,errors}=await fixture(t);
  await page.locator('[data-star="1"] .core').click();
  await page.getByRole("button",{name:"聚焦团队"}).click();
  assert.deepEqual(await stars(page),["1","2"]);
  data.agents.push({sid:"5",name:"校验",state:"idle",owner_sid:"2",owner_name:"复核"});
  data.flow.unshift({...task,id:"new",sender:"复核",name:"校验",sender_sid:"2",target_sid:"5"});
  await page.locator('.letterRow[data-result="new"]').waitFor();
  assert.deepEqual(await letters(page),["a","new"]);
  await page.locator('[data-star="5"] .core').click();
  assert.deepEqual(await letters(page),["new"]);
  Object.assign(data.agents[1],{owner_sid:null,owner_name:null});
  await page.locator('[data-star="2"]').waitFor({state:"detached"});
  assert.deepEqual(await stars(page),["1"]);
  assert.deepEqual(await letters(page),[]);
  assert.equal(await page.locator("#dueCount").innerText(),"0");
  await page.getByRole("button",{name:"返回全图"}).waitFor();
  data.agents[0].closed_at=1;
  await page.locator('[data-star="3"]').waitFor();
  assert.deepEqual(await stars(page),["2","3","5"]);
  assert.equal(await page.locator("#mapTitle").innerText(),"协作星图");
  assert.equal(await page.getByRole("button",{name:"返回全图"}).count(),0);
  assert.deepEqual(errors,[]);
});

test("窄屏旧后台也能聚焦仅有分叉的 Agent 并退出",async t=>{
  const {page,errors}=await fixture(t,data=>{
    delete data.network;
    Object.assign(data.agents[1],{owner_sid:null,owner_name:null});
  });
  await page.setViewportSize({width:360,height:720});
  await page.locator('[data-star="1"] .core').click();
  await page.getByRole("button",{name:"聚焦团队"}).click();
  assert.deepEqual(await stars(page),["1"]);
  assert.match(await page.locator(".netEmpty").innerText(),/暂无可见 Worker/);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.getByRole("button",{name:"返回全图"}).click();
  assert.deepEqual(await stars(page),["1","2","3"]);
  assert.deepEqual(errors,[]);
});

test("旧后台无原生数据时可以展开并收起，原有关系保留",async t=>{
  const {page,errors}=await fixture(t,data=>{delete data.network});
  await page.locator('[data-star="1"] .core').click();
  await page.locator("#toggleNative").click();
  await page.getByText(/暂无可核实的子代理事件/).waitFor();
  assert.equal(await page.locator(".nativeEdge").count(),0);
  await page.locator("#toggleNative").click();
  assert.deepEqual(await stars(page),["1","2","3"]);
  assert.deepEqual(errors,[]);
});

test("终端状态短暂断线后，即使数据未变也恢复表格",async t=>{
  const {page,data,errors}=await fixture(t);
  await page.goto("http://map.test/#agent=1&view=log");
  await page.click("#terminalsBtn");
  const table=page.locator("#terminalPanel table");
  await table.waitFor();
  data.offline=true;
  await page.locator("#connection.offline").waitFor({state:"attached"});
  assert.equal(await table.count(),0);
  data.offline=false;
  await page.locator("#connection.online").waitFor({state:"attached"});
  assert.equal(await table.count(),1);
  assert.deepEqual(errors,[]);
});

test("星图连续断线六次后，仍会自己恢复实时状态",async t=>{
  const {page,requests,errors}=await fixture(t,data=>{data.agents[1].active_id="turn"});
  let failures=0;
  await page.route("**/api",route=>{
    assert.equal(route.request().postDataJSON().action,"state");
    return ++failures===6 ? route.fulfill({status:503,body:"Service unavailable"}) : route.abort();
  },{times:6});
  await page.locator("#netLive.lost").waitFor();
  await page.locator("#netLive:not(.lost)").waitFor({timeout:10000});
  assert.equal(failures,6);
  assert.equal(await page.locator("#netLive").innerText(),"实时连接");
  assert(requests.every(r=>r.action==="state"));
  assert.deepEqual(errors,[]);
});
