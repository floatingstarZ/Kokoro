// Driven by needs_attention_checks.py against its own loopback Space.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const [origin, mode] = process.argv.slice(2);
const ids = JSON.parse(process.env.ATTENTION_IDS);
const url = origin + "/api";
const home = "总览", icons = "图标检查", report = "报表导出";
const errors = [], writes = [], reads = [];
const compact = ["narrow","deepApproval","reopen","heldReview"].includes(mode);
const viewport = compact ? {width:320,height:568} : {width:1280,height:800};
const address = name => origin + "/#agent=" + ids[name] + "&view=log";
const review = (id,inline=false) => (inline?"#attentionList":"#messages")+' [data-action="review"][data-id="' + id + '"]';
const inlineAccept = '#attentionList [data-action="accept"]';
const accept = '#approval [data-action="accept"]';
const shot = async (p, name) => {
  if (process.env.ATTENTION_SHOTS) await p.screenshot({
    path:path.join(process.env.ATTENTION_SHOTS, mode + "-" + name + ".png")
  });
};
const response = (p, action) => p.waitForResponse(r =>
  r.url() === url && r.request().postDataJSON().action === action);
const painted = p => p.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));

async function atLog(p, name) {
  await p.locator('#scroll[data-current="' + ids[name] + '"]').waitFor();
  assert.equal(await p.innerText("#current>b"), name);
  const params = new URLSearchParams(new URL(p.url()).hash.slice(1));
  assert.equal(params.get("agent"), ids[name]);
  assert.equal(params.get("view"), "log");
}

async function open(browser, name) {
  const p = await browser.newPage({viewport, locale:"zh-CN", isMobile:compact});
  p.setDefaultTimeout(5000);
  p.on("pageerror", e => errors.push(e.message));
  p.on("websocket", () => errors.push("定位时不应接入终端"));
  p.on("request", r => {
    if (r.url() !== url) return;
    const {action,sid,id,allow} = r.postDataJSON();
    if (action === "state" || action === "status") reads.push({action,sid});
    else writes.push([action,sid,action === "approval" ? allow : id]);
  });
  await p.addInitScript(key => sessionStorage.setItem("space-key",key), process.env.TAB_KEY);
  const [state] = await Promise.all([response(p,"state"),p.goto(address(name))]);
  await atLog(p,name);
  if (name === home) checkSummary(await state.text());
  return p;
}

function checkSummary(snapshot) {
  const token = process.env.ATTENTION_TOKEN;
  assert.ok(!token || !snapshot.includes(token),"非当前审批的操作令牌进入摘要");
  assert.ok(!/旧记录末尾|无关会话正文|仅审批详情可见/.test(snapshot),"非当前会话的详情进入摘要");
  for (const item of JSON.parse(snapshot).attention||[]) {
    if (item.kind==="approval") assert.deepEqual(Object.keys(item).sort(),["id","kind","method","sid"]);
  }
}

async function list(p, count) {
  if (!await p.isVisible("aside")) await p.click("#toggle");
  const entry = p.locator("aside").getByRole("button",{name:/需要我处理/});
  assert.equal(await entry.count(), 1, "侧栏应提供全空间「需要我处理」入口");
  if (count) assert.match(await entry.innerText(), new RegExp("\\b" + count + "\\b"));
  const [snapshot] = await Promise.all([response(p,"state"),entry.click()]);
  await snapshot.finished();
  await painted(p);
  if (await p.innerText("#current>b") === home) checkSummary(await snapshot.text());
  const dialog = p.locator("#dialog");
  await dialog.waitFor();
  assert.ok(await dialog.evaluate(d => d.scrollWidth <= d.clientWidth));
  await shot(p,"list-" + count);
  return dialog;
}

async function confirmReview(p, id, proceed) {
  let message;
  p.once("dialog", async d => {
    message = d.message();
    if (proceed) await d.accept();
    else await d.dismiss();
  });
  const inline = await p.isVisible("#dialog");
  await p.locator(review(id,inline)).click();
  assert.match(message, /核对.*放行队列.*不会重发/);
  if (id === "archive") assert.match(message, /已归档[\s\S]*保持关闭/);
  if (id === "old" && inline) assert.match(message,/报表导出/);
}

// Hold one real request. The caller controls when its real response reaches the tab.
async function hold(p, action, sid, matches=()=>true) {
  let resolve;
  const pending = new Promise(done => { resolve = done; });
  await p.route(url,route => {
    const body = route.request().postDataJSON();
    if (!resolve || body.action !== action || sid && body.sid !== sid || !matches(body)) return route.fallback();
    resolve(route);
    resolve = null;
  });
  return async () => {
    let timer;
    const timeout = new Promise((_,reject) => {
      timer = setTimeout(() => reject(Error("未收到请求 " + action)),5000);
    });
    try { return await Promise.race([pending,timeout]); }
    finally { clearTimeout(timer); }
  };
}

async function scope(p) {
  await p.click('[data-fold="' + ids[home] + '"]');
  await p.click("#searchBtn");
  await p.fill("#search",home);
  assert.equal(await p.locator('#agents [data-sid="' + ids[icons] + '"]').count(),0);
  const panel = await list(p,5);
  const worker = panel.getByRole("button",{name:/图标检查/});
  assert.equal(await worker.filter({hasText:/审批/}).count(),1);
  assert.equal(await worker.filter({hasText:/核对/}).count(),2);
  assert.equal(await panel.getByRole("button",{name:/报表导出/}).count(),1);
  assert.doesNotMatch(await panel.innerText(), /failed|queued|interrupted|sending|cancelled|running/);
  assert.ok(reads.every(r => r.action === "state" && (!r.sid || r.sid === ids[home])), "不能扫描各会话记录");
  const archived = panel.getByRole("button",{name:/已归档/});
  assert.match(await archived.innerText(), /已关闭/);
  await archived.click();
  await p.locator(review("archive",true)).waitFor();
  assert.match(await panel.innerText(),/已归档.*已关闭/);
  await atLog(p,home);
  await confirmReview(p,"archive",true);
  await panel.getByRole("button",{name:/下一项/}).waitFor();
  await atLog(p,home);
  await p.click("#cancel");
  // Both records belong to the same worker. Each row must locate its own message.
  for (const [id,text] of [["terminal","核对终端结果"],["clock","核对定时结果"]]) {
    await list(p,4);
    await worker.filter({hasText:text}).click();
    await panel.getByRole("button",{name:"打开原会话"}).click();
    await atLog(p,icons);
    assert.equal(await p.locator('article.located [data-action="review"]').getAttribute("data-id"),id);
    assert.ok(await p.locator(review(id)).isEnabled());
    assert.equal(await p.locator(accept).isVisible(),false);
  }
  await confirmReview(p,"clock",true);
  const next = p.getByRole("button",{name:/下一项.*图标检查/});
  await next.click();
  await atLog(p,icons);
  await p.click('#approval [data-action="decline"]');
  await next.click();
  await atLog(p,icons);
  await p.locator(review("terminal")).waitFor();
  assert.deepEqual(writes,[["review",ids["已归档"],"archive"],["review",ids[icons],"clock"],
                           ["approval",ids[icons],false]]);
}

async function narrow(p) {
  await p.fill("#prompt","总览草稿");
  await p.locator('[data-record="msg:overview6"]').evaluate(el=>el.scrollIntoView({block:"start"}));
  const position = () => p.locator("#scroll").evaluate(el=>el.scrollTop);
  const initial = await position();
  assert.ok(initial > 250);
  const panel = await list(p,2);
  await panel.getByRole("button",{name:/图标检查/}).click();
  await p.locator(inlineAccept).waitFor();
  await atLog(p,home);
  assert.match(await panel.innerText(),/仅审批详情可见/);
  await shot(p,"approval");
  const pause = await hold(p,"approval");
  await p.dblclick(inlineAccept);
  const approval = await pause();
  const result = await approval.fetch();
  assert.equal(result.status(),200);
  const reread = await hold(p,"state");
  await approval.fulfill({response:result});
  const state = await reread();
  const next = p.getByRole("button",{name:/下一项/});
  assert.equal(await next.isVisible() && await next.isEnabled(),false,"收到新快照前不能假报完成");
  // The reply was 200, but the first read after the action fails.
  await state.abort("failed");
  await p.locator("#connection.offline").waitFor({state:"attached"});
  assert.equal(await next.isVisible(),false);
  assert.equal(await p.isVisible(inlineAccept) && await p.isEnabled(inlineAccept),false);
  await shot(p,"reread-failed");
  await p.getByRole("button",{name:"重试"}).click();
  await next.waitFor();
  await shot(p,"next");
  await next.click();
  await atLog(p,home);
  const old = p.locator(review("old",true));
  await old.waitFor();
  assert.match(await p.innerText('[data-record="msg:old"]'),/旧记录末尾/);
  assert.ok(await old.evaluate(el => {
    const r=el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  }),"应定位到最近 100 条之前的核对按钮");
  await shot(p,"old");
  assert.deepEqual(writes,[["approval",ids[icons],true]]);
  await noop(p);
  await confirmReview(p,"old",true);
  await old.waitFor({state:"detached"});
  assert.deepEqual(writes.slice(1),[["review",ids[report],"old"],["review",ids[report],"old"]]);
  await panel.getByText(/暂无|没有需要|已全部处理/).waitFor();
  assert.ok(reads.every(r=>r.sid===ids[home]),"处理跨会话待办不能切换原会话");
  await shot(p,"list-0");
  await p.click("#cancel");
  assert.equal(await p.isVisible("aside"),false);
  await atLog(p,home);
  assert.equal(await p.inputValue("#prompt"),"总览草稿");
  assert.ok(Math.abs(await position() - initial) <= 1,"原会话的阅读位置改变了");
}

async function replaced(p) {
  const dialog = await list(p,2);
  await dialog.getByRole("button",{name:/图标检查/}).click();
  await dialog.getByRole("button",{name:/下一项.*图标检查/}).waitFor();
  await atLog(p,home);
  assert.equal(await p.locator(inlineAccept).isVisible(),false,"同一轮的新审批不能替换旧选择");
  assert.deepEqual(writes,[]);
  await p.getByRole("button",{name:/下一项.*图标检查/}).click();
  await p.locator(inlineAccept).waitFor();
  await shot(p,"reopened");
  await dialog.locator('[data-action="decline"]').click();
  await p.getByRole("button",{name:/下一项.*报表导出/}).waitFor();
  assert.deepEqual(writes,[["approval",ids[icons],false]]);
}

async function switchItems(p,browser) {
  await p.fill("#prompt","不离开总览");
  const panel=await list(p,2);
  const pick=name=>panel.getByRole("button",{name:new RegExp(name)}).click();
  const pause=await hold(p,"state",ids[home],b=>b.attention_item?.sid===ids[icons]);
  await pick(icons);
  const first=await pause();
  const snapshot=await first.fetch();
  assert.match(await snapshot.text(),/仅审批详情可见/);
  assert.doesNotMatch(await snapshot.text(),/旧记录末尾/);
  await pick("全部");
  await pick(report);
  const old=p.locator(review("old",true));
  await old.waitFor();
  await first.fulfill({response:snapshot});
  await painted(p);
  assert.match(await panel.innerText(),/旧记录末尾/);
  assert.equal(await p.isVisible(inlineAccept),false,"之前选中的审批不得覆盖现在的核对项");
  const cached=await response(p,"state");
  checkSummary(await cached.text());
  await confirmReview(p,"old",false);
  assert.deepEqual(writes,[]);

  await pick("全部");
  await pick(icons);
  const other=await open(browser,icons);
  const wait=await hold(p,"approval");
  await p.click(inlineAccept);
  const req=await wait();
  await p.click("#cancel");
  await list(p,2);
  await pick(report);
  await old.waitFor();
  const declined=response(other,"approval");
  await other.click('#approval [data-action="decline"]');
  assert.equal((await declined).status(),200);
  const late=await req.fetch();
  assert.equal(late.status(),409);
  const fresh=response(p,"state");
  await req.fulfill({response:late});
  await (await fresh).finished();
  await painted(p);
  await atLog(p,home);
  assert.ok(await old.isEnabled());
  assert.doesNotMatch(await panel.innerText()+await p.innerText("main"),/审批已失效|已处理|下一项/);
  assert.equal(await p.inputValue("#prompt"),"不离开总览");
  assert.deepEqual(writes,[["approval",ids[icons],true],["approval",ids[icons],false]]);
}

async function race(p, browser) {
  const other = await open(browser,icons);
  const pause = await hold(p,"approval");
  await p.click(accept);
  const first = await pause();
  const declined = response(other,"approval");
  await other.click('#approval [data-action="decline"]');
  assert.equal((await declined).status(),200);
  const late = await first.fetch();
  assert.equal(late.status(),409);
  const slow = await hold(p,"state",ids[report]);
  await p.goto(address(report));
  const previous = await slow();
  const snapshot = await previous.fetch();
  await p.goto(address(home));
  await atLog(p,home);
  await p.fill("#prompt","切换后的草稿");
  await previous.fulfill({response:snapshot});
  await painted(p);
  await atLog(p,home);
  const refresh = response(p,"state");
  await first.fulfill({response:late});
  await (await refresh).finished();
  await painted(p);
  await atLog(p,home);
  assert.deepEqual(writes,[["approval",ids[icons],true],["approval",ids[icons],false]]);
  assert.equal(await p.inputValue("#prompt"),"切换后的草稿");
  assert.doesNotMatch(await p.innerText("main"),/审批已失效|已处理|下一项/,"旧审批结果污染新会话");
}

async function held(p) {
  const isReview = mode === "heldReview", name = isReview ? report : icons;
  const inline = isReview ? review("old",true) : inlineAccept;
  const direct = isReview ? review("old") : accept;
  const panel = await list(p,2);
  const pick = who => panel.getByRole("button",{name:new RegExp(who)}).click();
  await pick(name);
  const waiting = await hold(p,isReview?"review":"approval",ids[name]);
  if (isReview) await confirmReview(p,"old",true);
  else await p.click(inline);
  const slow = await waiting();
  await p.click("#cancel");
  await p.click("#toLog");
  await list(p,2);
  await pick(name);
  await p.locator(inline).waitFor();
  await shot(p,"reentered");
  const disabled = [await p.isDisabled(inline)];
  await pick("全部");
  await pick(isReview?icons:report);
  assert.ok(await p.isEnabled(isReview?inlineAccept:review("old",true)),"不能锁住其他事项");
  await pick("全部");
  await pick(name);
  await pick("打开原会话");
  await atLog(p,name);
  await shot(p,"direct");
  disabled.push(await p.isDisabled(direct));
  assert.deepEqual(disabled,[true,true],"重新打开和直达原会话都应锁住正在提交的事项");
  if (!isReview) assert.ok(await p.isDisabled('#approval [data-action="decline"]'));
  await p.locator(direct).evaluate(b=>b.click());
  assert.equal(writes.length,1);
  const result = await slow.fetch();
  assert.equal(result.status(),200);
  await slow.fulfill({response:result});
  await p.locator(direct).waitFor({state:"detached"});
  await p.getByRole("button",{name:/下一项/}).waitFor();
  assert.deepEqual(writes,[[isReview?"review":"approval",ids[name],isReview?"old":true]]);
}

async function newToken(p) {
  const panel = await list(p,2);
  await panel.getByRole("button",{name:/图标检查/}).click();
  const waiting = await hold(p,"approval");
  await p.click(inlineAccept);
  const slow = await waiting();
  await p.click("#cancel");
  await p.goto(address(report));
  await atLog(p,report);
  await list(p,2);
  await panel.getByRole("button",{name:/图标检查/}).click();
  await p.locator(inlineAccept).waitFor();
  assert.match(await panel.innerText(),/修改文件/);
  assert.ok(await p.isEnabled(inlineAccept));
  await p.click('#attentionList [data-action="decline"]');
  await panel.getByRole("button",{name:/下一项/}).waitFor();
  const result = await slow.fetch();
  assert.equal(result.status(),409);
  await slow.fulfill({response:result});
  await (await response(p,"state")).finished();
  assert.deepEqual(writes,[["approval",ids[icons],true],["approval",ids[icons],false]]);
  assert.doesNotMatch(await panel.innerText()+await p.innerText("main"),/审批已失效/);
}

async function retry(p) {
  const pause = await hold(p,"approval");
  await p.click(accept);
  const slow = await pause();
  const readback = await hold(p,"state");
  await slow.fulfill({status:503,json:{error:"模拟写入失败"}});
  const read = await readback();
  assert.ok(await p.isDisabled(accept),"权威读回前不能重试");
  await read.abort();
  await p.locator("#connection.offline").waitFor({state:"attached"});
  assert.ok(await p.isDisabled(accept));
  await p.locator("#connection.online").waitFor({state:"attached"});
  assert.ok(await p.isEnabled(accept));
  assert.equal(writes.length,1,"恢复不应自动重发");
  await p.click('#approval [data-action="decline"]');
  await p.locator(accept).waitFor({state:"detached"});
  assert.deepEqual(writes,[["approval",ids[icons],true],["approval",ids[icons],false]]);
}

function post(p,data) {
  return p.request.post(url,{headers:{"X-KoKoRo":"1","X-Space-Key":process.env.TAB_KEY,Origin:origin},data});
}

async function staleReview(p) {
  const inline = mode !== "close";
  const panel = await list(p,2);
  await panel.getByRole("button",{name:/报表导出/}).click();
  if (!inline) {
    await panel.getByRole("button",{name:"打开原会话"}).click();
    await atLog(p,report);
  }
  await confirmReview(p,"old",false);
  assert.deepEqual(writes,[]);
  const dialog = p.waitForEvent("dialog");
  const submitted = response(p,"review");
  const click = p.locator(review("old",inline)).click();
  const d = await dialog;
  assert.equal(d.message().includes("保持关闭"),mode==="reopen");
  const changed = await post(p,{action:mode,sid:ids[report],name:report,new_name:"报表复核"});
  await d.accept();
  await click;
  assert.equal(changed.status(),200,await changed.text());
  const result = await submitted;
  assert.equal(result.status(),409,"确认所依据的会话条件变化必须阻止旧核对");
  assert.match(await result.text(),/重新核实|重新确认/);
  await p.locator(inline?"#dialog":"main").getByText(/重新核实|重新确认/).first().waitFor();
  await shot(p,"conflict");
  assert.equal(await p.innerText("#attentionCount"),"2");
  if (mode !== "rename") {
    const retry = p.waitForEvent("dialog");
    const again = p.locator(review("old",inline)).click();
    const fresh = await retry;
    assert.equal(fresh.message().includes("保持关闭"),mode==="close");
    await fresh.dismiss();
    await again;
  }
  assert.deepEqual(writes,[["review",ids[report],"old"]]);
  console.log(mode,"旧确认被拒绝",result.status(),"取消不写，重新读取仍有 2 项");
}

async function locateApproval(p) {
  const deep = mode==="deepApproval";
  const panel = await list(p,2);
  await panel.getByRole("button",{name:/图标检查/}).click();
  await p.locator(inlineAccept).waitFor();
  await panel.getByRole("button",{name:"打开原会话"}).click();
  await atLog(p,icons);
  await p.locator(accept).waitFor();
  await painted(p);
  await shot(p,"located");
  const item = p.locator('#messages article.located[data-record="msg:active"] .bubble');
  assert.equal(await item.count(),1,"原审批任务要精确定位一次");
  assert.equal(await p.locator("#messages article.located").count(),1);
  assert.equal(await p.locator("#messages article").count(),deep?101:31);
  assert.equal(await p.locator('[data-record="msg:active"]').count(),1);
  assert.equal(await p.locator('#messages [data-action="drop"]').first().getAttribute("data-id"),deep?"q5":"q0");
  assert.ok(await item.evaluate(el=>{
    const r=el.getBoundingClientRect(),area=document.getElementById("scroll").getBoundingClientRect();
    return r.bottom>area.top && r.top<area.bottom;
  }),"应直接滚到审批原始任务");
  assert.match(await p.innerText("#approval"),/turn-active/);
  const ordinary = await post(p,{action:"state",attention:true,sid:ids[icons]});
  assert.equal((await ordinary.json()).messages.length,deep?100:31);
  await p.click('#approval [data-action="decline"]');
  await p.getByRole("button",{name:/下一项/}).waitFor();
  assert.equal(await p.locator("#messages article.located").count(),0);
  assert.deepEqual(writes,[["approval",ids[icons],false]]);
}

async function invalidApproval(p) {
  const panel = await list(p,0);
  const reason = await panel.innerText();
  await shot(p,"list");
  await p.click("#cancel");
  await p.goto(address(icons));
  await atLog(p,icons);
  await shot(p,"direct");
  const state = await post(p,{action:"state",sid:ids[icons]});
  const denied = await post(p,{action:"approval",sid:ids[icons],token:process.env.ATTENTION_TOKEN,allow:true});
  assert.equal(denied.status(),409,"不能用真实令牌绕过冲突检查");
  assert.ok(!(await state.json()).approval,"普通记录页也不能返回矛盾审批");
  assert.match(reason,/不一致|冲突|无法核实/);
  assert.doesNotMatch(reason,/暂无/);
  assert.equal(await p.innerText("#attentionCount"),"—");
  assert.equal(await p.isVisible(accept)&&await p.isEnabled(accept),false);
  assert.match(await p.innerText("main"),/不一致|冲突|无法核实/);
  assert.deepEqual(writes,[]);
}

async function duplicate(p) {
  let conflict = "same";
  await p.route(url,async route=>{
    if (route.request().postDataJSON().action !== "state") return route.fallback();
    // Inject rows into a full snapshot, never a stats-only polling response.
    const result = await route.fetch({postData:{...route.request().postDataJSON(),state_version:null}});
    const data = await result.json();
    const first = data.attention.find(i=>i.kind==="approval");
    if (conflict==="missing") delete data.attention;
    else if (conflict==="empty") data.attention=[];
    else data.attention.push(conflict==="same"?first:{...first,method:"item/fileChange/requestApproval"});
    await route.fulfill({response:result,json:data});
  });
  const panel = await list(p,0);
  assert.equal(await panel.getByRole("button",{name:/图标检查/}).count(),1);
  assert.equal(await p.innerText("#attentionCount"),"2");
  await panel.getByRole("button",{name:/图标检查/}).click();
  await p.locator(inlineAccept).waitFor();
  conflict = "changed";
  await panel.getByText(/不一致|冲突|无法核实/).first().waitFor();
  await shot(p,"conflict");
  assert.equal(await p.innerText("#attentionCount"),"—");
  assert.equal(await p.isVisible(inlineAccept)&&await p.isEnabled(inlineAccept),false);
  await p.click("#cancel");
  assert.equal(await p.isVisible(accept)&&await p.isEnabled(accept),false);
  for (conflict of ["empty","missing"]) {
    await (await response(p,"state")).finished();
    await painted(p);
    assert.equal(await p.innerText("#attentionCount"),"—");
    assert.equal(await p.isVisible(accept)&&await p.isEnabled(accept),false);
  }
  conflict = "same";
  await p.locator('#approval [data-action="accept"]:enabled').waitFor();
  assert.deepEqual(writes,[]);
}

async function inconsistent(p) {
  const panel = await list(p,4);
  const post = mode==="afterApproval", log = mode==="atReview";
  if (log) {
    await panel.locator('[data-need="old"]').click();
    await panel.getByRole("button",{name:"打开原会话"}).click();
    await atLog(p,report);
    await p.locator('article.located[data-record="msg:old"]').waitFor();
  }
  // The selected session has no approval. Only corrupt the delivered list, never the agents.
  let fault;
  await p.route(url,async route=>{
    const {action} = route.request().postDataJSON();
    if (post && action==="approval") fault="empty";
    if (action!=="state" || !fault) return route.fallback();
    const response = await route.fetch({postData:{...route.request().postDataJSON(),state_version:null}});
    const data = await response.json();
    assert.equal(data.approval,null);
    assert.equal(data.attention.length,post?3:4);
    if (log) {
      assert.equal(data.messages,null);
      assert.equal(data.history_version,route.request().postDataJSON().history_version);
      assert.equal(data.attention.filter(i=>i.sid===ids[report]).length,2);
    }
    const approval = data.attention.find(i=>i.kind==="approval");
    const queued = ids["普通排队"];
    assert.equal(data.agents.find(a=>a.sid===queued).state,"queued");
    if (fault==="empty") data.attention=[];
    if (fault==="missingReview") data.attention=data.attention.filter(i=>i.id!=="old");
    if (fault==="missingApproval") data.attention=data.attention.filter(i=>i!==approval);
    if (fault==="owner") approval.sid=queued;
    if (fault==="extra") data.attention.push({...approval,sid:queued,id:"extra"});
    if (fault==="extraReview") data.attention.push({sid:queued,id:"queue",kind:"review",ts:1});
    await route.fulfill({response,json:data});
  });
  if (post) {
    await panel.getByRole("button",{name:/图标检查/}).click();
    await p.click('#attentionList [data-action="decline"]');
  }
  const box = log ? p.locator("#attentionBar") : panel;
  const faults = post ? ["empty"] : log ? ["missingReview","empty"] :
    ["owner","extra","extraReview","missingReview","missingApproval","empty"];
  for (const kind of faults) {
    fault=kind;
    await (await response(p,"state")).finished();
    await painted(p);
    await shot(p,kind);
    assert.equal(await p.textContent("#attentionCount"),"—",kind);
    assert.match(await box.innerText(),/冲突|不完整|无法读取/);
    assert.doesNotMatch(await box.innerText(),/普通排队|暂无|下一项|全部 0/);
    assert.equal(await box.locator("[data-need],[data-action]:enabled").count(),0);
    if (log) assert.ok(await p.isDisabled(review("old")));
    const retry = box.getByRole("button",{name:"重试"});
    assert.ok(await retry.isVisible());
    fault=null;
    await retry.click();
    if (log) {
      await p.locator(review("old")+":enabled").waitFor();
      assert.equal(await p.locator("article.located").getAttribute("data-record"),"msg:old");
    } else {
      await panel.getByRole("button",{name:/报表导出/}).waitFor();
      assert.equal(await panel.locator("[data-need]").count(),post?3:4);
      assert.equal(await panel.getByRole("button",{name:/图标检查/}).count(),post?0:1);
    }
    assert.equal(await p.textContent("#attentionCount"),post?"3":"4");
    assert.deepEqual(writes,post?[["approval",ids[icons],false]]:[]);
  }
  // A corrupt list must not be reused even if the server revision is unchanged.
  if(post){
    fault="empty";
    await p.locator('#attentionCount:text-is("—")').waitFor();
    fault=null;
    await p.locator('#attentionCount:text-is("3")').waitFor();
    assert.deepEqual(writes,[["approval",ids[icons],false]]);
  }
}

async function noop(p) {
  const before = writes.length;
  await confirmReview(p,"old",false);
  assert.equal(writes.length,before,"取消确认不应发出请求");
  const pause = await hold(p,"review");
  await confirmReview(p,"old",true);
  const request = await pause();
  assert.deepEqual(writes.slice(before),[["review",ids[report],"old"]]);
  // The server scopes review by SID + ID. A mismatched pair returns 200 {} without changing a row.
  const result = await request.fetch({postData:{...request.request().postDataJSON(),sid:ids[home]}});
  assert.equal(result.status(),200);
  assert.deepEqual(await result.json(),{});
  const reread = response(p,"state");
  await request.fulfill({response:result});
  await (await reread).finished();
  await painted(p);
  await atLog(p,mode==="narrow"?home:report);
  if (mode==="narrow") assert.match(await p.innerText("#dialog"),/状态未变/);
  await shot(p,"unchanged");
  assert.ok(await p.locator(review("old",mode==="narrow")).isEnabled());
  assert.doesNotMatch(await p.innerText(mode==="narrow"?"#dialog":"main"),/已处理|已解除阻塞|处理完成|下一项/);
  assert.equal(writes.length,before + 1,"不能重放核对请求");
  if (mode === "noop") console.log("取消未写入，错误 SID 返回 200 {}，重读后原记录仍待核对");
}

async function empty(p) {
  const panel = await list(p,0);
  const emptyText = /暂无|没有需要|已全部处理/;
  assert.match(await panel.innerText(),emptyText);
  const fail = route => route.request().postDataJSON().action === "state" ? route.abort() : route.fallback();
  await p.route(url,fail);
  await p.locator("#connection.offline").waitFor({state:"attached"});
  assert.doesNotMatch(await panel.innerText(),emptyText);
  assert.match(await panel.innerText(),/读取失败|重试|未能读取|无法读取|重新连接|暂不可用/);
  await shot(p,"unavailable");
  await p.unroute(url,fail);
  await p.locator("#connection.online").waitFor({state:"attached"});
  assert.match(await panel.innerText(),emptyText);
  const bad = await hold(p,"state");
  await (await bad()).fulfill({status:200,json:{}});
  await p.locator("#connection.offline").waitFor({state:"attached"});
  assert.doesNotMatch(await panel.innerText(),emptyText);
  await panel.getByRole("button",{name:"重试"}).click();
  await panel.getByText(emptyText).waitFor();
  assert.deepEqual(writes,[]);
}

(async () => {
  const browser = await chromium.launch();
  try {
    const p = await open(browser, ["race","retry","duplicate"].includes(mode) ? icons : mode === "noop" ? report : home);
    try {
      await ({scope,narrow,replaced,switchItems,race,noop,empty,heldApproval:held,heldReview:held,
              newToken,retry,reopen:staleReview,close:staleReview,rename:staleReview,
              deepApproval:locateApproval,recentApproval:locateApproval,invalidApproval,
              duplicateRequest:invalidApproval,wrongThread:invalidApproval,duplicate,
              inconsistent,afterApproval:inconsistent,atReview:inconsistent})[mode](p,browser);
      assert.deepEqual(errors,[]);
    } catch (error) {
      await shot(p,"failed");
      throw error;
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
