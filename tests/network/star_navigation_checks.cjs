// node --test tests/network/star_navigation_checks.cjs. Synthetic snapshots only.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function atlas(t,agents,flow=[],width=1280,height=800){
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
      requests.push(route.request().postDataJSON());
      if(data.offline)return route.abort();
      return route.fulfill({json:data});
    }
    if(!["index.html","style.css","terminal.js","app.js","api.js","sessions.js","collaboration.js","network.js"].includes(file))
      return route.fulfill({status:204});
    return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
  });
  t.after(()=>{
    assert.deepEqual(errors,[]);
    assert(requests.every(b=>b.action==="state"&&b.panel==="network"&&b.flow&&!b.sid&&!b.subagents));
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
const mail=(sender,name,id,extra={})=>({id,sender,name,state:"completed",ts:1,preview:"模拟",...extra});

test("每种关系都有方向，复合边、反向消息与待回信可分别定位",async t=>{
  const {page,requests}=await atlas(t,crew(),[
    mail("统筹","开发","old"),mail("统筹","开发","ask",{return_result:1,state:"running"}),
    mail("开发","统筹","reverse"),mail("巡检","统筹","report",{reply_to:"check"}),
    mail("统筹","并行","void",{state:"cancelled"}),mail("外组","开发","timer",{timer_id:"t"}),
    mail("user","开发","direct")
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
  await hop(page,"ownership","qa").focus();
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
    mail("开发","校验","internal"),mail("外组","校验","external")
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
  const {page,data,requests}=await atlas(t,agents,[mail("归档","悬空","gone")]);
  await find(page,"悬空");
  assert.equal(await page.locator("#relations button:disabled").count(),2);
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
