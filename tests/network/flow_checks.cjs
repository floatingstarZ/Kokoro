// Run with node --test flow_checks.cjs (Playwright + Chromium). All requests stay in memory.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require("playwright");

async function openFlow(t) {
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:375,height:720}});
  page.setDefaultTimeout(3000);
  const task = {name:"核算",sender:"调度",body:"核对金额",output:"79.55",state:"completed",return_result:1};
  const reply = {name:"调度",sender:"核算",body:"79.55"};
  const records = [
    {...task,id:"a"}, {...task,id:"b",state:"cancelled"},
    {...reply,id:"x",state:"completed",reply_to:"a"},
    {...reply,id:"y",state:"cancelled",reply_to:"b"}
  ];
  const requests = [];
  await page.route("**/*", route => {
    const request = route.request();
    const file = new URL(request.url()).pathname.slice(1) || "index.html";
    if (["index.html","app.js","style.css","terminal.js","api.js","sessions.js","collaboration.js","network.js"].includes(file))
      return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
    if (file !== "api") return route.fulfill({status:204});
    const {action,id,flow} = request.postDataJSON();
    requests.push({action,id,flow});
    if (action === "state") {
      // Keep the replies outside the recent flow window.
      const rows = flow ? records.slice(0,2).map(m => ({...m,ts:1,preview:m.body})) : [];
      return route.fulfill({json:{cwd:"/test",shared:"/test/shared",agents:[],timers:[],rule_editor:true,flow:rows}});
    }
    const m = records.find(r => r.id === id);
    if (action !== "status" || !m) return route.fulfill({status:400,json:{error:"消息不存在"}});
    const replies = records.filter(r => r.reply_to === id).map(r => r.id);
    return route.fulfill({json:{...m,replies}});
  });
  await page.goto("http://flow.test/#flow");
  const links = page.locator(".ruleDetail button");
  return {page,links,records,requests};
}

test("协作详情按消息 ID 双向追溯回信", async t => {
  const {page,links,records:[,,x,y]} = await openFlow(t);
  async function check(taskId,replyId,state) {
    await page.locator(`.flowRow[data-result="${taskId}"]`).click();
    await links.filter({hasText:"回信 · "+state}).waitFor();
    assert.equal(await links.count(),1);
    assert.equal(await links.getAttribute("data-result"),replyId);
    await links.click();
    const parentState = taskId === "a" ? "已完成" : "已取消";
    await links.filter({hasText:"原委托 · "+parentState}).waitFor();
    assert.equal(await page.locator("#title").innerText(),"调度 · "+state);
    assert.equal(await links.getAttribute("data-result"),taskId);
    await links.click();
    await links.filter({hasText:"回信 · "+state}).waitFor();
    assert.equal(await page.locator("#title").innerText(),"核算 · "+parentState);
    assert.equal(await page.locator(".ruleDetail > small:first-child").innerText(),"委托 · "+taskId);
    await page.locator("#backRules").click();
  }
  await check("a","x","已完成");
  await check("b","y","已取消");
  [x.reply_to,y.reply_to] = [y.reply_to,x.reply_to];
  await check("a","y","已取消");
  await check("b","x","已完成");

  // Both matching messages now belong to b. The identical output on a proves nothing.
  y.reply_to = "b";
  await page.locator('.flowRow[data-result="a"]').click();
  await page.getByText("暂无回信",{exact:true}).waitFor();
  assert.equal(await links.count(),0);
  await page.locator("#backRules").click();
  await page.locator('.flowRow[data-result="b"]').click();
  await links.filter({hasText:"已完成"}).waitFor();
  await links.filter({hasText:"已取消"}).waitFor();
  assert.deepEqual(await links.locator("small").allTextContents(),["x","y"]);
});

test("打开的委托随页面刷新同步回信，关闭后停止查询", async t => {
  const {page,links,records:[,,x,y],requests} = await openFlow(t);
  x.reply_to = null;
  await page.locator('.flowRow[data-result="a"]').click();
  await page.getByText("暂无回信",{exact:true}).waitFor();
  const detail = await page.locator(".ruleDetail").elementHandle();
  requests.length = 0;
  x.reply_to = "a";
  for (const [state,label] of [["queued","排队中"],["running","运行中"],["completed","已完成"]]) {
    x.state = state;
    await links.filter({hasText:"回信 · "+label}).waitFor();
    assert.equal(await links.getAttribute("data-result"),"x");
  }
  assert.ok(requests.every(r => r.action === "state" ? !r.flow : r.action === "status" && ["a","x"].includes(r.id)));
  [x.reply_to,y.reply_to] = [y.reply_to,x.reply_to];
  await links.filter({hasText:"回信 · 已取消"}).waitFor();
  assert.equal(await links.getAttribute("data-result"),"y");
  assert.ok(await detail.evaluate(el => el.isConnected));
  await page.locator("#cancel").click();
  requests.length = 0;
  const nextRefresh = () => page.waitForResponse(r => r.url().endsWith("/api") && r.request().postDataJSON().action === "state");
  await nextRefresh();
  await nextRefresh();
  assert.deepEqual(requests.map(r => r.action),["state","state"]);
});

test("切换详情后忽略旧委托迟到的关联信息", async t => {
  const {page,links,requests} = await openFlow(t);
  await page.locator('.flowRow[data-result="a"]').click();
  await links.filter({hasText:"回信 · 已完成"}).waitFor();
  let delayed;
  await page.route("**/api", route => {
    if (!delayed && route.request().postDataJSON().id === "a") delayed = route;
    else return route.fallback();
  });
  await page.waitForRequest(r => r.url().endsWith("/api") && r.postDataJSON().id === "a");
  await links.click();
  await links.filter({hasText:"原委托 · 已完成"}).waitFor();
  requests.length = 0;
  await delayed.fulfill({json:{id:"a",name:"核算",state:"running",output:"迟到结果",replies:["y"]}});
  await page.waitForResponse(r => r.url().endsWith("/api") && r.request() !== delayed.request() && r.request().postDataJSON().id === "a");
  assert.equal(await links.getAttribute("data-result"),"a");
  assert.equal(await page.locator("#title").innerText(),"调度 · 已完成");
  assert.equal(await page.locator(".ruleDetail p").last().innerText(),"暂无最终答复");
  assert.deepEqual(requests.map(r => r.id || r.action),["state","x","a"]);
});

for (const kind of ["委托","回信"]) test(kind+"详情原位更新状态和最终结果，每轮每条消息只查一次", async t => {
  const {page,links,records:[a,,x],requests} = await openFlow(t);
  const m = kind === "委托" ? a : x;
  Object.assign(m,{state:"queued",output:""});
  await page.locator('.flowRow[data-result="a"]').click();
  if (m === x) await links.filter({hasText:"排队中"}).click();
  await links.filter({hasText:"已完成"}).waitFor();
  const title = page.locator("#title");
  const output = page.locator(".ruleDetail p").last();
  assert.equal(await title.innerText(),m.name+" · 排队中");
  const detail = await page.locator(".ruleDetail").elementHandle();
  requests.length = 0;
  const hide = value => page.evaluate(hidden => {
    Object.defineProperty(document,"hidden",{value:hidden,configurable:true});
    document.dispatchEvent(new Event("visibilitychange"));
  },value);
  await hide(true);
  await page.waitForTimeout(1000);
  assert.deepEqual(requests,[]);
  await hide(false);
  for (const [state,label] of [["running","运行中"],["completed","已完成"],["queued","排队中"],["cancelled","已取消"]]) {
    m.state = state;
    m.output = state === "completed" ? kind+"结果 <79.55>" : "";
    await title.filter({hasText:m.name+" · "+label}).waitFor();
    assert.equal(await output.innerText(),m.output || "暂无最终答复");
  }
  assert.ok(await detail.evaluate(el => el.isConnected));
  const ids = new Set();
  for (const r of requests) {
    if (r.action === "state") ids.clear();
    else {
      assert.ok(["a","x"].includes(r.id) && !ids.has(r.id));
      ids.add(r.id);
    }
  }
});


test("回信查询失败显示原始原因，不渲染 HTML", async t => {
  const {page,links}=await openFlow(t);
  await page.route("**/api", route=>{
    const {action,id}=route.request().postDataJSON();
    if(action==="status"&&id==="x")
      return route.fulfill({status:409,json:{code:"conflict",error:"已变化 <img src=x>"}});
    return route.fallback();
  });
  await page.locator('[data-result="a"]').click();
  await links.filter({hasText:"已变化 <img src=x>"}).waitFor();
  assert.equal(await links.locator("img").count(),0);
});
