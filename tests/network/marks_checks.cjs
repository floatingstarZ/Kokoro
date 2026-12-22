// Browser-local points. Synthetic sessions only, no connected terminal.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

const star="#messages .markStar",hit="#findContext article.hit";
const item={sender:"user",body:"只在原文出现的提问",output:"原始答复",state:"completed",ts:1785456000};
async function fixture(t,width=1180){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const context=await browser.newContext({viewport:{width,height:740}});
  context.setDefaultTimeout(4500);
  const agents=[{sid:"a",name:"设计"},{sid:"b",name:"资料",closed_at:item.ts}];
  const requests=[],errors=[];
  t.after(()=>assert.deepEqual(errors,[]));
  const old={...item,id:"old",record:"msg:old",ts:item.ts-500};
  const state={agents,cwd:"/project",timers:[],attention:[]};
  await context.routeWebSocket("**/*",()=>errors.push("unexpected terminal"));
  await context.route("**/*",route=>{
    const request=route.request(),file=new URL(request.url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const q=request.postDataJSON();
    requests.push(q);
    const row={...item,id:"1",inherited:q.sid==="b",record:q.sid==="b"?"base:b:1":"msg:1"};
    if(q.action==="state")return route.fulfill({json:{...state,messages:[row]}});
    if(q.action==="history_search")return route.fulfill({json:{hits:[{...old,answer:["原始","答复",""]}]}});
    if(q.action==="history")return route.fulfill({json:{
      messages:q.around==="msg:old"?[old,row]:[row],has_more:false,has_newer:false
    }});
    errors.push(q.action);
    return route.abort();
  });
  const open=async(sid="a",blocked=false)=>{
    const page=await context.newPage();
    page.on("pageerror",e=>errors.push(e.message));
    if(blocked)await page.addInitScript(()=>Object.defineProperty(window,"localStorage",{get(){throw Error("disabled")}}));
    await page.goto("http://points.test/#agent="+sid+"&view=log");
    await page.waitForSelector(star);
    return page;
  };
  return {state,open,requests,old};
}
async function list(p){
  if(!await p.isVisible("aside"))await p.click("#toggle");
  await p.click("#marksBtn");
  await p.waitForSelector("#markQuery");
}

test("收藏跨标签同步，备注可检索且只保存在本项目本机，移除时保护备注",async t=>{
  const {state,open,requests}=await fixture(t);
  const p=await open(),other=await open();
  await p.check(star);
  await other.waitForSelector(star+":checked");
  await list(other);
  await other.click("[data-edit]");
  const note='设计定稿"><img src=x onerror=alert(1)>';
  await other.fill('input[name=note]',note);
  await other.click("#confirm");
  await p.waitForFunction(()=>Object.values(localStorage).some(v=>v.includes("设计定稿")));
  await p.reload();
  await list(p);
  assert.equal(await p.textContent(".markJump b"),note);
  assert.equal(await p.locator(".markJump img").count(),0);
  assert(!await p.evaluate(()=>JSON.stringify(localStorage).includes("只在原文")));
  assert(!JSON.stringify(requests).includes("设计定稿"));
  await p.fill("#markQuery","找不到");
  assert.equal(await p.locator(".markRow").count(),0);
  await p.fill("#markQuery","定稿");
  assert.equal(await p.locator(".markRow").count(),1);
  state.cwd="/other";
  await p.evaluate(()=>refresh());
  assert.equal(await p.locator(".markRow").count(),0);
  state.cwd="/project";
  await p.evaluate(()=>refresh());
  p.once("dialog",d=>d.dismiss());
  await p.click("[data-remove]");
  assert(await p.isChecked(star));
  p.once("dialog",d=>d.accept());
  await p.click("[data-remove]");
  await other.waitForSelector(star+":not(:checked)");
  assert.equal(await p.textContent("#markCount"),"");
});

test("搜索收藏旧记录，窄屏跨会话回看，已关闭分叉独立定位，拒绝失效记录和同名替代",async t=>{
  const {state,open,requests,old}=await fixture(t,320);
  const p=await open();
  await p.click("#historyFind");
  await p.fill("#findText","答复");
  await p.click("#findSubmit");
  await p.click(".findHit");
  await p.check(hit+" .markStar");
  const fork=await open("b");
  assert(!await fork.isChecked(star));
  await fork.check(star);
  state.agents[0].name="产品设计";
  await fork.evaluate(()=>refresh());
  await list(fork);
  assert.match(await fork.textContent("#markList"),/已关闭 · 继承/);
  assert(await fork.evaluate(()=>document.querySelector("#dialog").scrollWidth<=innerWidth));
  await fork.fill("#markQuery","产品");
  await fork.click(".markJump");
  await fork.waitForSelector(hit+" .markStar:checked");
  assert.equal(await fork.getAttribute(hit,"data-record"),"msg:old");
  assert(requests.some(q=>q.sid==="a"&&q.around==="msg:old"&&q.limit===21));
  await fork.click("#findBack");
  await fork.fill("#markQuery","资料");
  await fork.click(".markJump");
  await fork.waitForSelector(hit+'[data-record="base:b:1"]');
  assert(await fork.isHidden("#bottom"));
  await fork.uncheck(hit+" .markStar");
  assert(!await fork.isChecked(star));
  await fork.click("#findBack");
  old.ts++;
  await fork.click(".markJump");
  await fork.waitForSelector("#findNote[data-error]");
  assert(await fork.isHidden("#findContext"));
  state.agents[0].sid="reused";
  await fork.evaluate(()=>refresh());
  await list(fork);
  assert(await fork.isDisabled(".markJump"));
  await fork.click("[data-remove]");
  assert.equal(await fork.textContent("#markCount"),"");
});

test("另一标签取消收藏，未提交的旧备注不能重新创建记忆点",async t=>{
  const {open}=await fixture(t);
  const p=await open();
  await p.check(star);
  const other=await open();
  await list(p);
  await p.click("[data-edit]");
  await p.fill('input[name=note]',"保留草稿");
  await other.uncheck(star);
  await p.waitForSelector(star+":not(:checked)");
  await p.click("#confirm");
  assert.match(await p.textContent("#error"),/已变化/);
  assert.equal(await p.inputValue("input[name=note]"),"保留草稿");
  assert.equal(await p.textContent("#markCount"),"");
});

test("浏览器拒绝存储时明确提示，保持记录可用",async t=>{
  const {open}=await fixture(t);
  const p=await open("a",true);
  await p.click(star);
  assert(!await p.isChecked(star));
  await list(p);
  assert.match(await p.textContent("#markList"),/存储不可用/);
  await p.click("#cancel");
  assert.equal(await p.textContent(".bubble"),item.body);
});
