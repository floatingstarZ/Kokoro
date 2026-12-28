// NODE_PATH=$HOME/node_modules node --test tests/network/goal_progress_checks.cjs
// No live Space, browser profile or terminal. Colliding names are deliberate.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const serveStatic=require("./static.cjs");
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
    if(file!=="api")return serveStatic(route,file);
    const {action,sid,id}=req.postDataJSON();
    requests.push({action,id,sid});
    if(action==="state")return route.fulfill({json:{
      agents,cwd:"/mock",timers:[],goal:goals[sid],messages:records.filter(m=>m.target_sid===sid),
      system:{cpu:[4],memory:{percent:50},time:600,boot:0},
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
  await page.locator("#resultReplies").getByText("a 的处理结论",{exact:true}).waitFor();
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
  await page.locator("#resultReplies").getByText("a 的处理结论",{exact:true}).waitFor();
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

for(const width of [1280,390,320])test(`${width}px 同首字同进度 Goal 名称、头像、折叠、菜单与进展各自可点`,async t=>{
  const {page,agents,open,review,approval,records}=await fixture(t,width);
  const a=agents.find(a=>a.sid==="a"),b=agents.find(a=>a.sid==="b");
  a.name="云帆";b.name="云桥";
  review.state="idle";approval.state="running";
  records.find(m=>m.id==="lost").state="unconfirmed";
  await open("a");await page.locator('#goalJobs [data-result="a2"]').waitFor();
  await open("b");await page.locator('#goalJobs [data-result="b2"]').waitFor();
  const sidebar=async()=>{if(!await page.isVisible("aside"))await page.click("#toggle")};
  for(const lead of [a,b]){
    await sidebar();
    const row=page.locator(`.agent-row:has(>[data-goal="${lead.sid}"])`);
    await row.scrollIntoViewIfNeeded();
    const name=row.locator(".identity b"),fold=row.locator(".fold");
    assert.equal(await name.innerText(),lead.name);
    assert.ok(await name.evaluate(b=>b.clientWidth>=b.scrollWidth&&b.clientWidth>0),lead.name);
    const status=page.locator(`button.agent[data-sid="${lead.sid}w"] .identity small`);
    assert.ok(await status.evaluate(el=>{
      const r=el.getBoundingClientRect(),row=el.closest(".agent-row");
      return el.scrollWidth<=el.clientWidth&&r.right<=row.getBoundingClientRect().right&&
        r.top>=row.querySelector(".logTab").getBoundingClientRect().bottom;
    }),"Worker status fits below the tab action");
    const avatar=await row.locator(".avatar").boundingBox();
    assert.ok(avatar.x+avatar.width<=(await fold.boundingBox()).x);
    await page.mouse.click(avatar.x+avatar.width/2,avatar.y+avatar.height/2);
    await page.locator("#current>b").getByText(lead.name,{exact:true}).waitFor();
    await sidebar();
    assert.equal(await fold.getAttribute("aria-expanded"),"true");
    await fold.click();
    assert.equal(await fold.getAttribute("aria-expanded"),"false");
    await row.locator(".more").click();
    await page.locator("#menu [data-op=details]").waitFor();
    await page.keyboard.press("Escape");
    await open(lead.sid);
    await page.locator(`#goalAccepted [data-result="${lead.sid}1"]`).waitFor();
  }
  a.name="云帆"+"很长的名字".repeat(6);approval.state="waiting";
  await sidebar();
  await page.locator('[data-goal="a"]').filter({hasText:"阻塞 1"}).waitFor();
  const name=page.locator('[data-sid="a"].agent .identity b');
  assert.ok(await name.evaluate(b=>b.clientWidth>=40&&b.scrollWidth>b.clientWidth));
  await name.click();
  await page.locator("#current>b").getByText(a.name,{exact:true}).waitFor();
});

test("320px 长面板跳到分工及返回记录时，顶栏完整可触达",async t=>{
  const {page,open,row,goals}=await fixture(t,320);
  goals.a.accepted[0].evidence="长依据".repeat(130);
  await open("a");
  await page.click("#goalCounts");
  const top=async()=>assert.ok((await page.locator("#toggle").boundingBox()).y>=0);
  await top();
  await row("a2").click();
  await page.click("#backRules");
  await top();
  await page.click('[data-member="approve"]');
  await page.locator(".goalLocated").waitFor();
  await top();
  await page.click("#toggle");
  await page.locator("aside").waitFor();
});

test("唯一待审批成员缺状态时保留排队和其他分工，重试读取状态且恢复后不残留",async t=>{
  const {page,open,row,review,approval,records,requests}=await fixture(t);
  review.state="idle";
  records.find(m=>m.id==="lost").state="unconfirmed";
  await open("a");
  await row("approval").filter({hasText:"待审批"}).waitFor();
  delete approval.state;
  await page.locator('[data-goal="a"]').filter({hasNotText:"阻塞 1"}).waitFor();
  await row("a2").waitFor();
  const text=await page.innerText("#goalJobs");
  assert.doesNotMatch(text,/阻塞 · 0|未见待审批|在途分工 · 4/);
  assert.match(text,/状态缺失/);
  assert.equal(await page.locator('#goalJobs>ul [data-result="approval"]').count(),0);
  assert.match(await row("queued").innerText(),/排队中/);
  assert.match(await page.innerText("#goalCounts"),/在途 3 · 阻塞 未知/);
  await row("approval").click();
  await page.locator("#title").filter({hasText:"状态未知"}).waitFor();
  assert.match(await page.innerText("#resultMain"),/制作安装包[\s\S]*状态未知/);
  await page.click("#backRules");
  const old=requests.length;
  approval.state="waiting";
  await page.click("#goalJobs [data-retry]");
  await row("approval").filter({hasText:"待审批"}).waitFor();
  assert.equal(requests[old].action,"state");
  assert.equal(await page.innerText("#goalCounts"),"在途 3 · 阻塞 1");
  assert.doesNotMatch(await page.innerText("#goalBar"),/状态缺失|未知/);
});

test("空对象和损坏验收行不能宣称达成，各入口一致，保留可核查的历史成果",async t=>{
  const {page,open,agents,goals,row,poll}=await fixture(t);
  const summary=agents.find(a=>a.sid==="a").goal,g=goals.a,first=g.accepted[0];
  g.count=summary.count=summary.done=2;
  const second={id:"old-task",title:"历史成果",evidence:"旧记录可继续查阅"};
  for(const rows of [[{},{}],[first,{}],[first,{...second,evidence:"  "}],[first,{...second,id:first.id}]]){
    g.accepted=rows;
    await Promise.all([poll(),open("a")]);
    await page.locator("#goalBar").filter({hasText:"团队进展"}).waitFor();
    for(const sel of ["#goalBar","#current .twinBadge",'[data-goal="a"]']){
      const value=await page.innerText(sel);
      assert.doesNotMatch(value,/已达成|2\/2/);
      assert.match(value,/不完整/);
    }
    if(rows[0]===first&&rows[1].id!==first.id)await row(first.id).waitFor();
  }
  g.accepted=[first,null];
  await page.locator("#goalAccepted summary").waitFor();
  assert.match(await page.innerText("#goalBar"),/验收数据缺失/);
  assert.doesNotMatch(await page.innerText("#goalBar"),/已达成|2\/2/);
  await page.click("#goalAccepted summary");
  await row(first.id).click();
  await page.locator("#resultMain").filter({hasText:"核对订单"}).waitFor();
  await page.click("#backRules");
  assert.match(await page.innerText("#goalAccepted"),/完整 1 条[\s\S]*逐笔核对/);
  g.accepted=[first,second];
  await page.locator("#goalBar").filter({hasText:"已达成 2/2"}).waitFor();
  assert.match(await page.innerText("#goalAccepted"),/历史成果[\s\S]*旧记录可继续查阅/);
  assert.doesNotMatch(await page.innerText("#goalBar"),/不完整/);
});

test("记录打开时依据失效不得沿用旧证据，恢复后重新核对原委托",async t=>{
  const {page,open,goals,row}=await fixture(t);
  const item=goals.a.accepted[0];
  await open("a");
  await row(item.id).click();
  const dialog=page.locator("#dialog");
  await dialog.filter({hasText:item.evidence}).waitFor();
  goals.a.accepted=[{}];
  await page.locator("#resultFailure").filter({hasText:"关联已变化"}).waitFor();
  assert.doesNotMatch(await dialog.innerText(),/逐笔核对|核对订单|原始结果/);
  goals.a.accepted=[item];
  await page.locator("#resultMain").filter({hasText:"核对订单"}).waitFor();
  assert.match(await dialog.innerText(),/逐笔核对/);
});

test("未选择的满额汇总不能单独证明达成，切换后没有残留或额外读取",async t=>{
  const {page,open,agents,goals,requests}=await fixture(t);
  const g=goals.a,summary=agents.find(a=>a.sid==="a").goal;
  summary.done=summary.count=g.count=2;
  g.accepted=[{},{}];
  await open("b");
  await page.locator('#goalJobs [data-result="b2"]').waitFor();
  const label=page.locator('[data-goal="a"]');
  assert.doesNotMatch(await label.textContent(),/已达成|2\/2/);
  assert.match(await label.textContent(),/验收待核实/);
  assert.equal(requests.some(r=>r.sid==="a"),false);
  await open("a");
  await page.locator("#goalBar").filter({hasText:"验收不完整"}).waitFor();
  assert.match(await label.textContent(),/验收不完整/);
  await open("b");
  await page.locator('#goalJobs [data-result="b2"]').waitFor();
  assert.doesNotMatch(await page.innerText("#goalBar"),/验收不完整|记录缺失/);
  assert.doesNotMatch(await label.textContent(),/已达成|2\/2/);
});

test("未满额的缺损摘要在选择前后都标明不完整，只保留可核对的成果",async t=>{
  const {page,open,agents,goals,requests,row}=await fixture(t);
  const summary=agents.find(a=>a.sid==="a").goal,entry=page.locator('[data-goal="a"]');
  summary.incomplete=true;
  goals.a.accepted.push(null);
  await open("b");
  await page.locator('#goalJobs [data-result="b2"]').waitFor();
  assert.match(await entry.textContent(),/验收不完整/);
  assert.equal(requests.some(r=>r.sid==="a"),false);
  await open("a");
  await page.locator("#goalAccepted").filter({hasText:"完整 1 条"}).waitFor();
  for(const selector of ['[data-goal="a"]',"#current .twinBadge","#goalBar"]){
    assert.match(await page.innerText(selector),/验收不完整/);
    assert.doesNotMatch(await page.innerText(selector),/已达成|[12]\/4/);
  }
  await row("a1").click();
  await page.locator("#resultMain").filter({hasText:"核对订单"}).waitFor();
  assert.match(await page.innerText("#resultAcceptance"),/逐笔核对/);
  await page.click("#backRules");
  goals.a.accepted.pop();
  summary.incomplete=false;
  await page.locator("#goalBar").filter({hasText:"已验收 1/4"}).waitFor();
  assert.match(await entry.textContent(),/进展 1\/4/);
  assert.doesNotMatch(await page.innerText("#goalBar"),/验收不完整/);
});

test("已核验的历史成果满额时，未选中、选中和切走都显示相同进度",async t=>{
  const {page,open,agents,goals,requests}=await fixture(t);
  const summary=agents.find(a=>a.sid==="a").goal,entry=page.locator('[data-goal="a"]');
  summary.done=summary.count=goals.a.count=2;
  summary.incomplete=false;
  goals.a.accepted.push({id:"old",title:"历史成果",evidence:"历史依据"});
  await open("b");
  await page.locator('#goalJobs [data-result="b2"]').waitFor();
  assert.match(await entry.textContent(),/进展 2\/2/);
  assert.equal(requests.some(r=>r.sid==="a"),false);
  await open("a");
  await page.locator("#goalBar").filter({hasText:"已达成 2/2"}).waitFor();
  assert.match(await page.innerText("#current .twinBadge"),/2\/2/);
  assert.match(await page.innerText("#goalAccepted"),/历史成果[\s\S]*历史依据/);
  await open("b");
  await page.locator('#goalJobs [data-result="b2"]').waitFor();
  assert.match(await entry.textContent(),/进展 2\/2/);
  assert.doesNotMatch(await page.innerText("#goalBar"),/历史依据/);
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
  await page.click("#fontBtn");
  await page.getByRole("button",{name:"增大记录字号"}).click({clickCount:10});
  assert.equal(await page.textContent("#logFont output"),"24 px");
  await page.click("#fontBtn");
  assert(await area.evaluate(s=>s.clientHeight>=100&&s.scrollHeight-s.clientHeight-s.scrollTop<=1));
  assert(!await page.isVisible("#latest"));
  const y=await area.evaluate(s=>s.scrollTop=450);
  await page.locator("#latest").waitFor();
  await toggle();
  assert(Math.abs(await area.evaluate(s=>s.scrollTop)-y)<=1);
  await toggle();
  assert(Math.abs(await area.evaluate(s=>s.scrollTop)-y)<=1);
});
