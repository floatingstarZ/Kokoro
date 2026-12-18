// NODE_PATH=$HOME/node_modules node --test tests/network/network_trace_checks.cjs
// Real map, intercepted traffic. No Space, terminal or model.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function fixture(t,width=360,height=740,withIds=false){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width,height},timezoneId:"Asia/Shanghai",reducedMotion:"reduce"});
  page.setDefaultTimeout(4500);
  const ts=Date.parse("2026-10-18T09:20:01+08:00")/1000;
  const task={sender:"统筹",sender_sid:"lead",name:"校验",target_sid:"qa",state:"completed",
    return_result:1,reply_to:null,ts,started:ts+1,body:"复核重复编号",output:"发现重号 17"};
  const reply={sender:"校验",sender_sid:"qa",name:"统筹",target_sid:"lead",state:"completed",
    return_result:0,ts:ts+4,started:ts+5,body:task.output};
  // Same names, second, text, ID prefix AND suffix. Only the IDs establish provenance.
  const a={...task,id:"1234567890abcdef0012345678abcdef"};
  const b={...task,id:"1234567890abcdef1112345678abcdef",turn:"turn-b"};
  const x={...reply,id:"reply-a",reply_to:a.id,output:"甲单暂缓"};
  const y={...reply,id:"reply-b",reply_to:b.id,output:"乙单待抽检"};
  const z={...reply,id:"reply-c",reply_to:b.id,body:"补充说明",state:"cancelled",started:null,output:""};
  const records=[a,b,x,y,z],ids=[],errors=[];
  const state={verified:0,agents:[{name:"统筹",sid:"lead",state:"idle"},{name:"校验",sid:"qa",state:"idle",owner_sid:"lead"}],
    feed:[z,x,y,b,a],answers:new Map()};
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket(/.*/,ws=>{errors.push("terminal");ws.close()});
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(["index.html","style.css","app.js","api.js","sessions.js","network.js","collaboration.js","terminal.js"].includes(file))
      return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
    if(file!=="api")return route.fulfill({status:204});
    const q=req.postDataJSON();
    if(q.action==="state"&&q.panel==="network"&&q.flow&&!q.sid){
      const flow=state.feed.map(({id,sender,name,state,ts,reply_to,return_result,body,sender_sid,target_sid})=>({
        id,sender,name,state,ts,reply_to,return_result,preview:body?.slice(0,90),...(withIds?{sender_sid,target_sid}:{})
      }));
      return route.fulfill({json:{cwd:"/mock",network:true,agents:state.agents,timers:[],flow}});
    }
    if(q.action==="team"&&q.sid==="lead"){
      state.verified++;
      return route.fulfill({json:{members:state.agents,messages:records.map(({id,sender_sid,target_sid})=>({id,sender_sid,target_sid}))}});
    }
    if(q.action!=="status"){errors.push(q.action);return route.abort()}
    ids.push(q.id);
    const item=records.find(m=>m.id===q.id);
    if(!item)return route.fulfill({status:400,json:{error:"记录缺失"}});
    const json={...item,replies:records.filter(m=>m.reply_to===q.id).map(m=>m.id)};
    return state.answers.has(q.id)?state.answers.get(q.id)(route,json):route.fulfill({json});
  });
  await page.goto("http://network-trace.test/#network");
  const row=m=>page.locator('#traffic [data-result="'+m.id+'"]');
  await row(a).waitFor();
  const panel=page.locator("#network #netTrace");
  const open=async m=>{
    await row(m).click();
    assert.equal(await page.locator("#dialog[open]").count(),0);
    await panel.waitFor();
  };
  const shown=value=>panel.getByText(value).first().waitFor();
  const refresh=()=>page.evaluate(()=>refresh());
  const back=()=>panel.getByRole("button",{name:/返回/}).click();
  t.after(()=>assert.deepEqual(errors,[]));
  return {page,state,records,a,b,x,y,z,ids,row,panel,open,shown,refresh,back};
}

for(const [width,height] of [[1440,900],[360,740]])test(width+"px 双向追踪，保留视野和列表锚点，不随快照重复查询",async t=>{
  const {page,state,a,b,x,y,z,ids,row,panel,open,shown,refresh,back}=await fixture(t,width,height);
  assert.notEqual(await row(a).innerText(),await row(b).innerText());
  await page.locator("#starSearch").fill("统筹");
  await page.locator("#starSearch").press("Enter");
  await page.locator("#focusTeam").click();
  await page.locator("#verifyMail").click();
  await row(b).waitFor();
  assert.equal(state.verified,1);
  await page.locator("#zoomIn").click();
  state.feed.push(...Array.from({length:10},(_,i)=>({...a,id:"tail-"+i})));
  await refresh();
  assert.deepEqual(ids,[]);
  await row(b).evaluate(n=>n.scrollIntoView({block:"center"}));
  const pos=()=>row(b).evaluate(n=>n.getBoundingClientRect().top);
  const original=await pos();
  async function check(){
    await shown(y.output);await shown(z.body);
    const text=await panel.innerText();
    for(const value of [b.id,b.body,b.output,y.id,z.id,"执行","负责人处理","已取消","09:20:01","09:20:02","09:20:05","09:20:06"])
      assert.ok(text.includes(value),value);
    assert(!text.includes(a.id)&&!text.includes(x.output));
    assert.doesNotMatch(text,/已验收|验收通过/);
    assert(await panel.locator("#traceSteps").evaluate(n=>n.scrollWidth<=n.clientWidth));
  }
  await open(b);
  await check();
  const proof=panel.locator(".traceProof").first();
  await proof.locator("summary").press("Enter");
  assert.match(await proof.innerText(),/turn-b[\s\S]*lead[\s\S]*qa/);
  state.feed.unshift({...a,id:"new"});
  await refresh();await refresh();
  assert.deepEqual(ids.slice().sort(),[b.id,y.id,z.id].sort());
  assert(await proof.evaluate(n=>n.open));
  await back();
  assert(Math.abs(await pos()-original)<2);
  assert(await row(b).evaluate(n=>n===document.activeElement));
  assert.equal(await page.locator("#mapTitle").innerText(),"团队 · 统筹");
  assert.equal(await page.locator("#fit").innerText(),"125%");
  state.feed=[y,x,a];
  await refresh();await open(y);await check();
  assert.deepEqual(ids.slice(3).sort(),[b.id,y.id,z.id].sort());
  await page.keyboard.press("Escape");
  await panel.waitFor({state:"hidden"});
});

test("无回信、未要求自动回传、执行中、失败、取消和缺失清单分别说明",async t=>{
  const {state,a,x,ids,open,shown,panel,back,refresh}=await fixture(t);
  x.reply_to=null;state.feed=[a];
  for(const [phase,auto,expect] of [["completed",1,/未见回信.*未知/],["completed",0,/未要求自动回传/],
      ["running",1,/等待回信/],["cancelled",1,/已取消/],["failed",1,/失败原因未知/],["interrupted",1,/已中断/]]){
    Object.assign(a,{state:phase,return_result:auto,output:"",started:null});
    await refresh();await open(a);await shown(expect);
    if(phase==="cancelled"||!auto)assert.doesNotMatch(await panel.innerText(),/等待回信/);
    await back();
  }
  state.answers.set(a.id,(r,m)=>r.fulfill({json:{...m,ts:null,started:"bad",replies:undefined}}));
  await open(a);await shown(/总数未知/);
  assert.doesNotMatch(await panel.innerText(),/1970|Invalid Date|NaN|暂无回信/);
  assert(ids.every(id=>id===a.id));
});

test("单封失败、错单、身份冲突不影响其他回信，手动刷新可恢复",async t=>{
  const {state,a,b,x,y,z,open,shown,panel,refresh,ids}=await fixture(t);
  state.answers.set(b.id,(r,m)=>r.fulfill({json:{...m,replies:[y.id,z.id,y.id]}}));
  state.answers.set(y.id,r=>r.fulfill({status:503,json:{error:"故障 <img>"}}));
  await open(b);await shown(/故障/);await shown(z.body);await refresh();
  assert.equal(await panel.locator("img").count(),0);
  assert.equal(ids.length,3);
  for(const fields of [{reply_to:a.id},{target_sid:"new-lead"},{id:x.id}]){
    state.answers.set(y.id,(r,m)=>r.fulfill({json:{...m,...fields,output:x.output}}));
    await panel.getByText("刷新").click();await shown(/不一致/);await shown(z.body);
    assert(!(await panel.textContent()).includes(x.output));
  }
  state.answers.clear();
  await panel.getByText("刷新").click();await shown(y.output);
});

test("缺失原单仍保留已核实的回信，巡检不读取上游输入",async t=>{
  const {page,state,x,y,ids,open,shown,panel,back,refresh}=await fixture(t);
  y.reply_to="gone";state.feed=[y];
  await refresh();await open(y);await shown("原单未知");await shown(y.output);
  assert.match(await panel.innerText(),/gone[\s\S]*原单未知/);
  assert.deepEqual(ids,[y.id,"gone"]);
  await back();
  state.agents[1].patrol_sid="lead";
  x.reply_to="private";state.feed=[x];
  await refresh();await open(x);await shown(x.output);
  assert.equal(ids.includes("private"),false);
  assert.equal(new URL(page.url()).hash,"#network");
});

test("旧回信迟到不能污染改选，身份更新后相同名称也不能恢复旧详情",async t=>{
  const {page,state,a,b,x,y,open,shown,panel,refresh}=await fixture(t);
  for(const change of ["search","identity"]){
    let delayed;
    state.answers.set(x.id,(route,m)=>{delayed={route,m}});
    const sent=page.waitForRequest(r=>r.url().endsWith("/api")&&r.postDataJSON().id===x.id);
    await open(a);await sent;
    if(change==="search"){
      await page.locator("#starSearch").fill("校验");
      await page.locator("#starSearch").press("Enter");
      await page.locator("#allMail").click();
      // A focused list has only verified routes. Return to pending global rows.
      assert.equal(await page.locator('#traffic [data-result="'+b.id+'"]').count(),0);
      await page.locator("#verifyMail").click();
      await open(b);await shown(y.output);
    }else{
      state.agents[1].sid="new-qa";
      await refresh();
      await panel.waitFor({state:"hidden"});
    }
    const done=page.waitForResponse(r=>r.request()===delayed.route.request());
    await delayed.route.fulfill({json:{...delayed.m,output:"过期结果"}});
    await (await done).finished();await refresh();
    assert(!(await panel.textContent()).includes("过期结果"));
    if(change==="search"){
      await shown(y.output);
      await page.locator("#showAll").click();
    }
    assert.equal(await panel.isVisible(),false);
  }
});

test("清单缺失只取可核实的直接回信，清单冲突不声称无回信",async t=>{
  const {state,b,x,y,z,ids,open,shown,panel}=await fixture(t,568,320);
  state.answers.set(b.id,(r,m)=>r.fulfill({json:{...m,replies:undefined}}));
  await open(b);await shown("总数未知");await shown(y.output);await shown(z.body);
  assert.deepEqual(ids.slice().sort(),[b.id,y.id,z.id].sort());
  assert.equal(await panel.locator("#traceSteps").evaluate(n=>n.scrollWidth<=n.clientWidth),true);
  state.answers.set(b.id,(r,m)=>r.fulfill({json:{...m,replies:[]}}));
  await panel.getByText("刷新").click();await shown("总数未知");
  assert.doesNotMatch(await panel.innerText(),/暂无回信|未见回信/);
  assert(!ids.includes(x.id));
});

test("嵌套回信只沿明确的上游 ID 回溯，异常循环停止",async t=>{
  const {state,a,b,y,z,ids,records,open,shown,panel,back,refresh}=await fixture(t);
  const nested={...a,id:"nested",return_result:0,reply_to:y.id,body:"再核一处",output:"补充结果"};
  records.push(nested);
  state.feed=[nested];
  await refresh();await open(nested);
  await shown("接收方处理");await shown(z.body);await shown(b.body);
  assert.deepEqual(ids,[nested.id,y.id,b.id,z.id]);
  assert.equal(await panel.locator(".traceRecord").count(),4);
  await back();
  y.reply_to=nested.id;
  await open(nested);await shown("原单关联异常");
  assert.deepEqual(ids.slice(4),[nested.id,y.id]);
});

test("首查尚无 SID 时同名换人，旧失败失效，重选仅显示原登记身份",async t=>{
  const {page,state,a,x,ids,open,shown,panel,refresh}=await fixture(t);
  let delayed;
  state.answers.set(a.id,route=>{delayed=route});
  const sent=page.waitForRequest(r=>r.url().endsWith("/api")&&r.postDataJSON().id===a.id);
  await open(a);await sent;
  state.agents[1].sid="new-qa";
  await refresh();
  const done=page.waitForResponse(r=>r.request()===delayed.request());
  await delayed.fulfill({status:503,json:{error:"旧身份查询失败"}});
  await (await done).finished();await refresh();
  assert.equal(await panel.isVisible(),false);
  assert(!(await panel.textContent()).includes("旧身份查询失败"));
  state.answers.clear();
  await open(a);await shown(x.output);
  assert.match(await panel.textContent(),/收件方 SID qa/);
  assert.equal(await page.locator('#orbits .traced[data-star="new-qa"]').count(),0);
  assert.deepEqual(ids,[a.id,a.id,x.id]);
});

test("旧摘要不按名称连线，查看单笔才核实身份，团队核实仍能使用",async t=>{
  const {page,state,a,b,x,y,z,row,open,shown,back,ids,refresh}=await fixture(t);
  assert.equal(await row(b).getAttribute("data-to"),null);
  assert.equal(await page.locator("#orbits .signal").count(),0);
  assert.equal(state.verified,0);
  await open(b);await shown(y.output);await shown(z.body);
  await refresh();await back();
  assert.equal(await row(b).getAttribute("data-to"),"qa");
  assert.deepEqual(ids.slice().sort(),[b.id,y.id,z.id].sort());
  const saved=await page.evaluate(()=>JSON.parse(sessionStorage.getItem("atlas:/mock")));
  assert.deepEqual(saved.checked[b.id],["lead","qa"]);
  assert.deepEqual(saved.checked[y.id],["qa","lead"]);
  assert.deepEqual(saved.checked[z.id],["qa","lead"]);
  assert(!saved.checked[a.id]&&!saved.checked[x.id]);
  assert.deepEqual(Object.keys(saved).sort(),["checked","kind","star","team"]);
  assert(!JSON.stringify(saved).includes(y.output));
  await page.reload();await row(b).waitFor();
  assert.equal(await row(b).getAttribute("data-to"),"qa");
  assert.equal(await page.locator("#netTrace").isVisible(),false);
  assert.equal(ids.length,3);
  await page.locator("#starSearch").fill("统筹");
  await page.locator("#starSearch").press("Enter");
  await page.locator("#focusTeam").click();
  await row(b).waitFor();
  assert.equal(state.verified,0);
  await row(y).waitFor();
  assert.equal(await row(x).count(),0);
  await page.locator("#verifyMail").click();
  await row(x).waitFor();
  assert.equal(state.verified,1);
  assert.equal(ids.length,3);
});

test("新版摘要按 SID 直接打开，丢失端点退回待核实，手动查询才补齐",async t=>{
  const {page,state,b,y,z,panel,row,open,shown,refresh,ids}=await fixture(t,360,740,true);
  const checked=()=>page.evaluate(()=>JSON.parse(sessionStorage.getItem("atlas:/mock"))?.checked||{});
  const verify=page.locator("#verifyMail");
  await page.locator("#starSearch").fill("lead");
  await page.locator("#starSearch").press("Enter");
  await page.locator("#focusTeam").click();
  assert.equal(await verify.isVisible(),false);
  assert.equal(await row(b).getAttribute("data-to"),"qa");
  assert.deepEqual(ids,[]);
  await open(b);await shown(y.output);await shown(z.body);
  await refresh();
  assert.deepEqual(await checked(),{});
  state.feed=state.feed.map(m=>m.id===b.id?{...m,target_sid:null}:m);
  await refresh();
  await panel.waitFor({state:"hidden"});
  assert.equal(await row(b).count(),0);
  assert.equal(await verify.innerText(),"查看全图待核实消息");
  await verify.click();
  assert.equal(await row(b).getAttribute("data-to"),null);
  assert.deepEqual(ids,[b.id,y.id,z.id]);
  await open(b);await shown(y.output);await shown(z.body);await refresh();
  assert.deepEqual(await checked(),{[b.id]:["lead","qa"]});
  assert.equal(await row(b).getAttribute("data-to"),"qa");
  assert.deepEqual(ids,[b.id,y.id,z.id,b.id,y.id,z.id]);
  assert.equal(state.verified,0);
});

test("摘要 SID 冲突时旧查询不得恢复身份、重开任务或继续查回信",async t=>{
  const {page,state,b,row,open,panel,refresh,ids}=await fixture(t,1440,900,true);
  const held=new Promise(resolve=>state.answers.set(b.id,(route,m)=>resolve({route,m})));
  await open(b);
  const {route,m}=await held;
  state.feed=state.feed.map(item=>item.id===b.id?{...item,target_sid:"other"}:item);
  await refresh();await panel.waitFor({state:"hidden"});
  const done=page.waitForResponse(r=>r.request()===route.request());
  await route.fulfill({json:m});await (await done).finished();await refresh();
  assert.equal(await panel.isVisible(),false);
  assert.match(await row(b).innerText(),/身份冲突/);
  assert.equal(await row(b).getAttribute("data-from"),null);
  assert.equal(await page.evaluate(id=>JSON.parse(sessionStorage.getItem("atlas:/mock")).checked[id],b.id),null);
  assert.deepEqual(ids,[b.id]);
});

test("仅手动重查且唯一摘要的双方 SID 完整一致才解除冲突",async t=>{
  const {page,state,b,y,z,panel,ids,open,shown,row,refresh}=await fixture(t,360,740,true);
  const proof=()=>page.evaluate(id=>JSON.parse(sessionStorage.getItem("atlas:/mock"))?.checked?.[id],b.id);
  const recheck=()=>panel.getByRole("button",{name:"手动刷新"}).click();
  const intact=state.feed;
  const rejected=async()=>{
    await shown("消息身份冲突");
    assert.equal(await proof(),null);
    assert.equal(await row(b).getAttribute("data-from"),null);
    assert(!((await panel.textContent()).includes(b.output)));
    assert(ids.every(id=>id===b.id));
  };
  state.answers.set(b.id,(r,m)=>r.fulfill({json:{...m,target_sid:"other"}}));
  await open(b);await rejected();
  state.answers.clear();
  await refresh();await refresh();
  assert.deepEqual(ids,[b.id]);
  for(const patch of [{sender_sid:null},{target_sid:null},{sender_sid:" lead"},{target_sid:"elsewhere"}]){
    state.feed=intact.map(m=>m.id===b.id?{...m,...patch}:m);
    await refresh();await recheck();await rejected();
  }
  state.feed=[...intact,b];
  await refresh();await recheck();await rejected();
  state.feed=intact;
  await refresh();await rejected();
  await recheck();await shown(y.output);await shown(z.body);
  assert.equal(await row(b).getAttribute("data-to"),"qa");
  assert.equal(await proof(),undefined);
  assert.deepEqual(ids,[...Array(7).fill(b.id),y.id,z.id]);
});

test("自动跟读回信不能解除其冲突，点开该回信才可重查",async t=>{
  const {state,b,y,z,open,shown,row,back,panel,ids}=await fixture(t,1440,900,true);
  state.answers.set(y.id,(r,m)=>r.fulfill({json:{...m,sender_sid:"other"}}));
  await open(y);await shown("消息身份冲突");await back();
  state.answers.clear();
  await open(b);await shown("回信查询失败 · 消息身份冲突");await shown(z.body);
  assert(!(await panel.textContent()).includes(y.output));
  await back();
  assert.match(await row(y).innerText(),/身份冲突/);
  await open(y);await shown(y.output);await shown(z.body);
  assert.equal(await row(y).getAttribute("data-from"),"qa");
  assert.deepEqual(ids,[y.id,b.id,y.id,z.id,y.id,b.id,z.id]);
});

test("重查途中摘要变化或退出，迟到的匹配响应都不恢复冲突连线",async t=>{
  const {page,state,b,row,open,shown,ids,refresh,back,panel}=await fixture(t,360,740,true);
  state.answers.set(b.id,(r,m)=>r.fulfill({json:{...m,target_sid:"other"}}));
  await open(b);await shown("消息身份冲突");await back();
  const original=state.feed;
  for(const action of ["changed","closed"]){
    const held=new Promise(resolve=>state.answers.set(b.id,(route,m)=>resolve({route,m})));
    await open(b);
    const {route,m}=await held;
    if(action==="closed")await back();
    else state.feed=original.map(item=>item.id===b.id?{...item,target_sid:"other"}:item);
    await refresh();
    const done=page.waitForResponse(r=>r.request()===route.request());
    await route.fulfill({json:m});await (await done).finished();
    if(action==="changed"){await shown("消息身份冲突");await back()}
    state.feed=original;
    await refresh();
    assert.equal(await panel.isVisible(),false);
    assert.match(await row(b).innerText(),/身份冲突/);
  }
  assert.deepEqual(ids,[b.id,b.id,b.id]);
});

test("摘要变更只提示，手动刷新后区分回信排队、处理开始和处理失败",async t=>{
  const {state,b,y,z,ids,panel,row,open,shown,refresh}=await fixture(t,360,740,true);
  const update=panel.locator("#traceUpdate");
  const retry=()=>panel.getByRole("button",{name:"手动刷新"}).click();
  const receipt=panel.locator('[data-message="reply-b"]');
  const execution=b.output;
  y.reply_to=z.reply_to=null;
  Object.assign(b,{state:"running",output:""});
  state.feed=[b];
  await refresh();
  assert.match(await row(b).innerText(),/追踪/);
  await open(b);await shown("等待回信");
  assert(await update.isHidden());
  Object.assign(b,{state:"completed",output:execution});
  Object.assign(y,{reply_to:b.id,state:"queued",started:null,output:""});
  state.feed=[y,b];
  await refresh();await refresh();
  await update.waitFor();
  assert.match(await update.innerText(),/已变化.*刷新/);
  assert.deepEqual(ids,[b.id]);
  assert.equal(await receipt.count(),0);
  await retry();await receipt.waitFor();
  assert.match(await receipt.innerText(),/入队 .*09:20:05[\s\S]*负责人处理[\s\S]*排队中[\s\S]*开始 未知[\s\S]*等待开始/);
  assert(await update.isHidden());
  Object.assign(y,{state:"running",started:y.ts+1});
  await refresh();await update.waitFor();
  assert.equal(ids.length,3);
  await retry();await receipt.waitFor();
  assert.match(await receipt.innerText(),/运行中[\s\S]*开始 .*09:20:06[\s\S]*等待结果/);
  Object.assign(y,{state:"failed",output:"处理失败，缺少校验表"});
  await refresh();await update.waitFor();
  await retry();await shown(y.output);
  assert.match(await receipt.innerText(),/负责人处理[\s\S]*失败/);
  assert.doesNotMatch(await receipt.innerText(),/已验收|验收通过|等待结果/);
  assert.deepEqual(ids,[b.id,b.id,y.id,b.id,y.id,b.id,y.id]);
});

test("缺 SID 不认定处理人，原单离开近期窗口后仍按 ID 反查",async t=>{
  const {state,b,x,y,z,panel,ids,open,shown,refresh}=await fixture(t);
  state.feed=[y,x];
  state.answers.set(y.id,(r,m)=>r.fulfill({json:{...m,target_sid:null}}));
  await refresh();await open(y);await shown(y.output);await shown(z.body);
  await shown("原单不在近期列表");
  const chosen=panel.locator('[data-message="reply-b"]');
  assert.match(await chosen.innerText(),/身份未核实[\s\S]*接收方处理/);
  assert.doesNotMatch(await chosen.innerText(),/负责人处理/);
  await chosen.locator(".traceProof summary").click();
  assert.match(await chosen.innerText(),/收件方 SID 未知/);
  assert.match(await panel.locator('[data-message="reply-c"]').innerText(),/负责人处理/);
  assert.deepEqual(ids,[y.id,b.id,z.id]);
});

test("详情缺失的一端仍核对摘要 SID，取消后不高亮同方向其他任务的边",async t=>{
  const {page,state,b,y,z,open,shown,refresh,panel}=await fixture(t,360,740,true);
  // A new ID avoids an earlier summary pinning the other endpoint.
  y.id="partial-reply";
  state.feed=state.feed.map(m=>m.id===y.id?{...m,sender_sid:"another"}:m);
  state.answers.set(y.id,(r,m)=>r.fulfill({json:{...m,sender_sid:null}}));
  await refresh();await open(b);await shown(z.body);await shown("回信关联不一致");
  assert(!(await panel.textContent()).includes(y.output));
  assert.equal(await page.locator("#orbits path.signal.traced").count(),1);
  state.answers.set(b.id,(r,m)=>r.fulfill({json:{...m,state:"cancelled",output:""}}));
  await panel.getByRole("button",{name:"手动刷新"}).click();
  await panel.locator('[data-message="'+b.id+'"] [data-state="cancelled"]').waitFor();
  assert.equal(await page.locator("#orbits path.signal.traced").count(),0);
});

test("查询途中改挂原单或显示后回信 SID 变化，只移除失效的回信",async t=>{
  const {page,state,a,b,y,z,ids,panel,open,shown,refresh}=await fixture(t,360,740,true);
  const held=new Promise(resolve=>state.answers.set(y.id,(route,m)=>resolve({route,m})));
  const original=state.feed;
  await open(b);
  const {route,m}=await held;
  await shown(z.body);
  state.feed=original.map(r=>r.id===y.id?{...r,reply_to:a.id}:r);
  await refresh();await shown("回信关联已变化");
  const done=page.waitForResponse(r=>r.request()===route.request());
  await route.fulfill({json:m});await (await done).finished();
  state.feed=original;
  await refresh();
  assert(!(await panel.textContent()).includes(y.output));
  await shown(z.body);await shown(b.id);
  state.answers.clear();
  await panel.getByRole("button",{name:"手动刷新"}).click();
  await shown(y.output);await shown(z.body);
  state.feed=original.map(r=>r.id===y.id?{...r,target_sid:"another"}:r);
  await refresh();await shown("消息身份冲突");
  assert(!(await panel.textContent()).includes(y.output));
  await shown(z.body);await shown(b.id);
  assert.deepEqual(ids,[b.id,y.id,z.id,b.id,y.id,z.id]);
});

test("逆向追踪时原单身份变动，仅保留所选回信的独立证据",async t=>{
  const {state,b,y,z,ids,panel,open,shown,refresh}=await fixture(t,1440,900,true);
  await open(y);await shown(z.body);
  state.feed=state.feed.map(r=>r.id===b.id?{...r,sender_sid:"another"}:r);
  await refresh();await shown("原单关联或身份已变化");await shown(y.output);
  const text=await panel.innerText();
  assert(!text.includes(b.body)&&!text.includes(z.body));
  assert.match(text,/接收方处理/);
  assert.doesNotMatch(text,/负责人处理/);
  assert.deepEqual(ids,[y.id,b.id,z.id]);
});

test("同 ID 手动刷新后旧失败不覆盖结果，旧请求也不派生查询",async t=>{
  const {page,state,b,y,z,panel,open,shown,refresh,ids}=await fixture(t,1440,900,true);
  const held=new Promise(resolve=>state.answers.set(b.id,route=>resolve(route)));
  await open(b);
  const first=await held;
  state.answers.clear();
  await panel.getByRole("button",{name:"手动刷新"}).click();
  await shown(y.output);await shown(z.body);
  const done=page.waitForResponse(r=>r.request()===first.request());
  await first.fulfill({status:503,json:{error:"前次失败"}});await (await done).finished();
  await refresh();
  assert(!((await panel.textContent()).includes("前次失败")));
  await shown(y.output);
  assert.deepEqual(ids,[b.id,b.id,y.id,z.id]);
});

for(const reverse of [false,true])test((reverse?"反查原单":"跟读回信")+"时同 ID 的 SID 冲突立即撤边，显式重查才恢复",async t=>{
  const {page,state,a,x,row,ids,panel,open,shown,back,refresh}=await fixture(t,360,740,true);
  state.feed=[x,a];
  await refresh();
  const [entry,related,key]=reverse?[x,a,"target_sid"]:[a,x,"sender_sid"];
  const route=m=>'[data-from="'+m.sender_sid+'"][data-to="'+m.target_sid+'"]';
  const path=m=>page.locator("#orbits path.signal"+route(m));
  const check=async()=>{
    assert.equal(await path(related).count(),0);
    assert.equal(await path(entry).count(),1);
    assert.match(await row(related).textContent(),/身份冲突/);
    assert.equal(await row(related).getAttribute("data-from"),null);
    assert.equal(await row(related).getAttribute("data-to"),null);
  };
  assert.equal(await path(related).count(),1);
  state.answers.set(related.id,(r,m)=>r.fulfill({json:{...m,[key]:"other"}}));
  await open(entry);await shown("回信关联不一致");
  assert.deepEqual(ids,[entry.id,related.id]);
  assert.deepEqual(await panel.locator("[data-message]").evaluateAll(nodes=>nodes.map(n=>n.dataset.message)),[entry.id]);
  await check();await back();
  state.answers.clear();
  await refresh();await check();
  await page.locator("#relationTab").click();
  assert.equal(await page.locator(".relationRow[data-kind=signal]"+route(related)).count(),0);
  await page.locator("#allMail").click();
  await open(entry);await shown("消息身份冲突");await check();await back();
  await open(related);await shown(x.output);await shown(a.body);
  assert.equal(await path(related).count(),1);
  assert.equal(await row(related).getAttribute("data-to"),related.target_sid);
});

test("错 ID、仅关联矛盾、缺 SID 和过期结果不撤销已核实的消息边",async t=>{
  const {page,state,a,b,x,row,panel,open,shown,back,refresh}=await fixture(t,1440,900,true);
  state.feed=[x,a];
  await refresh();
  const intact=async()=>{
    assert.equal(await row(x).getAttribute("data-from"),"qa");
    assert.equal(await page.locator("#orbits path.signal").count(),2);
  };
  for(const [fields,notice] of [[{id:"other",sender_sid:"other"},"消息 ID 不一致"],
    [{reply_to:b.id,sender_sid:"other"},"消息关联不一致"],[{sender_sid:null},"双方身份未核实"]]){
    state.answers.set(x.id,(r,m)=>r.fulfill({json:{...m,...fields}}));
    await open(a);await shown(notice);await back();await intact();
  }
  state.answers.clear();
  for(const replies of [[],undefined,["other"]]){
    state.answers.set(a.id,(r,m)=>r.fulfill({json:{...m,replies,target_sid:"other"}}));
    await open(x);await shown("回信关联不一致");await back();await intact();
    assert.equal(await row(a).getAttribute("data-to"),"qa");
  }
  state.answers.clear();
  const held=new Promise(resolve=>state.answers.set(x.id,(route,m)=>resolve({route,m})));
  await open(a);
  const {route,m}=await held;
  state.answers.clear();
  await panel.getByRole("button",{name:"手动刷新"}).click();await shown(x.output);
  const done=page.waitForResponse(r=>r.request()===route.request());
  await route.fulfill({json:{...m,sender_sid:"other"}});await (await done).finished();
  await refresh();await shown(x.output);await intact();await back();
  // The two messages disagree about the handoff, but each matches its own summary.
  state.agents.push({name:"旁组",sid:"other",state:"idle"});
  Object.assign(x,{id:"new-reply",sender_sid:"other",sender:"旁组"});
  await refresh();await open(a);await shown("回信关联不一致");await back();
  assert.equal(await row(x).getAttribute("data-from"),"other");
  assert.equal(await row(a).getAttribute("data-to"),"qa");
});

test("同方向另一条回信保留，聚焦消息和关系目录只计入有效证据",async t=>{
  const {page,state,a,b,x,y,row,open,back,shown,refresh}=await fixture(t,360,740,true);
  state.feed=[x,a,y,b];
  state.answers.set(x.id,(r,m)=>r.fulfill({json:{...m,target_sid:"other"}}));
  await refresh();await open(a);await shown("回信关联不一致");await back();
  assert.match(await row(x).innerText(),/身份冲突/);
  assert.equal(await row(y).getAttribute("data-to"),"lead");
  await page.locator("#starSearch").fill("lead");
  await page.locator("#starSearch").press("Enter");
  const incoming=page.locator(".relationRow[data-kind=signal][data-from=qa][data-to=lead]");
  assert.match(await incoming.innerText(),/回信/);
  assert.doesNotMatch(await incoming.innerText(),/2 条/);
  await page.locator("#allMail").click();
  assert.equal(await row(x).count(),0);
  assert(await row(y).isVisible());
  await page.locator("#focusTeam").click();
  assert.equal(await row(x).count(),0);
  assert(await row(y).isVisible());
});

test("退出后迟到的原单 SID 矛盾不撤边，不污染再次打开的追踪",async t=>{
  const {page,state,a,x,row,open,back,panel,shown,refresh,ids}=await fixture(t,320,568,true);
  state.feed=[x,a];await refresh();
  const held=new Promise(resolve=>state.answers.set(a.id,(route,m)=>resolve({route,m})));
  await open(x);
  const {route,m}=await held;
  await back();state.answers.clear();
  await open(x);await shown(a.body);
  const done=page.waitForResponse(r=>r.request()===route.request());
  await route.fulfill({json:{...m,target_sid:"other"}});await (await done).finished();
  await refresh();
  assert.equal(await row(a).getAttribute("data-to"),"qa");
  assert.equal(await page.locator("#orbits path.signal").count(),2);
  assert.doesNotMatch(await panel.innerText(),/身份冲突|不一致/);
  assert.deepEqual(ids,[x.id,a.id,x.id,a.id]);
});

test("窄屏移出列表的返回提示跨刷新保留，切换列表、重新选单或原行恢复时清除",async t=>{
  const {page,state,a,b,x,row,open,shown,back,refresh,ids}=await fixture(t,320,568,true);
  const hint=page.locator("#netHint");
  for(const action of ["tab","restore","select","native"]){
    if(action==="native"){
      await page.locator("#starSearch").fill("lead");
      await page.locator("#starSearch").press("Enter");
      await page.locator("#allMail").click();
    }
    state.feed=[x,a,b];await refresh();await open(x);await shown(a.body);
    state.feed=[b];await refresh();await back();
    const before=ids.slice();
    for(let i=0;i<3;i++){
      await refresh();
      assert.equal(await hint.innerText(),"原消息已移出当前列表");
      assert.equal(await page.evaluate(()=>document.activeElement.id),"allMail");
      assert(await hint.evaluate(n=>n.scrollWidth<=n.clientWidth+1&&n.getBoundingClientRect().bottom<=innerHeight+1));
    }
    assert.deepEqual(ids,before);
    if(action==="restore"){state.feed=[x,a,b];await refresh();await row(x).waitFor()}
    else if(action==="select"){await open(b);await shown(b.id);await back()}
    else if(action==="native"){
      await page.locator("#toggleNative").click();await page.locator("#toggleNative").click();
      await refresh();
    }else await page.locator("#allMail").click();
    assert.match(await hint.innerText(),/点击追踪任务/);
    assert.doesNotMatch(await hint.innerText(),/原消息已移出|原生事件/);
  }
});

test("同向两条任务或回信，摘要已取消所选条目则保留另一条边并取消追踪高亮",async t=>{
  const {page,state,b,y,open,shown,refresh,back,ids}=await fixture(t,320,568,true);
  for(const m of [y,b]){
    m.state="queued";
    await refresh();
    await open(m);await shown("排队中");
    const line=page.locator('#orbits path.signal[data-from="'+m.sender_sid+'"][data-to="'+m.target_sid+'"]');
    assert(await line.evaluate(el=>el.classList.contains("traced")));
    const requests=ids.slice();
    m.state="cancelled";
    await refresh();
    assert.equal(await line.count(),1);
    assert.equal(await page.locator("#orbits path.signal.traced").count(),0);
    assert.deepEqual(ids,requests);
    await back();
  }
});
