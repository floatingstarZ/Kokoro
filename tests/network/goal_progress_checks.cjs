// NODE_PATH=$HOME/node_modules node --test tests/network/goal_progress_checks.cjs
// No live Space, browser profile or terminal. Colliding names are deliberate.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function fixture(t,width=1280){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width,height:width===320?568:820}});
  page.setDefaultTimeout(4500);
  const agents=[],goals={},records=[],errors=[],requests=[];
  const add=(sid,name,fields={})=>{
    const a={sid,name,terminal:"none",state:"idle",queued:0,...fields};
    agents.push(a);
    return a;
  };
  const msg=(id,sender_sid,target_sid,state,body,output="",reply_to=null)=>{
    const m={id,sender_sid,target_sid,state,body,output,reply_to,return_result:reply_to?0:1,ts:1,
      sender:agents.find(a=>a.sid===sender_sid).name,name:agents.find(a=>a.sid===target_sid).name};
    records.push(m);
    return m;
  };
  add("main","入口");
  for(const sid of ["a","b"]){
    const evidence=sid==="a"?"逐笔核对 38 笔退款。":"海外数据 20 笔。";
    goals[sid]={objective:"发布检查",count:4,accepted:[{id:sid+"1",title:"订单导出",evidence}]};
    add(sid,"负责人",{decision_sid:"main",goal:{done:1,count:4}});
    add(sid+"w","核算",{owner_sid:sid,state:"running",active_id:sid+"2",queued:1});
    msg(sid+"1",sid,sid+"w","completed","核对订单",sid+" 的原始结果");
    msg(sid+"r",sid+"w",sid,"completed",sid+" 的原始结果",sid+" 的处理结论",sid+"1");
    msg(sid+"2",sid,sid+"w","running",sid+" 的在途任务");
    msg(sid+"3",sid,sid+"w","queued","【异常】已验收，阻塞");
  }
  const review=add("review","复核",{owner_sid:"a",state:"unknown",last:"failed"});
  const approval=add("approve","打包",{owner_sid:"aw",state:"waiting",active_id:"approval",queued:1});
  add("retry","再试",{owner_sid:"a",state:"failed",last:"unknown"});
  msg("lost","a",review.sid,"unknown","核对跨日退款");
  msg("approval","aw",approval.sid,"running","制作安装包");
  msg("queued","aw",approval.sid,"queued","下一批");
  msg("failed","a","retry","failed","上次失败");
  const team=sid=>{
    const members=agents.filter(a=>a.patrol_sid===sid||[sid,sid+"w",...(sid==="a"?["approve","retry","review"]:[])].includes(a.sid));
    const has=id=>members.some(a=>a.sid===id);
    // The accepted task is outside the team's recent window.
    const messages=records.filter(m=>has(m.sender_sid)&&has(m.target_sid)&&m.state!=="completed")
      .map(m=>({...m,preview:m.body}));
    return {members,messages};
  };
  const status=id=>{
    const m=records.find(r=>r.id===id);
    return {...m,replies:records.filter(r=>r.reply_to===id).map(r=>r.id)};
  };
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket("**/*",()=>errors.push("unexpected terminal"));
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(["app.js","api.js","terminal.js","sessions.js","network.js","collaboration.js","index.html","style.css"].includes(file))
      return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
    if(file!=="api")return route.fulfill({status:204});
    const {action,sid,id}=req.postDataJSON();
    requests.push({action,id,sid});
    if(action==="state")return route.fulfill({json:{
      agents,cwd:"/mock",timers:[],goal:goals[sid],messages:records.filter(m=>m.target_sid===sid),
      approval:sid==="approve"?{kind:"模拟审批",details:{},token:"demo"}:null
    }});
    if(action==="team")return route.fulfill({json:team(sid)});
    if(action==="status")return route.fulfill({json:status(id)});
    errors.push(action);
    return route.fulfill({status:400,json:{error:"unexpected action"}});
  });
  await page.goto("http://goal.test/#agent=main&view=log");
  await page.locator("#current>b").waitFor();
  t.after(()=>assert.deepEqual(errors,[]));
  const open=async sid=>{
    if(!await page.isVisible("aside"))await page.click("#toggle");
    await page.click(`[data-goal="${sid}"]`);
  };
  const row=id=>page.locator(`#goalProgress [data-result="${id}"]`);
  const poll=()=>page.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().action==="state");
  return {page,agents,goals,records,review,approval,requests,team,status,open,row,poll};
}

test("按团队与委托 ID 展示，同名、同文、普通失败或排队不影响验收和阻塞",async t=>{
  const {page,open,row,poll,requests,review,approval}=await fixture(t);
  await open("a");
  await row("a2").waitFor();
  const panel=page.locator("#goalProgress");
  assert.match(await panel.innerText(),/验收依据 · 1\/4[\s\S]*订单导出[\s\S]*逐笔核对/);
  assert.match(await panel.innerText(),/阻塞 · 2[\s\S]*在途分工 · 3/);
  assert.doesNotMatch(await panel.innerText(),/上次失败|海外|b 的在途/);
  assert.match(await row("queued").innerText(),/排队中/);
  assert.match(await row("approval").innerText(),/待审批/);
  assert.match(await page.innerText('[data-goal="a"]'),/阻塞 2/);
  assert.doesNotMatch(await page.innerText('[data-goal="b"]'),/阻塞/);
  await poll();await poll();
  assert.equal(requests.filter(r=>r.action==="team").length,1);
  assert.ok(!requests.some(r=>r.action==="status"));
  await row("a1").click();
  await page.getByText("a 的处理结论",{exact:true}).waitFor();
  assert.match(await page.innerText(".ruleDetail"),/逐笔核对[\s\S]*核对订单[\s\S]*a 的原始结果/);
  await page.click("#resultReplies button");
  await page.locator('#resultParent [data-result="a1"]').waitFor();
  await page.click("#backRules");
  assert.ok(await row("a1").evaluate(b=>b===document.activeElement));
  await row("lost").click();
  await page.getByText("核对跨日退款",{exact:true}).last().waitFor();
  assert.match(await page.innerText("#resultMain"),/核对跨日退款[\s\S]*待核对/);
  await page.click("#backRules");
  await page.click(`[data-member="${review.sid}"]`);
  await page.locator('article.goalLocated[data-record="msg:lost"]').waitFor();
  page.once("dialog",dialog=>dialog.dismiss());
  await page.click('[data-action="review"]');
  await open("a");
  await row("approval").click();
  await page.locator("#title").getByText(/打包 · 待审批/).waitFor();
  await page.click("#backRules");
  await page.click(`[data-member="${approval.sid}"]`);
  await page.locator('article.goalLocated[data-record="msg:approval"]').waitFor();
  for(const action of ["accept","decline","interrupt","drop"])
    assert.ok(await page.isVisible(`[data-action="${action}"]`));
});

test("切换同名 Goal 时丢弃迟到的团队响应和旧记录，折叠后不追查",async t=>{
  const {page,open,row,team,status,poll,review,requests,records}=await fixture(t);
  let slowTeam,slowRecord;
  await page.route("**/api",r=>{
    const {action,sid,id}=r.request().postDataJSON();
    if(action==="team"&&sid==="a"&&!slowTeam){slowTeam=r;return}
    if(id==="b1"&&!slowRecord){slowRecord=r;return}
    return r.fallback();
  });
  await open("a");
  await page.getByText("正在读取团队分工…").waitFor();
  await open("b");
  await row("b2").waitFor();
  await slowTeam.fulfill({json:team("a")});
  await row("b1").click();
  await page.locator("#openingMessage").waitFor();
  await page.click("#cancel");
  await open("a");
  await row("a1").click();
  await page.getByText("a 的处理结论",{exact:true}).waitFor();
  await slowRecord.fulfill({json:status("b1")});
  await poll();
  assert.doesNotMatch(await page.innerText("#dialog"),/海外|b 的/);
  await page.click("#backRules");
  await page.click("#goalBar summary");
  const count=requests.filter(r=>r.action==="team").length;
  review.state="idle";
  records.find(m=>m.id==="lost").state="unconfirmed";
  await poll();
  assert.equal(await page.isVisible("#goalProgress"),false);
  assert.equal(requests.filter(r=>r.action==="team").length,count);
  await page.click("#goalBar summary");
  await row("a2").waitFor();
  assert.doesNotMatch(await page.innerText("#goalProgress"),/海外|b 的|核对跨日退款/);
});

test("团队加载失败可重试，旧委托和伪造的回信不能借用同名会话",async t=>{
  const {page,open,row,status,goals}=await fixture(t);
  let fail="team";
  await page.route("**/api",r=>{
    const {action,id}=r.request().postDataJSON();
    if(action===fail||id===fail)return r.fulfill({status:503,json:{error:"缺少记录 <img>"}});
    if(id==="a1"&&fail==="wrong")return r.fulfill({json:{...status("b1"),id}});
    if(id==="ar"&&fail==="reply")return r.fulfill({json:{...status("br"),id,reply_to:"a1"}});
    return r.fallback();
  });
  await open("a");
  await page.getByText(/团队分工加载失败/).waitFor();
  assert.match(await page.innerText("#goalAccepted"),/逐笔核对/);
  assert.doesNotMatch(await page.innerText("#goalJobs"),/阻塞 · 0|暂无/);
  fail="a1";
  await page.click("#goalJobs [data-retry]");
  await row("a2").waitFor();
  for(const [mode,text] of [["a1","缺少记录"],["wrong","关联已变化"],["reply","关联已变化"]]){
    fail=mode;
    await row("a1").click();
    await page.locator("#dialog").getByText(new RegExp(text)).waitFor();
    assert.doesNotMatch(await page.innerText("#dialog"),/b 的/);
    assert.equal(await page.locator("#dialog img").count(),0);
    await page.click("#cancel");
  }
  goals.a.accepted=null;
  await page.getByText(/验收数据缺失/).waitFor();
  assert.doesNotMatch(await page.innerText("#goalBar"),/已达成|逐笔核对/);
});

test("320px 长目标、依据、消息和 ID 可读，全文及返回入口不横向溢出",async t=>{
  const {page,open,row,goals,records,poll}=await fixture(t,320);
  const item=goals.a.accepted[0],long="<img src=x>"+"x".repeat(430)+"验收尾部";
  goals.a.objective=long;
  item.title=long;
  item.evidence=long;
  item.id=records[0].id=records[1].reply_to=long;
  records[0].output=records[1].body=long.repeat(20);
  await open("a");
  await row("a2").waitFor();
  assert.equal(await page.innerText(".goalEvidence"),long);
  const fits=async selectors=>{
    for(const s of selectors)assert.ok(await page.locator(s).evaluate(el=>el.scrollWidth<=el.clientWidth+1),s);
  };
  await fits(["#goalBar","#goalProgress","#goalAccepted","#goalJobs"]);
  await page.click("#goalCounts");
  assert.ok(await row("a2").evaluate(b=>b.getBoundingClientRect().bottom<=document.querySelector("#goalBar").getBoundingClientRect().bottom));
  await page.click("#goalAccepted button");
  await page.click("#resultMain summary");
  await poll();
  assert.equal(await page.innerText("#resultOutput"),long.repeat(20));
  await fits(["#dialog",".ruleDetail","#resultMain","#resultReplies"]);
  assert.equal(await page.locator("#goalBar img,#dialog img").count(),0);
  await page.click("#backRules");
  assert.ok(await page.locator("#goalAccepted button").evaluate(b=>b===document.activeElement));
});

test("同团队解除阻塞后的新快照优先，空数据不推断完成",async t=>{
  const {page,open,team,poll,agents,records,goals}=await fixture(t);
  let delayed;
  const old=structuredClone(team("a"));
  await page.route("**/api",r=>{
    if(r.request().postDataJSON().action==="team"&&!delayed){delayed=r;return}
    return r.fallback();
  });
  const first=page.waitForRequest(r=>r.url().endsWith("/api")&&r.postDataJSON().action==="team");
  await open("a");await first;
  for(const a of agents)Object.assign(a,{state:"idle",active_id:null,queued:0});
  for(const m of records)m.state=m.state==="unknown"?"unconfirmed":"completed";
  await page.getByText("暂无组内在途委托或回信").waitFor();
  await delayed.fulfill({json:old});
  await poll();
  assert.doesNotMatch(await page.innerText("#goalJobs"),/核对跨日退款|待审批 ·|制作安装包/);
  assert.doesNotMatch(await page.innerText('[data-goal="a"]'),/阻塞/);
  goals.a.accepted=[];
  agents.find(a=>a.sid==="a").goal.done=0;
  await page.getByText("暂无已验收成果").waitFor();
  assert.doesNotMatch(await page.innerText("#goalBar"),/已达成|订单导出/);
});

test("巡检报告按绑定的巡检 SID 追到定时记录，暂停、继续、达成、关闭互不替代",async t=>{
  const {page,open,row,agents,goals,records}=await fixture(t);
  const lead=agents.find(a=>a.sid==="a"),actions=[];
  goals.a.patrol={sid:"watch",minutes:10,search:false};
  agents.push({sid:"watch",name:"巡检员",patrol_sid:"a",patrol_due:10,state:"idle",terminal:"none"});
  records.push({id:"tick",sender_sid:null,target_sid:"watch",sender:"user",name:"巡检员",timer_id:"patrol:watch",
    state:"completed",body:"检查当前团队",output:"本轮报告"},
    {id:"report",sender_sid:"watch",target_sid:"a",sender:"巡检员",name:"负责人",reply_to:"tick",
      state:"queued",body:"本轮报告"});
  await page.route("**/api",r=>{
    const {action,sid}=r.request().postDataJSON();
    if(!["goal-pause","goal-resume","goal-check"].includes(action))return r.fallback();
    actions.push([action,sid]);
    if(action!=="goal-check")goals.a.paused=lead.goal.paused=action==="goal-pause";
    return r.fulfill({json:{}});
  });
  await open("a");
  await row("report").click();
  await page.locator("#resultParent").getByText("检查当前团队",{exact:true}).waitFor();
  await page.click("#backRules");
  for(const op of ["goal-check","goal-pause","goal-resume"]){
    await page.click(`[data-action="${op}"]`);
    if(op==="goal-pause"){
      await page.locator("#goalBar b").getByText(/已暂停/).waitFor();
      await row("a2").waitFor();
    }
  }
  await page.waitForSelector('[data-action="goal-pause"]');
  assert.deepEqual(actions,[["goal-check","a"],["goal-pause","a"],["goal-resume","a"]]);
  goals.a.count=lead.goal.count=1;
  agents.at(-1).patrol_due=null;
  await page.locator("#goalBar b").getByText(/已达成/).waitFor();
  assert.equal(await page.locator("#goalBar [data-action]").count(),0);
  lead.closed_at=12;
  await page.getByText(/Goal 已关闭/).waitFor();
  assert.equal(await page.isVisible("#goalCounts"),false);
  await row("a1").waitFor();
  lead.closed_at=null;
  await row("report").waitFor();
  assert.ok(await page.isVisible("#goalCounts"));
});

test("窄屏展开团队时留出记录空间，跟随最新或保留阅读位置",async t=>{
  const {page,records,open}=await fixture(t,320);
  for(let i=0;i<32;i++)records.push({
    id:"turn"+i,target_sid:"a",sender:"user",ts:i+50,state:"completed",
    body:"核对本次回报 "+i,output:"第 "+i+" 轮已复核"
  });
  await open("a");
  await page.getByText("第 31 轮已复核",{exact:true}).waitFor();
  const panel=page.locator("#goalBar summary");
  const area=page.locator("#scroll");
  const toggle=async()=>{
    await panel.click();
    await page.evaluate(()=>new Promise(end=>requestAnimationFrame(()=>requestAnimationFrame(end))));
  };
  await page.locator("#goalJobs").getByText("阻塞",{exact:false}).first().waitFor();
  await page.waitForFunction(()=>{
    const s=document.querySelector("#scroll");
    return s.clientHeight>=100&&s.scrollHeight-s.clientHeight-s.scrollTop<=1;
  },null,{timeout:2500});
  assert(!await page.isVisible("#latest"));
  const y=await area.evaluate(s=>s.scrollTop=450);
  await page.locator("#latest").waitFor();
  await toggle();
  assert(Math.abs(await area.evaluate(s=>s.scrollTop)-y)<=1);
  await toggle();
  assert(Math.abs(await area.evaluate(s=>s.scrollTop)-y)<=1);
});
