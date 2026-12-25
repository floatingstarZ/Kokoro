// Real Web menu and dialogs with an isolated API. No native thread or live Space.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

async function fixture(t,width=1100){
  const browser=await chromium.launch();
  const page=await browser.newPage({viewport:{width,height:740}});
  page.setDefaultTimeout(4000);
  const errors=[],calls=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket("**/*",()=>errors.push("unexpected terminal"));
  t.after(async()=>{await browser.close();assert.deepEqual(errors,[])});
  const agent=(sid,name,extra={})=>({sid,name,state:"idle",thread:"t-"+sid,terminal:"attached",...extra});
  const memory={effort:"high",count:3};
  const agents=[
    agent("root","本体",{memory,active_id:"turn",state:"running"}),
    agent("other","普通"),
    agent("peer","同级",{memory,parent_sid:"root",parent_name:"本体"}),
    agent("worker","执行",{memory,owner_sid:"root"}),
    agent("goal","目标",{memory,decision_sid:"root"}),
    agent("plan","有目标",{memory,goal:{paused:true}}),
    agent("watch","巡检",{memory,patrol_sid:"goal"}),
    agent("old","归档",{memory,closed_at:1,state:"closed"}),
    agent("long","M".repeat(32),{memory})
  ];
  const state={cwd:"/test",agents,timers:[],messages:[],session_actions:true,supports_memory:true,
    supports_decisions:true,supports_workers:true,agent_limit:10,running_count:1};
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const body=req.postDataJSON();
    if(body.action==="state")return route.fulfill({json:state});
    calls.push(body);
    if(body.action==="fork_points")return route.fulfill({json:[
      {turn:"latest",ts:20,preview:"最近一轮"},{turn:"first",ts:10,preview:"第一轮"}
    ]});
    if(!["incarnate","fork"].includes(body.action))return route.fulfill({status:400,json:{error:"意外请求"}});
    if(body.new_name==="冲突")return route.fulfill({status:409,json:{error:"该名称或会话目录已被使用"}});
    if(body.new_name==="无记录")return route.fulfill({status:400,json:{error:"本体还没有已完成轮次"}});
    if(body.new_name==="缺失")return route.fulfill({json:{}});
    const child=agent(body.sid==="child"?"next":"child",body.new_name,{parent_sid:body.sid,parent_name:body.name,
      memory:body.action==="incarnate"?{source:body.sid,effort:"high"}:null});
    agents.push(child);
    return route.fulfill({json:{sid:child.sid}});
  });
  await page.goto("https://incarnate.test/#agent=other&view=log");
  await page.waitForSelector("#prompt");
  if(width<=740)await page.click("#toggle");
  const menu=async sid=>page.click('[data-menu="'+sid+'"]');
  return {page,calls,menu};
}

test("开放中的独立记忆本体可再次分身，普通会话、下属、目标和归档会话不可用",async t=>{
  const {page,menu,calls}=await fixture(t);
  for(const sid of ["root","peer","other","worker","goal","plan","watch","old"]){
    if(sid==="old")await page.click("#archiveTitle");
    await menu(sid);
    const option=page.locator('#menu [data-op="incarnate"]');
    assert.equal(await option.count(),Number(["root","peer"].includes(sid)),sid);
    assert.equal(await page.innerText('#menu [data-op="fork"]'),"分叉 Fork");
    await page.keyboard.press("Escape");
  }
  assert.deepEqual(calls,[]);
});

test("从非当前本体分身，只提交来源和新名称，清除筛选并选中平级分身",async t=>{
  const {page,menu,calls}=await fixture(t);
  await page.click("#searchBtn");
  await page.fill("#search","本体");
  await menu("root");
  await page.getByRole("button",{name:"分身",exact:true}).click();
  assert.match(await page.innerText("#title"),/本体/);
  assert.match(await page.innerText("#fields"),/平级.*来源.*原生上下文.*最近已完成/s);
  assert.match(await page.innerText("#fields"),/独立.*私有记忆.*私人笔记.*定时.*权限.*Worker/s);
  assert.equal(await page.locator("#fields select").count(),0);
  await page.fill('[name="new_name"]',"  漫游  ");
  await page.click("#confirm");
  await page.waitForSelector('#agents > .node > .agent-row.active [data-sid="child"]');
  assert.deepEqual(calls,[{action:"incarnate",sid:"root",name:"本体",new_name:"漫游",cwd:"/test"}]);
  assert.equal(await page.inputValue("#search"),"");
  assert.equal(await page.innerText('#agents [data-sid="child"] .origin'),"分叉自 本体");
  assert.equal(await page.locator('#agents [data-memory="child"]').count(),1);
  await page.click('[data-fold="root"]');
  assert.ok(await page.isVisible('#agents [data-sid="child"]'));
  await page.click('#current .parentLink[data-sid="root"]');
  await page.waitForSelector('#agents .active [data-sid="root"]');
});

test("有 parent_sid 的本体连续分身，两代都平级，保留各自的直接来源与记忆入口",async t=>{
  const {page,menu,calls}=await fixture(t);
  const create=async(sid,name,new_name,child)=>{
    await menu(sid);
    await page.click('[data-op="incarnate"]');
    await page.fill('[name="new_name"]',new_name);
    await page.click("#confirm");
    await page.waitForSelector('#agents > .node > .agent-row.active [data-sid="'+child+'"]');
    assert.deepEqual(calls.at(-1),{action:"incarnate",sid,name,new_name,cwd:"/test"});
    assert.equal(await page.innerText('#current .parentLink[data-sid="'+sid+'"]'),name);
    assert.equal(await page.innerText('#agents [data-sid="'+child+'"] .origin'),"分叉自 "+name);
  };
  await create("peer","同级","漫游","child");
  await create("child","漫游","远行","next");
  assert.equal(calls.length,2);
  for(const sid of ["peer","child","next"]){
    assert.equal(await page.locator('#agents [data-memory="'+sid+'"]').count(),1);
  }
  await page.click('[data-fold="child"]');
  assert.ok(await page.isVisible('#agents [data-sid="next"]'));
  await page.click('#current .parentLink[data-sid="child"]');
  await page.waitForSelector('#current .parentLink[data-sid="peer"]');
});

test("窄屏校验空白、同名与后端错误，保留名称和原选择，允许修改重试",async t=>{
  const {page,menu,calls}=await fixture(t,320);
  await menu("long");
  await page.click('[data-op="incarnate"]');
  const input=page.locator('#fields [name="new_name"]');
  for(const [name,error] of [["  ","请输入分身名称"],[" 同级 ","此名称已存在"],["归档","此名称已存在"],
      ["冲突","该名称或会话目录已被使用"],["无记录","本体还没有已完成轮次"],["缺失","未收到独立的分身编号"]]){
    await input.fill(name);
    await page.click("#confirm");
    await page.locator("#error").filter({hasText:error}).waitFor();
    assert.equal(await input.inputValue(),name);
    assert.equal(await page.evaluate(()=>selected),"other");
    assert.ok(await page.isEnabled("#confirm"));
    assert.ok(await page.evaluate(()=>$("dialog").scrollWidth<=$("dialog").clientWidth));
  }
  assert.deepEqual(calls.map(x=>x.new_name),["冲突","无记录","缺失"]);
  await input.fill("重试");
  await page.click("#confirm");
  await page.waitForFunction(()=>current()?.sid==="child");
  assert.deepEqual(calls.at(-1),{action:"incarnate",sid:"long",name:"M".repeat(32),new_name:"重试",cwd:"/test"});
});

test("取消分身无请求，原 Fork 仍可选择较早的轮次并保留子级展示",async t=>{
  const {page,menu,calls}=await fixture(t);
  await menu("root");
  await page.click('[data-op="incarnate"]');
  await page.click("#cancel");
  assert.deepEqual(calls,[]);
  await menu("root");
  await page.click('[data-op="fork"]');
  await page.selectOption('[name="last_turn_id"]',"first");
  await page.fill('[name="new_name"]',"分支");
  await page.click("#confirm");
  await page.waitForSelector('#agents .branches .active [data-sid="child"]');
  assert.deepEqual(calls,[{action:"fork_points",sid:"root",cwd:"/test"},
    {action:"fork",sid:"root",name:"本体",new_name:"分支",last_turn_id:"first",cwd:"/test"}]);
});
