// Profile creation UI in an isolated browser and API fixture.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

const clean={name:"Clean",prompt:"Clean baseline",preferences:false,skills:[],mcp:[],project_docs:false,chat:false,web_search:false,model:"gpt-6-luna",effort:"high"};
const researcher={name:"Researcher",prompt:"Research carefully",preferences:true,skills:["kokoro"],mcp:["browser"],project_docs:true,chat:true,web_search:true,model:"gpt-6-luna",effort:"high"};
async function fixture(t){
  const browser=await chromium.launch(),page=await browser.newPage({viewport:{width:1100,height:760}});
  const errors=[],calls=[],agents=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket("**/*",()=>errors.push("unexpected terminal"));
  t.after(async()=>{await browser.close();assert.deepEqual(errors,[])});
  agents.push({sid:"root",name:"Root",state:"idle",terminal:"none",thread:"thread-root",profile:researcher});
  const state={cwd:"/tmp/profile-test",agents,timers:[],messages:[],supports_profiles:true,supports_memory:true,
    supports_workers:true,supports_decisions:true,session_actions:true,agent_limit:10,running_count:0,
    profiles:[clean,researcher],mcp_servers:["browser","filesystem"]};
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(file!=="api")return serveStatic(route,file);
    const body=req.postDataJSON();
    if(body.action==="state")return route.fulfill({json:state});
    calls.push(body);
    if(["create","worker"].includes(body.action)){
      const a={sid:"created",name:body.name,state:"idle",terminal:"none",profile:body.profile};agents.push(a);
      return route.fulfill({json:a});
    }
    return route.fulfill({status:400,json:{error:"unexpected API action"}});
  });
  await page.goto("https://profiles.test/#agent=root&view=log");await page.waitForSelector("#prompt");
  return {page,calls};
}
async function openCreate(page){await page.locator("[data-new]").first().click();await page.waitForSelector("#dialog[open]");}

test("Daily preserves default profile and submits existing long-memory field only when enabled",async t=>{
  const {page,calls}=await fixture(t);await openCreate(page);
  await page.fill('[name="name"]',"daily-agent");await page.click("#confirm");
  await page.waitForTimeout(30);
  assert.equal(calls.length,1);assert.equal(calls[0].action,"create");
  assert.equal(Object.hasOwn(calls[0],"profile"),false);assert.equal(Object.hasOwn(calls[0],"save_profile"),false);
  assert.equal(Object.hasOwn(calls[0],"memory"),false);
});

test("Clean exposes editable isolation and refuses long memory",async t=>{
  const {page,calls}=await fixture(t);await openCreate(page);
  await page.fill('[name="name"]',"clean-agent");await page.selectOption('[name="profile_choice"]',"0");
  assert.equal(await page.inputValue('[name="profile_prompt"]'),"Clean baseline");
  assert.ok(await page.isDisabled('[name="withMemory"]'));
  await page.click("#confirm");
  await page.waitForSelector("#dialog:not([open])",{state:"attached"});
  assert.deepEqual(calls[0].profile,clean);
  assert.equal(calls[0].memory,undefined);
  assert.ok(await page.isDisabled("#toCLI"));
});

test("edited Researcher config is sent in full and saved under a new name",async t=>{
  const {page,calls}=await fixture(t);await openCreate(page);
  await page.fill('[name="name"]',"research-agent");await page.selectOption('[name="profile_choice"]',"1");
  await page.check('[name="save_profile"]');await page.fill('[name="profile_name"]',"Field-notes");await page.fill('[name="profile_prompt"]',"Custom prompt");
  await page.fill('[name="profile_skills"]',"kokoro, kokoro-space");await page.fill('[name="profile_mcp"]',"browser");
  await page.check('[name="profile_preferences"]');await page.check('[name="profile_project_docs"]');
  await page.check('[name="profile_chat"]');await page.check('[name="profile_web_search"]');
  await page.click("#confirm");await page.waitForTimeout(30);
  assert.deepEqual(calls[0].profile,{name:"Field-notes",prompt:"Custom prompt",preferences:true,skills:["kokoro","kokoro-space"],
    mcp:["browser"],project_docs:true,chat:true,web_search:true,model:"gpt-6-luna",effort:"high"});
  assert.equal(calls[0].save_profile,true);
});

test("existing experimental Agent has a visible badge and profile inspection entry",async t=>{
  const {page}=await fixture(t);
  assert.match(await page.locator('#agents [data-sid="root"]').innerText(),/实验 · Researcher/);
  await page.locator('[data-menu="root"]').click();await page.locator('#menu [data-op="details"]').click();
  await page.getByRole("button",{name:/查看实验配置 · Researcher/}).click();
  assert.match(await page.locator("#fields").innerText(),/Research carefully.*网页搜索/s);
});

test("worker profile starts without an inherited memory or a terminal",async t=>{
  const {page,calls}=await fixture(t);
  await page.locator('[data-menu="root"]').click();
  await page.locator('#menu [data-op="worker"]').click();
  await page.fill('[name="name"]',"blind-control");
  await page.selectOption('[name="profile_choice"]',"0");
  assert.equal(await page.locator('[name="withMemory"]').count(),0);
  await page.click("#confirm");
  await page.waitForSelector("#dialog:not([open])",{state:"attached"});
  assert.equal(calls[0].action,"worker");
  assert.equal(calls[0].owner_sid,"root");
  assert.deepEqual(calls[0].profile,clean);
  assert.equal(calls[0].memory,undefined);
});

test("switching from Daily clears memory, worker and heartbeat choices",async t=>{
  const {page,calls}=await fixture(t);await openCreate(page);
  await page.fill('[name="name"]',"research-memory");
  await page.check('[name="withMemory"]');
  await page.check('[name="withHeartbeat"]');
  await page.selectOption('[name="profile_choice"]',"1");
  assert.ok(!await page.isChecked('[name="withMemory"]'));
  await page.check('[name="withMemory"]');
  assert.ok(!await page.isVisible('[name="withHeartbeat"]'));
  await page.click("#confirm");
  await page.waitForSelector("#dialog:not([open])",{state:"attached"});
  assert.deepEqual(calls[0].memory,{worker:false});
});
