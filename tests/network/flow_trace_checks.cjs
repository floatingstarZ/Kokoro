// NODE_PATH=$HOME/node_modules node --test tests/network/flow_trace_checks.cjs
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

const report="A17 复核完毕，退款页可发布。\n"+"复核项目 <img src=x>，通过。\n".repeat(12)+"结论：未出现重复退款。";
const decision="A17 已纳入发布清单，等 B7 的加载速度结论。";
async function fixture(t,width=360){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width,height:width===360?740:900}});
  page.setDefaultTimeout(4500);
  const task={name:"QA复核",sender:"统筹",return_result:1,state:"completed"};
  const reply={name:"统筹",sender:"QA复核",state:"completed"};
  const a={...task,id:"a",body:"A16 核对退款页",output:"有一处重复提交。"};
  const b={...task,id:"b",body:"A17 核对退款页在窄屏上的重复提交。请逐项列出结果，并回传是否可以发布。",output:report};
  const x={...reply,id:"x",reply_to:"a",body:a.output,output:"A16 暂缓发布。"};
  const y={...reply,id:"y",reply_to:"b",body:report,output:decision};
  const records=[a,b,x,y],requests=[],errors=[];
  const rows=Array.from({length:20},(_,i)=>({...task,id:"f"+i,body:"并行复核 "+i}));
  rows[4]=y;
  rows[16]=b;
  rows[17]=x; // The adjacent reply is for an older task by the same pair.
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket(/.*/,()=>errors.push("unexpected terminal"));
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(["index.html","style.css","app.js","api.js","terminal.js","sessions.js","network.js","collaboration.js"].includes(file))
      return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
    if(file!=="api")return route.fulfill({status:204});
    const {action,id,flow}=req.postDataJSON();
    requests.push({action,id});
    if(action==="state")return route.fulfill({json:{
      cwd:"/mock",shared:"/mock/shared",agents:[],timers:[],rule_editor:true,
      flow:flow?rows.slice(0,20).map(r=>({...r,ts:1,preview:r.body.slice(0,90)})):undefined
    }});
    const m=records.find(r=>r.id===id);
    if(action!=="status"||!m){
      errors.push(action+" "+id);
      return route.fulfill({status:400,json:{error:"未知操作",code:"invalid_request"}});
    }
    return route.fulfill({json:{...m,replies:records.filter(r=>r.reply_to===id).map(r=>r.id)}});
  });
  await page.goto("http://trace.test/#flow");
  const row=id=>page.locator('.flowRow[data-result="'+id+'"]');
  await row("b").waitFor();
  t.after(()=>assert.deepEqual(errors,[]));
  return {page,row,records,rows,requests,a,b,x,y};
}

for(const width of [1440,360])test(width+"px 双向核对同一笔委托，返回最初点击的行",async t=>{
  const {page,row,rows,x}=await fixture(t,width);
  const list=page.locator("#sharedList"),detail=page.locator(".ruleDetail");
  await list.hover();
  await page.mouse.wheel(0,width===360?1190:1120);
  await page.waitForFunction(()=>document.querySelector("#sharedList").scrollTop>900);
  const position=async()=>row("b").evaluate(el=>el.getBoundingClientRect().top-el.parentElement.getBoundingClientRect().top);
  const before=await position();
  await row("b").click();
  async function check(){
    await page.getByText(decision,{exact:true}).waitFor();
    const text=await detail.innerText();
    assert.match(text,/统筹\s*→\s*QA复核/);
    assert.match(text,/A17 核对退款页/);
    assert.match(text,/未出现重复退款/);
    assert.match(text,/统筹 处理回信 · 已完成/);
    assert.doesNotMatch(text,/A16|暂缓发布|验收通过/);
    assert.equal(await detail.evaluate(el=>el.scrollTop===0&&el.scrollHeight<=el.clientHeight+1&&el.scrollWidth<=el.clientWidth),true);
    assert.equal(await detail.locator("summary").count(),1);
  }
  await check();
  await detail.locator("summary").press("Enter");
  assert.equal(await page.locator("#resultOutput").innerText(),report);
  assert.equal(await detail.locator("img").count(),0);
  await page.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().id==="y");
  assert.equal(await detail.locator("details[open]").count(),1);
  await detail.locator("summary").click();
  await detail.locator("button").click();
  await page.getByText("原委托 · 已完成",{exact:false}).waitFor();
  await check();
  rows.unshift({...x,id:"new"});
  await page.locator("#backRules").click();
  await row("new").waitFor();
  assert.ok(Math.abs(await position()-before)<2);
  assert.ok(await row("b").evaluate(el=>el===document.activeElement));
  // Direct entry via a reply. Its origin has left the recent window.
  rows.splice(rows.findIndex(m=>m.id==="b"),1);
  await row("b").waitFor({state:"detached"});
  await row("y").click();
  await check();
  rows.splice(rows.findIndex(m=>m.id==="y"),1);
  await page.locator("#backRules").click();
  await page.getByText("原消息已不在最近记录中").waitFor();
  await row("x").waitFor();
  await row("x").click();
  await page.getByText("A16 核对退款页",{exact:true}).waitFor();
  assert.match(await detail.innerText(),/A16 暂缓发布/);
  assert.doesNotMatch(await detail.innerText(),/A17/);
});

test("无回信、提前回信和多封回信独立更新，只查直接关联",async t=>{
  const {page,row,records,rows,requests,b,y}=await fixture(t);
  rows.splice(4,1);
  Object.assign(b,{state:"running",output:""});
  y.reply_to=null;
  await row("b").click();
  await page.getByText("暂无回信",{exact:true}).waitFor();
  Object.assign(y,{reply_to:"b",state:"queued",body:"先报进度",output:""});
  const second={...y,id:"z",state:"cancelled",body:"撤回的说明"};
  records.push(second);
  const links=page.locator("#resultReplies section");
  await links.nth(1).getByText("统筹 处理回信 · 已取消").waitFor();
  assert.match(await page.locator("#resultMain").innerText(),/执行 · 运行中/);
  assert.match(await links.first().innerText(),/先报进度[\s\S]*排队中[\s\S]*暂无最终答复/);
  Object.assign(y,{state:"completed",output:"先等复核结束"});
  await links.first().getByText("先等复核结束").waitFor();
  assert.doesNotMatch(await links.nth(1).innerText(),/先等复核结束/);
  assert.match(await links.nth(1).innerText(),/撤回的说明/);
  Object.assign(b,{state:"completed",output:report});
  await page.locator("#resultMain summary").waitFor();
  const seen=new Set();
  for(const r of requests){
    if(r.action==="state")seen.clear();
    else {
      assert.ok(r.action==="status"&&["b","y","z"].includes(r.id)&&!seen.has(r.id));
      seen.add(r.id);
    }
  }
});

test("关联断线与 503 后自动恢复，晚到的结果不能覆盖另一笔委托",async t=>{
  const {page,row}=await fixture(t);
  let fail="offline",delayed;
  await page.route("**/api",route=>{
    const {id}=route.request().postDataJSON();
    if(id==="y"&&fail==="offline")return route.abort();
    if(id==="b"&&fail==="503")return route.fulfill({status:503,json:{code:"internal_error",error:"模拟故障 <img>"}});
    if(id==="y"&&fail==="delay"&&!delayed){delayed=route;return}
    return route.fallback();
  });
  await row("b").click();
  await page.locator("#resultReplies button").filter({hasText:"查询失败"}).waitFor();
  fail="503";
  await page.getByText("回信查询失败 · 模拟故障 <img>").waitFor();
  assert.match(await page.locator("#resultMain").innerText(),/未出现重复退款/);
  fail="";
  await page.getByText(decision).waitFor();
  assert.equal(await page.locator("#resultFailure").textContent(),"");
  fail="delay";
  await page.waitForRequest(r=>r.url().endsWith("/api")&&r.postDataJSON().id==="y");
  await page.locator("#backRules").click();
  await row("x").click();
  await page.getByText("A16 核对退款页",{exact:true}).waitFor();
  await delayed.fulfill({json:{id:"y",reply_to:"b",name:"统筹",state:"completed",output:"过期回复"}});
  await page.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().id==="a");
  const text=await page.locator(".ruleDetail").innerText();
  assert.match(text,/A16 暂缓发布/);
  assert.doesNotMatch(text,/过期回复|A17/);
});

test("同一对人同一正文，关联不一致时不得显示另一笔处理结果",async t=>{
  const {page,row,x,y}=await fixture(t);
  await page.route("**/api",route=>{
    if(route.request().postDataJSON().id!==y.id)return route.fallback();
    return route.fulfill({json:{...x,id:y.id,body:y.body}});
  });
  await row("b").click();
  await page.locator("#resultReplies button").filter({hasText:"关联已变化"}).waitFor();
  assert.doesNotMatch(await page.locator(".ruleDetail").innerText(),/暂缓发布/);
});

test("连续打开不同委托时，先发后到的详情不能替换当前选择",async t=>{
  const {page,row,a}=await fixture(t);
  let delayed;
  await page.route("**/api",route=>{
    if(route.request().postDataJSON().id==="x"){delayed=route;return}
    return route.fallback();
  });
  await row("x").click();
  await row("b").click();
  await page.getByText(decision).waitFor();
  await delayed.fulfill({json:{...a,id:"x"}});
  await page.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().id==="y");
  assert.doesNotMatch(await page.locator(".ruleDetail").innerText(),/A16/);
});
