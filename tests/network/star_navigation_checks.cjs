// node --test tests/network/star_navigation_checks.cjs. Synthetic snapshots only.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function atlas(t,agents,flow=[],width=1280,height=800,lookup){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width,height},hasTouch:true,reducedMotion:"reduce"});
  const data={cwd:"/test/atlas",agents,flow,network:true,timers:[]},requests=[],errors=[];
  page.setDefaultTimeout(4000);
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket(/.*/,ws=>{errors.push("terminal");ws.close()});
  await page.route("**/*",route=>{
    const file=new URL(route.request().url()).pathname.slice(1)||"index.html";
    if(file==="api"){
      const body=route.request().postDataJSON();
      requests.push(body);
      if(lookup&&body.action!=="state")return route.fulfill({json:lookup(body)});
      if(data.offline)return route.abort();
      return route.fulfill({json:data});
    }
    if(!["index.html","style.css","terminal.js","app.js","api.js","sessions.js","collaboration.js","network.js"].includes(file))
      return route.fulfill({status:204});
    return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
  });
  t.after(()=>{
    assert.deepEqual(errors,[]);
    assert(requests.every(b=>b.action==="state"?b.panel==="network"&&b.flow&&!b.sid&&!b.subagents:
      lookup&&["status","team"].includes(b.action)));
  });
  // Freeze the application's timer to distinguish local navigation from a poll.
  await page.clock.install({time:new Date("2025-03-01T10:00:00Z")});
  await page.clock.pauseAt(new Date("2025-03-01T10:00:01Z"));
  await page.goto("http://atlas.test/#network");
  await page.locator(".star").first().waitFor();
  return {page,data,requests};
}
const filter=(page,k)=>page.locator('.netKey [data-kind="'+k+'"]').click();
const star=(page,id)=>page.locator('[data-star="'+id+'"]');
const hop=(page,kind,id)=>page.locator('.relationRow[data-kind="'+kind+'"] button[data-go="'+id+'"]');
const list=page=>page.locator(".star").evaluateAll(nodes=>nodes.map(n=>n.dataset.star).sort());
async function find(page,query){
  const input=page.locator("#starSearch");
  await input.fill(query);
  await input.press("Enter");
}
async function centered(page,id){
  const target=star(page,id);
  await page.locator('[data-star="'+id+'"][aria-pressed=true]').waitFor();
  assert(await target.evaluate(n=>{
    const core=n.querySelector(".core").getBoundingClientRect(),label=n.querySelector(".starName");
    const b=n.closest("svg").getBoundingClientRect(),x=core.x+core.width/2,y=core.y+core.height/2;
    return Math.abs(x-b.x-b.width/2)<1&&Math.abs(y-b.y-b.height/2)<24&&core.width>=32&&
      parseFloat(getComputedStyle(label).fontSize)*label.getScreenCTM().a>=13&&n.contains(document.elementFromPoint(x,y));
  }));
}

test("密集长名不遮挡，窄屏触摸、键盘搜索和一键还原",async t=>{
  const agents=Array.from({length:60},(_,i)=>({sid:"node-"+i,
    name:"全链路协作系统-Alpha"+String(i).padStart(2,"0")+"-联合验收团队质量复核小组",
    state:i%3?"running":"waiting",owner_sid:i?"node-"+Math.floor((i-1)/6):null}));
  const {page,requests}=await atlas(t,agents);
  for(const [width,height] of [[1440,900],[851,700],[360,740],[320,568],[568,320]]){
    await page.setViewportSize({width,height});
    await page.waitForFunction(()=>{
      const svg=document.querySelector("#atlas");
      return Math.abs(svg.viewBox.baseVal.width-svg.clientWidth)<1;
    });
    const failures=await page.locator(".star").evaluateAll(nodes=>{
      const box=document.querySelector("#atlas").getBoundingClientRect(),errors=[],parts=[];
      for(const n of nodes)for(const el of n.querySelectorAll(".core,.starName,.starState")){
        const b=el.getBoundingClientRect();
        if(b.x<box.x||b.y<box.y||b.right>box.right||b.bottom>box.bottom)errors.push("裁切");
        if(!n.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)))errors.push("被遮挡");
        if(parts.some(r=>r.left<b.right&&b.left<r.right&&r.top<b.bottom&&b.top<r.bottom))errors.push("相交");
        parts.push(b);
      }
      if(new Set(nodes.map(n=>n.querySelector(".starName").textContent)).size!==nodes.length)errors.push("缩写重复");
      if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight)errors.push("页面溢出");
      return errors;
    });
    assert.deepEqual(failures,[]);
    const input=page.locator("#starSearch");
    await input.fill("未匹配");
    await page.getByText("未找到匹配的 Agent").waitFor();
    await input.press("Escape");
    await input.fill("alpha5");
    await input.press("ArrowDown");
    await input.press("Enter");
    await centered(page,"node-51");
    assert.equal(await page.locator("#inspector b").innerText(),agents[51].name);
    await input.fill("NODE-59");
    await page.locator("#starResults [role=option]").tap();
    await centered(page,"node-59");
    await star(page,"node-59").locator(".starName").tap();
    assert.equal(await page.locator("#inspector b").count(),0);
    await page.locator("#zoomIn").click();
    const svg=page.locator("#atlas");
    const box=await svg.boundingBox();
    await page.mouse.move(box.x+box.width/2,box.y+box.height/2);
    await page.mouse.down();
    await page.mouse.move(box.x+box.width/2+35,box.y+box.height/2+20,{steps:4});
    await page.mouse.up();
    const offset=await page.locator("#orbits").evaluate(g=>g.transform.baseVal[0].matrix.e);
    assert(Math.abs(offset-35)<1);
    assert.equal(await page.locator("#inspector b").count(),0);
    await page.locator("#showAll").click();
    assert.equal(await page.locator("#orbits").getAttribute("transform"),"translate(0 0) scale(1)");
    assert.equal(await page.locator("#fit").innerText(),"100%");
    assert.equal((await list(page)).length,60);
  }
  assert.equal(requests.length,1);
});

test("同前后缀的团队和成员编号同时可辨，59 个直属 Worker 都能看到",async t=>{
  const agents=Array.from({length:60},(_,i)=>({sid:"member-"+i,state:"idle",owner_sid:i?"member-0":null,
    name:"协作平台-"+["数据","开发","验证","运维"][Math.floor(i/15)]+"-检查员-"+String(i%15).padStart(2,"0")+"-长期测试项目组"}));
  const {page,requests}=await atlas(t,agents,[],360,740);
  const distinct=async()=>{
    const labels=await page.locator(".star .starName").allTextContents();
    assert.equal(labels.length,60);
    assert.equal(new Set(labels).size,60);
  };
  await distinct();
  await find(page,agents[0].name);
  await page.locator("#focusTeam").tap();
  await distinct();
  await page.locator("#relationTab").tap();
  assert.equal(await page.locator(".relationRow").count(),59);
  await hop(page,"ownership","member-59").tap();
  await centered(page,"member-59");
  assert.equal(await page.locator("#inspector b").innerText(),agents[59].name);
  await distinct();
  for(const [width,height] of [[320,568],[568,320]]){
    await page.setViewportSize({width,height});
    const first=hop(page,"ownership","member-0");
    assert(await first.evaluate(row=>{
      const panel=row.closest("#relations").getBoundingClientRect(),name=row.querySelector("span").getBoundingClientRect();
      return name.top>=panel.top&&name.bottom<=panel.bottom;
    }));
  }
  assert.equal(requests.length,1);
});

test("不同批次的长名不能缩成同一组简称，弧线留在画布内",async t=>{
  const roles=["协调员","中继","档案校验","输入边界","输出边界","极长名称极长名称北斗七","南侧-Archive","南侧-Archive2"];
  const agents=Array.from({length:56},(_,i)=>{
    const group="甲乙丙丁"[Math.floor(i/14)],role=roles[i%14];
    const name=role?"远航数据一致性与可用性验证专组"+group+"组"+role:"队员"+(i%14)+group;
    return {sid:"p"+i,name,state:"idle",parent_sid:i?"p0":null};
  });
  const {page}=await atlas(t,agents,[],320,568);
  for(const [w,h] of [[320,568],[360,740],[1440,900]]){
    await page.setViewportSize({width:w,height:h});
    await page.waitForFunction(()=>Math.abs($("atlas").viewBox.baseVal.width-$("atlas").clientWidth)<1);
    assert.equal(new Set(await page.locator(".starName").allTextContents()).size,56);
    assert(await page.locator("#orbits path[data-to]").evaluateAll(paths=>paths.length===55&&paths.every(p=>{
      const r=p.getBoundingClientRect(),b=p.ownerSVGElement.getBoundingClientRect();
      return r.left>=b.left&&r.right<=b.right&&r.top>=b.top&&r.bottom<=b.bottom;
    })));
  }
});

function crew(){
  return [
    {sid:"lead",name:"规划",state:"idle"},
    {sid:"hub",name:"统筹",decision_sid:"lead",state:"running"},
    {sid:"watch",name:"巡检",patrol_sid:"hub",state:"idle"},
    {sid:"dev",name:"开发",owner_sid:"hub",parent_sid:"hub",state:"running"},
    {sid:"qa",name:"校验",owner_sid:"dev",parent_sid:"other",state:"idle"},
    {sid:"other",name:"外组",state:"idle"},
    {sid:"fork",name:"并行",parent_sid:"hub",state:"idle"},
    {sid:"closed",name:"归档",state:"closed",closed_at:1}
  ];
}
const mail=(sender_sid,target_sid,id,extra={})=>{
  const name=sid=>crew().find(a=>a.sid===sid)?.name||sid;
  return {id,sender_sid,target_sid,sender:name(sender_sid),name:name(target_sid),state:"completed",ts:1,preview:"模拟",...extra};
};

test("每种关系都有方向，复合边、反向消息与待回信可分别定位",async t=>{
  const {page,requests}=await atlas(t,crew(),[
    mail("hub","dev","old"),mail("hub","dev","ask",{return_result:1,state:"running"}),
    mail("dev","hub","reverse"),mail("watch","hub","report",{reply_to:"check"}),
    mail("hub","fork","void",{state:"cancelled"}),mail("other","dev","timer",{timer_id:"t"}),
    mail("user","dev","direct")
  ]);
  const pair=page.locator('#orbits>path[data-from=hub][data-to=dev]');
  assert.equal(await pair.count(),3);
  assert.equal(new Set(await pair.evaluateAll(ps=>ps.map(p=>p.getAttribute("d")))).size,3);
  assert.equal(await page.locator("#orbits .signal").count(),3);
  assert.equal(await page.locator("#orbits .due").count(),1);
  assert.equal(await page.locator(".letterRow").count(),5);
  await filter(page,"decision");
  assert.equal(await page.locator("#orbits>path").count(),1);
  await hop(page,"decision","hub").click();
  await centered(page,"hub");
  assert.match(await hop(page,"decision","lead").innerText(),/← 主 Agent/);
  await filter(page,"");
  assert.match(await hop(page,"ownership","dev").innerText(),/→ Worker/);
  assert.match(await hop(page,"fork","dev").innerText(),/→ 分叉/);
  assert.match(await hop(page,"patrol","watch").innerText(),/→ 目标巡检/);
  assert.match(await hop(page,"signal","watch").innerText(),/← 巡检报告/);
  assert.match(await hop(page,"signal","dev").innerText(),/← 消息/);
  assert.match(await hop(page,"due","dev").innerText(),/→ .*委托.*待回信/);
  await hop(page,"fork","dev").hover();
  assert.equal(await page.locator("#orbits .fork.traced").count(),1);
  assert.equal(await page.locator("#orbits .star.traced").count(),2);
  await filter(page,"due");
  assert.equal(await page.locator("#orbits>path").count(),1);
  await hop(page,"due","dev").click();
  await centered(page,"dev");
  assert.match(await hop(page,"due","hub").innerText(),/← .*待回信/);
  await filter(page,"ownership");
  assert.match(await hop(page,"ownership","hub").innerText(),/← 负责人/);
  await page.mouse.move(0,0);
  await hop(page,"ownership","qa").focus();
  assert.equal(await page.locator("#orbits .ownership.traced[data-from=dev][data-to=qa]").count(),1);
  await page.keyboard.press("Enter");
  await centered(page,"qa");
  // Tap just beside the incoming curve, away from either star.
  const coord=await page.locator('#orbits .ownership[data-to=qa]').evaluate(p=>{
    for(let i=10;i<90;i++){
      const pt=p.getPointAtLength(p.getTotalLength()*i/100).matrixTransform(p.getScreenCTM());
      for(const [x,y] of [[pt.x+4,pt.y],[pt.x,pt.y+4]]){
        if(document.elementFromPoint(x,y)?.getAttribute("href")==="#"+p.id)return [x,y];
      }
    }
  });
  assert(coord);
  await page.touchscreen.tap(...coord);
  await centered(page,"dev");
  await page.locator("#dueMail").click();
  assert.equal(await page.locator(".letterRow:visible").count(),1);
  await page.locator("#showAll").click();
  assert.equal(await page.locator("#orbits .signal").count(),3);
  assert.equal(await page.locator(".letterRow:visible").count(),5);
  assert.equal(requests.length,1);
});

test("聚焦与刷新按 SID 跟随成员，团队外关系显式切出，不混入团队消息",async t=>{
  const {page,data,requests}=await atlas(t,crew(),[
    mail("dev","qa","internal"),mail("other","qa","external")
  ],360,740);
  await find(page,"统筹");
  await page.locator("#focusTeam").tap();
  assert.deepEqual(await list(page),["dev","hub","qa","watch"]);
  assert.equal(await page.locator(".letterRow").count(),1);
  await find(page,"校验");
  await filter(page,"fork");
  assert.equal(await page.locator("#orbits .fork").count(),1);
  assert.match(await hop(page,"fork","other").innerText(),/团队外/);
  assert.equal(requests.length,1);
  data.agents.find(a=>a.sid==="qa").name="校验改名";
  data.agents.unshift({sid:"next",name:"终检",owner_sid:"qa",state:"idle"});
  await page.clock.fastForward(2000);
  await page.locator("#inspector b:text-is('校验改名')").waitFor();
  assert.equal(requests.length,2);
  await centered(page,"qa");
  assert.deepEqual(await list(page),["dev","hub","next","qa","watch"]);
  await page.reload();
  await centered(page,"qa");
  assert.equal(await page.locator("#mapTitle").innerText(),"团队 · 统筹");
  assert.equal(await page.locator('.netKey [aria-pressed=true]').getAttribute("data-kind"),"fork");
  await hop(page,"fork","other").tap();
  await centered(page,"other");
  assert.equal(await page.locator("#mapTitle").innerText(),"协作星图");
  await hop(page,"fork","qa").tap();
  await centered(page,"qa");
  await page.locator("#showAll").tap();
  await page.reload();
  await star(page,"hub").waitFor();
  assert.equal(await page.locator("[data-star][aria-pressed=true]").count(),0);
  assert.equal(requests.length,4);
});

test("缺失端点标未知，循环归属可退出，团队内搜索可主动跳到组外",async t=>{
  const agents=crew();
  agents.push({sid:"lost",name:"悬空",state:"idle",owner_sid:"missing",owner_name:"外组"});
  agents.find(a=>a.sid==="hub").owner_sid="qa";
  const {page,data,requests}=await atlas(t,agents,[mail("closed","lost","gone",{name:"悬空"})]);
  await find(page,"悬空");
  assert.equal(await page.locator("#relations button:disabled").count(),1);
  assert.match(await page.locator("#traffic .letterRow").textContent(),/身份未知/);
  assert.equal(await page.locator("#orbits .signal").count(),0);
  assert.match(await page.locator("#inspector").innerText(),/负责人 未知/);
  assert.equal(await page.locator("#orbits [data-to=lost]").count(),0);
  await find(page,"统筹");
  await page.locator("#focusTeam").click();
  assert.deepEqual(await list(page),["dev","hub","qa","watch"]);
  await page.locator("#starSearch").fill("归档");
  assert.equal(await page.locator("#starResults [data-go]").count(),0);
  await page.locator("#starSearch").fill("外组");
  assert.match(await page.locator("#starResults").innerText(),/团队外/);
  await page.locator("#starResults [role=option]").click();
  await centered(page,"other");
  await find(page,"统筹");
  await page.locator("#focusTeam").click();
  await find(page,"校验");
  await filter(page,"ownership");
  data.agents.find(a=>a.sid==="dev").owner_sid=null;
  await page.clock.fastForward(2000);
  await star(page,"dev").waitFor({state:"detached"});
  assert.deepEqual(await list(page),["hub","watch"]);
  assert.equal(await page.locator("#inspector b").count(),0);
  data.agents.find(a=>a.sid==="hub").closed_at=1;
  await page.clock.fastForward(2000);
  await star(page,"dev").waitFor();
  assert.equal(await page.locator("#mapTitle").innerText(),"协作星图");
  assert.equal(requests.length,3);
});

test("同名重建不会认领组外历史，核实只使用同 ID 的 SID，改名跟随原人",async t=>{
  const agents=crew();
  agents.push({sid:"new",name:"临时核验",state:"idle",owner_sid:"hub"});
  const old={id:"old",sender:"临时核验",name:"开发",ts:1,state:"completed",preview:"历史"};
  const fresh={...old,id:"fresh",state:"running",return_result:1,preview:"新任务"};
  const team={members:agents.filter(a=>["hub","new","dev"].includes(a.sid)),messages:[]};
  const {page,data,requests}=await atlas(t,agents,[old],320,568,q=>q.action==="team"?team:
    {...old,sender_sid:"retired",target_sid:"dev",replies:[]});
  const ids=()=>page.locator(".letterRow").evaluateAll(rows=>rows.map(e=>e.dataset.result));
  const signals=()=>page.locator("#orbits .signal").count();
  const check=page.locator("#verifyMail");
  const details=page.locator("#traffic [data-result=old]");
  assert.match(await details.innerText(),/身份待核实/);
  assert.equal(await signals(),0);
  await find(page,"开发");
  assert.equal(await hop(page,"signal","new").count(),0);
  await find(page,"new");
  assert.deepEqual(await ids(),[]);
  assert.equal(requests.length,1);
  await check.tap();
  await find(page,"hub");
  await page.locator("#focusTeam").tap();
  await check.tap();
  await page.locator("#verifyMail:enabled").waitFor();
  assert.deepEqual(await ids(),[]);
  assert.equal(await signals(),0);
  await page.locator("#showAll").tap();
  await details.tap();
  await page.locator("#traceSteps [data-message=old]").waitFor();
  await page.locator("#traceBack").tap();
  assert.match(await details.innerText(),/身份未知/);
  assert.equal(await details.getAttribute("data-from"),null);
  assert.equal(await signals(),0);
  assert.deepEqual(requests.map(q=>q.action),["state","team","status"]);
  await page.reload();
  await star(page,"new").waitFor();
  assert.match(await details.innerText(),/身份未知/);
  await find(page,"hub");
  await page.locator("#focusTeam").tap();
  assert.deepEqual(await ids(),[]);
  assert.equal(await signals(),0);
  data.flow.unshift(fresh);
  team.messages.push({id:fresh.id,sender_sid:"new",target_sid:"dev"});
  await page.clock.fastForward(2000);
  await page.waitForFunction(()=>data.flow.length===2);
  assert.deepEqual(await ids(),[]);
  await check.tap();
  await page.locator("#orbits .signal.due[data-from=new][data-to=dev]").waitFor();
  assert.deepEqual(await ids(),["fresh"]);
  assert.equal(await page.locator("#dueCount").innerText(),"1");
  await find(page,"dev");
  const incoming=hop(page,"due","new");
  assert.doesNotMatch(await incoming.innerText(),/2 条/);
  await incoming.tap();
  await centered(page,"new");
  agents.at(-1).name="换名";
  await page.clock.fastForward(2000);
  await page.locator("#inspector b:text-is('换名')").waitFor();
  assert.match(await page.locator("#traffic .pair").textContent(),/换名/);
  agents.at(-1).closed_at=1;
  agents.push({sid:"third",name:"临时核验",owner_sid:"hub",state:"idle"});
  await page.clock.fastForward(2000);
  await star(page,"third").waitFor();
  assert.deepEqual(await ids(),[]);
  assert.equal(await signals(),0);
  assert.equal(await page.locator("#dueCount").innerText(),"0");
  assert.deepEqual(requests.filter(q=>q.action!=="state").map(q=>[q.action,q.sid||q.id]),
    [["team","hub"],["status","old"],["team","hub"]]);
});

test("消息缺 ID、返回错 ID 或 SID 矛盾都不跳人，已核实的反向消息保留",async t=>{
  const unknown={sender:"开发",name:"校验",state:"completed",ts:1};
  const flow=[unknown,{...unknown,id:"bad"},{...unknown,id:"ok"},mail("qa","dev","reverse")];
  const {page,requests,data}=await atlas(t,crew(),flow,360,740,q=>
    mail("dev","qa",q.id==="bad"?"wrong":q.id,{replies:[]}));
  const route=page.locator("#orbits .signal[data-from=dev][data-to=qa]");
  assert.equal(await route.count(),0);
  assert.match(await page.locator(".letterRow:disabled").innerText(),/缺少消息 ID/);
  await page.locator(".letterRow[data-result=bad]").tap();
  await page.locator("#traceSteps .traceNotice:text-is('查询失败 · 消息 ID 不一致')").waitFor();
  await page.locator("#traceBack").tap();
  assert.equal(await route.count(),0);
  await page.locator(".letterRow[data-result=ok]").tap();
  await page.locator("#traceSteps [data-message=ok]").waitFor();
  await page.locator("#traceBack").tap();
  assert.equal(await route.count(),1);
  data.flow[2].sender_sid="other";
  await page.clock.fastForward(2000);
  await page.locator(".letterRow[data-result=ok]",{hasText:"身份冲突"}).waitFor();
  assert.equal(await route.count(),0);
  assert.equal(await page.locator("#orbits .signal[data-from=qa][data-to=dev]").count(),1);
  await find(page,"dev");
  assert.deepEqual(await page.locator(".letterRow").evaluateAll(rows=>rows.map(e=>e.dataset.result)),["reverse"]);
  assert.deepEqual(requests.map(q=>q.action),["state","status","status","state"]);
});

test("已打开详情中的回信也按本条 ID 核实，其他同名消息不随同归人",async t=>{
  const original=mail("dev","qa","task",{return_result:1,replies:["reply"]});
  const reply=mail("qa","dev","reply",{reply_to:"task",replies:[]});
  const summary=({sender_sid,target_sid,replies,...m})=>m;
  const {page,requests}=await atlas(t,crew(),[mail("closed","dev","retired"),summary(original),
    summary(reply),summary({...reply,id:"other"})],360,740,q=>q.id==="task"?original:reply);
  await find(page,"dev");
  await page.locator("#verifyMail").click();
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.result),"task");
  await page.keyboard.press("Enter");
  await page.locator("#traceSteps [data-message=reply]").locator("em:text-is('已完成')").waitFor();
  await page.locator("#traceBack").click();
  assert.equal(await page.locator("#orbits path.signal").count(),2);
  assert.equal(await page.locator(".unverified[data-result=other]").count(),1);
  await find(page,"qa");
  assert.deepEqual(await page.locator(".letterRow").evaluateAll(rows=>rows.map(e=>e.dataset.result)),["task","reply"]);
  assert.deepEqual(requests.map(q=>q.id||q.action),["state","task","reply"]);
});

test("真实摘要的同名新旧消息从冷启动就分开，巡检报告反向，成员随刷新纳入",async t=>{
  const agents=crew();
  agents.push({sid:"new",name:"临时核验",state:"idle",owner_sid:"hub"});
  const old=mail("gone","dev","old",{sender:"临时核验"});
  const fresh={...old,id:"fresh",sender_sid:"new"};
  const report=mail("watch","hub","report",{reply_to:"trigger"});
  const {page,data,requests}=await atlas(t,agents,[fresh,old,report],320,568);
  const ids=()=>page.locator(".letterRow").evaluateAll(nodes=>nodes.map(n=>n.dataset.result));
  const direction=(kind,from,to)=>page.locator('#orbits .'+kind+'[data-from="'+from+'"][data-to="'+to+'"]');
  assert.equal(await direction("signal","new","dev").count(),1);
  assert.match(await page.locator('[data-result=old]').innerText(),/身份未知/);
  assert.equal(await page.locator('[data-result=old]').getAttribute("data-from"),null);
  await find(page,"new");
  assert.deepEqual(await ids(),["fresh"]);
  await find(page,"hub");
  await page.locator("#focusTeam").tap();
  await direction("patrol","hub","watch").waitFor();
  await direction("signal","watch","hub").waitFor();
  assert.match(await page.locator("#traffic").innerText(),/巡检报告/);
  assert.deepEqual(await ids(),["fresh","report"]);
  assert(await page.locator("#verifyMail").isHidden());
  agents.push({sid:"added",name:"新增",owner_sid:"dev",state:"queued"});
  data.flow.unshift(mail("dev","added","more",{name:"新增",return_result:1,state:"queued"}));
  await page.clock.fastForward(2000);
  await direction("due","dev","added").waitFor();
  assert.deepEqual(await ids(),["more","fresh","report"]);
  assert.equal(await page.innerText("#dueCount"),"1");
  await page.reload();
  await direction("due","dev","added").waitFor();
  await direction("signal","watch","hub").waitFor();
  assert.deepEqual(await ids(),["more","fresh","report"]);
  assert(!await page.evaluate(()=>sessionStorage.getItem("atlas:"+data.cwd).includes("fresh")));
  agents.at(-1).owner_sid="other";
  await page.clock.fastForward(2000);
  await star(page,"added").waitFor({state:"detached"});
  assert.deepEqual(await ids(),["fresh","report"]);
  assert.equal(await page.innerText("#dueCount"),"0");
  assert.deepEqual(requests.map(r=>r.action),["state","state","state","state"]);
});

test("待回信图例精确定位第三条，排队回信切换方向，取消后撤边",async t=>{
  const task=mail("dev","qa","open",{state:"running",return_result:1});
  const {page,data,requests}=await atlas(t,crew(),[mail("dev","qa","done"),mail("other","hub","note"),task],360,740);
  await filter(page,"due");
  assert.equal(await page.locator(".relationRow").count(),1);
  assert.match(await page.locator(".relationRow").innerText(),/委托 · 待回信/);
  assert.doesNotMatch(await page.locator(".relationRow").innerText(),/消息|2 条/);
  await page.getByRole("button",{name:/查看待回信/}).tap();
  assert.equal(await page.locator("#dueMail").getAttribute("aria-pressed"),"true");
  assert.equal(await page.locator(".letterRow:visible").getAttribute("data-result"),"open");
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.result),"open");
  const reply=mail("qa","dev","reply",{state:"queued",reply_to:"open"});
  data.flow.unshift(reply);
  await page.clock.fastForward(2000);
  await page.locator("#orbits .due[data-from=qa][data-to=dev]").waitFor();
  assert.equal(await page.locator("#orbits .due").count(),1);
  assert.equal(await page.locator(".letterRow:visible").getAttribute("data-result"),"reply");
  reply.state="cancelled";
  await page.clock.fastForward(2000);
  await page.locator("#orbits .due").waitFor({state:"detached"});
  assert.equal(await page.innerText("#dueCount"),"0");
  await filter(page,"due");
  assert.equal(await page.locator(".relationRow").count(),0);
  assert(await page.locator("#verifyMail").isHidden());
  assert.equal(requests.length,3);
});

test("缺失端点保留已知一端，图例引导只查待回信，撤回证据或出现矛盾即撤线",async t=>{
  const sent=mail("dev","qa","wait",{state:"queued",return_result:1});
  const unknown={...sent,sender_sid:null};
  const {page,data,requests}=await atlas(t,crew(),[mail("dev","qa","done",{sender_sid:null}),unknown],
    320,568,()=>({...sent,replies:[]}));
  await find(page,"dev");
  assert.equal(await page.locator(".letterRow").count(),0);
  await find(page,"qa");
  assert.equal(await page.innerText("#dueCount"),"1");
  assert.equal(await page.locator("#orbits .signal").count(),0);
  await filter(page,"due");
  await page.locator("#verifyMail").tap();
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.result),"wait");
  await page.keyboard.press("Enter");
  await page.locator("#traceSteps [data-message=wait]").waitFor();
  await page.locator("#traceBack").tap();
  await page.locator("#orbits .due[data-from=dev][data-to=qa]").waitFor();
  assert.equal(await page.locator(".letterRow:visible").count(),1);
  data.flow[1]=sent;
  await page.clock.fastForward(2000);
  await page.waitForFunction(()=>data.flow[1].sender_sid==="dev");
  data.flow[1]=unknown;
  await page.clock.fastForward(2000);
  await page.locator("#orbits .signal").waitFor({state:"detached"});
  assert.match(await page.locator(".letterRow:visible").innerText(),/身份待核实/);
  data.flow[1]=sent;
  await page.clock.fastForward(2000);
  await page.locator("#orbits .due").waitFor();
  data.flow[1]={...sent,sender_sid:"other"};
  await page.clock.fastForward(2000);
  await page.locator("#orbits .signal").waitFor({state:"detached"});
  assert.equal(await page.locator(".letterRow:visible").count(),0);
  await page.locator("#showAll").tap();
  assert.match(await page.locator("[data-result=wait]").innerText(),/身份冲突/);
  assert.equal(await page.locator("#orbits .signal").count(),0);
  assert.deepEqual(requests.filter(q=>q.action!=="state").map(q=>q.id),["wait"]);
});

test("详情与摘要冲突撤边，重载仍隔离，重开同 ID 且双方一致才恢复",async t=>{
  const row=mail("dev","qa","disputed"),wrong={...row,sender_sid:"other"};
  let proof=wrong;
  const {page,requests}=await atlas(t,crew(),[row],360,740,()=>({...proof,replies:[]}));
  const signal=page.locator("#orbits .signal"),letter=page.locator(".letterRow");
  async function inspect(){
    await letter.tap();
    await page.locator("#traceSteps [data-message=disputed], #traceSteps .traceNotice:has-text('身份冲突')").waitFor();
    await page.locator("#traceBack").tap();
  }
  await signal.waitFor();
  await inspect();
  assert.equal(await signal.count(),0);
  await page.reload();
  await letter.getByText(/身份冲突/).waitFor();
  await find(page,"qa");
  await page.locator("#verifyMail").tap();
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.result),row.id);
  proof={...row,target_sid:null};
  await inspect();
  assert.equal(await signal.count(),0);
  proof=row;
  await inspect();
  await page.locator("#orbits .signal[data-from=dev][data-to=qa]").waitFor();
  assert.deepEqual(requests.map(q=>q.id||q.action),["state",row.id,"state",row.id,row.id]);
});

test("完整 SID 优先于置顶同名者，键盘及触摸均可选另一位",async t=>{
  const sid="abcdef0123456789".repeat(2),alias="0123456789abcdef".repeat(2);
  const {page,requests}=await atlas(t,[{sid:alias,name:sid,state:"idle",pinned:true},
    {sid,name:"东区记录",state:"running"}],[],320,568);
  const input=page.locator("#starSearch"),options=page.locator("#starResults [role=option]");
  await input.fill(" "+sid.toUpperCase()+" ");
  assert.match(await options.first().innerText(),/完整 SID/);
  assert.match(await options.last().innerText(),/名称匹配/);
  assert.deepEqual(await options.locator("code").allTextContents(),[sid,alias]);
  assert(await page.locator("#starResults").evaluate(el=>el.scrollWidth<=el.clientWidth));
  await input.press("Enter");
  await centered(page,sid);
  await input.fill(sid);
  await options.last().tap();
  await centered(page,alias);
  assert.equal(requests.length,1);
});

test("本地操作不冒充重连，繁忙状态只按原周期刷新，定位不随状态跳动",async t=>{
  const agents=crew();
  agents[1].active_id="turn";
  const {page,data,requests}=await atlas(t,agents);
  await find(page,"开发");
  const positions=()=>page.locator(".star").evaluateAll(nodes=>nodes.map(n=>n.getAttribute("transform")));
  const before=await positions();
  await page.clock.fastForward(799);
  assert.equal(requests.length,1);
  data.offline=true;
  await page.clock.fastForward(1);
  await page.locator("#netLive.lost").waitFor();
  await filter(page,"fork");
  await page.locator("#allMail").click();
  assert(await page.locator("#netLive.lost").isVisible());
  assert.equal(requests.length,2);
  data.offline=false;
  agents.find(a=>a.sid==="dev").state="unknown";
  await page.clock.fastForward(800);
  await page.locator("#netLive:not(.lost)").waitFor();
  assert.match(await page.locator("#inspector").innerText(),/未知/);
  assert.deepEqual(await positions(),before);
  assert.equal(requests.length,3);
});
