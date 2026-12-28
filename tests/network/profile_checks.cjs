// Profile creation UI in an isolated browser and API fixture.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

const clean={name:"Clean",prompt:"Clean baseline",preferences:false,skills:[],mcp:[],project_docs:false,chat:false,web_search:false,model:"gpt-6-luna",effort:"high"};
const researcher={name:"Researcher",prompt:"Research carefully",preferences:true,skills:["kokoro"],mcp:["browser"],project_docs:true,chat:true,web_search:true,model:"gpt-6-luna",effort:"high"};
const schema={
  fields:{
    cap:{label:"Turn Limit",group:"Limits",default:4,min:0,max:12},
    note:{label:"附加指令",group:"Limits",default:"原始值",help:"每行一条"},
    history:{label:"历史",group:"Context",default:"auto",choices:["auto","fresh","retain"]},
    tools:{label:"工具",group:"Context",default:"auto",choices:["auto","none","native"]},
    memory:{label:"KoKoRo Private Memory",group:"Context",default:false,help:"空白记忆"},
    extra:{label:"附加开关",group:"Limits",default:true},
  },
  skills:["kokoro-space","local-skill"],mcp:["local-mcp","m".repeat(76)],
  fixed:{"执行目录":"独立目录","权限上限":"read-only","凭据策略":"仅限名称 <隔离>"}
};
const defaults=Object.fromEntries(Object.entries(schema.fields).map(([k,f])=>[k,f.default]));
const modernClean={...clean,history:"fresh",tools:"none",cap:0,note:"",extra:false};
const modernResearch={...researcher,history:"retain",memory:true};
async function fixture(t,modern=false){
  const browser=await chromium.launch(),page=await browser.newPage({viewport:{width:1100,height:760}});
  const errors=[],calls=[],agents=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.routeWebSocket("**/*",()=>errors.push("unexpected terminal"));
  t.after(async()=>{await browser.close();assert.deepEqual(errors,[])});
  agents.push({sid:"root",name:"Root",state:"idle",terminal:"none",thread:"thread-root",profile:researcher});
  const state={cwd:"/tmp/profile-test",agents,timers:[],messages:[],supports_profiles:true,supports_memory:true,
    supports_workers:true,supports_decisions:true,session_actions:true,agent_limit:10,running_count:0,
    profiles:[clean,researcher],mcp_servers:["browser","filesystem"]};
  if(modern){
    state.profile_schema=schema;
    state.profiles=[modernClean,{...modernResearch,internal:"not-for-export"}];
    agents[0].profile=state.profiles[1];
    await page.addInitScript(()=>Object.defineProperty(navigator,"clipboard",{
      value:{writeText:async text=>{window.copied=text}}
    }));
  }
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
  assert.match(await page.locator('#agents [data-sid="root"]').innerText(),/Profile · Researcher/);
  await page.locator('[data-menu="root"]').click();await page.locator('#menu [data-op="details"]').click();
  await page.getByRole("button",{name:/View Profile · Researcher/}).click();
  assert.match(await page.locator("#fields").innerText(),/Research carefully.*Web Search/s);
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

async function submit(page){
  await page.click("#confirm");
  await page.waitForSelector("#dialog:not([open])",{state:"attached"});
}
async function copied(page){
  await page.click("#profileCopy");
  await page.waitForFunction(()=>window.copied);
  return JSON.parse(await page.evaluate(()=>window.copied));
}
async function checkWidth(page){
  const overflow=await page.locator("#dialog,#modal,#fields,.profileOptions,.profileGroup,.profileSummary").evaluateAll(
    els=>els.filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.id||el.className));
  assert.deepEqual(overflow,[]);
}

test("schema groups preserve false, zero and empty overrides, reset and submit typed fields on Clean",async t=>{
  const {page,calls}=await fixture(t,true);await openCreate(page);
  await page.fill('[name="name"]',"typed-agent");await page.check('[name="withMemory"]');
  await page.check('[name="withHeartbeat"]');
  await page.selectOption('[name="profile_choice"]',"0");
  assert.ok(!await page.isVisible('[name="withMemory"]'));
  assert.ok(!await page.isVisible('#memoryFields'));
  assert.deepEqual(await page.locator("#profileForm details").evaluateAll(ds=>ds.map(d=>[d.firstElementChild.textContent,d.open])),
    [["Context",true],["Limits",false],["Runtime Constraints",false]]);
  assert.equal(await page.inputValue('[name="profile_history"]'),"fresh");
  assert.equal(await page.inputValue('[name="profile_tools"]'),"none");
  assert.equal(await page.inputValue('[name="profile_note"]'),"");
  assert.equal(await page.inputValue('[name="profile_cap"]'),"0");
  assert.ok(!await page.isChecked('[name="profile_extra"]'));
  await page.check('[name="profile_memory"]');
  await page.fill('[name="profile_prompt"]',"edited");
  await page.click("#profileReset");
  assert.ok(!await page.isChecked('[name="profile_memory"]'));
  assert.equal(await page.inputValue('[name="profile_prompt"]'),clean.prompt);
  await page.check('[name="profile_memory"]');
  await page.selectOption('[name="profile_history"]',"retain");
  await page.selectOption('[name="profile_tools"]',"native");
  await page.locator("summary",{hasText:"Limits"}).click();
  await page.fill('[name="profile_cap"]',"13");
  await page.click("#confirm");assert.equal(calls.length,0);
  await page.fill('[name="profile_cap"]',"6");
  await page.fill('[name="profile_note"]',"一\n二");
  await page.check('[name="profile_extra"]');
  await page.getByRole("button",{name:"local-skill"}).click();
  await page.fill('[name="profile_mcp"]',"manual");
  await page.getByRole("button",{name:"local-mcp"}).click();
  assert.equal(await page.inputValue('[name="profile_mcp"]'),"manual, local-mcp");
  await page.getByRole("button",{name:"local-mcp"}).click();
  await submit(page);
  assert.deepEqual(calls[0].profile,{...clean,history:"retain",tools:"native",memory:true,extra:true,cap:6,note:"一\n二",
    skills:["local-skill"],mcp:["manual"]});
  assert.ok(!Object.hasOwn(calls[0],"memory"));
});

test("schema JSON only contains known profile fields, validates imports and saves edits",async t=>{
  const {page,calls}=await fixture(t,true);await openCreate(page);
  await page.fill('[name="name"]',"json-agent");
  await page.selectOption('[name="profile_choice"]',"1");
  const original={...defaults,...modernResearch};
  assert.deepEqual(await copied(page),original);
  await page.click("#profileEdit");
  assert.deepEqual(JSON.parse(await page.inputValue("#profileJSON")),original);
  const edited={...original,name:"Notes",history:"fresh",tools:"native",memory:false,cap:9,note:"new",prompt:"Imported"};
  for(const bad of ["{",...[{cap:1.5},{cap:-1},{memory:"false"},{history:"invented"},{mcp:[{}]},{token:"ignored"}]
    .map(x=>JSON.stringify({...edited,...x}))]){
    await page.fill("#profileJSON",bad);await page.click("#profileApply");
    assert.ok(await page.isVisible("#profileJSON"));
    assert.ok(await page.textContent("#error"));
  }
  await page.fill("#profileJSON",JSON.stringify(edited));
  await page.click("#confirm");assert.equal(calls.length,0);
  await page.click("#profileApply");
  assert.equal(await page.inputValue('[name="profile_prompt"]'),"Imported");
  assert.equal(await page.inputValue('[name="profile_history"]'),"fresh");
  assert.ok(!await page.isChecked('[name="profile_memory"]'));
  await page.check('[name="save_profile"]');
  await page.fill('[name="profile_name"]',"Saved");
  await submit(page);
  assert.deepEqual(calls[0].profile,{...edited,name:"Saved"});
  assert.equal(calls[0].save_profile,true);
  assert.ok(!Object.hasOwn(calls[0],"memory"));
});

test("schema detail and narrow editor show fixed boundaries without horizontal overflow",async t=>{
  const {page}=await fixture(t,true);
  await page.locator('[data-menu="root"]').click();await page.locator('#menu [data-op="details"]').click();
  await page.getByRole("button",{name:/View Profile/}).click();
  await page.setViewportSize({width:340,height:620});
  const text=await page.locator(".profileSummary").innerText();
  for(const v of ["retain","KoKoRo Private Memory","true","原始值","Turn Limit","Runtime Constraints","read-only","仅限名称 <隔离>"])assert.ok(text.includes(v),v);
  assert.ok((await page.locator(".profileKey").allTextContents()).includes("history"));
  assert.deepEqual(await copied(page),{...defaults,...modernResearch});
  await checkWidth(page);
  await page.click("#cancel");
  await page.setViewportSize({width:1100,height:760});await openCreate(page);
  await page.selectOption('[name="profile_choice"]',"1");
  await page.setViewportSize({width:340,height:620});
  await page.locator("summary",{hasText:"Limits"}).click();
  await page.locator("summary",{hasText:"Runtime Constraints"}).click();
  await checkWidth(page);
  await page.click("#profileEdit");await checkWidth(page);
});

test("schema Daily restores the independent long-memory API after leaving an experiment",async t=>{
  const {page,calls}=await fixture(t,true);await openCreate(page);
  await page.fill('[name="name"]',"daily-memory");
  await page.selectOption('[name="profile_choice"]',"1");
  await page.selectOption('[name="profile_choice"]',"daily");
  await page.check('[name="withMemory"]');
  await page.fill('[name="identity"]',"Daily role");
  await submit(page);
  assert.equal(calls[0].profile,undefined);
  assert.equal(calls[0].save_profile,undefined);
  assert.deepEqual(calls[0].memory,{worker:true,source:null,identity:"Daily role",effort:"high",heartbeat:0});
});

test("schema Worker accepts a legacy profile JSON and clipboard denial leaves a selectable fallback",async t=>{
  const {page,calls}=await fixture(t,true);
  await page.locator('[data-menu="root"]').click();await page.locator('#menu [data-op="worker"]').click();
  await page.fill('[name="name"]',"independent-worker");
  await page.selectOption('[name="profile_choice"]',"1");
  await page.evaluate(()=>navigator.clipboard.writeText=async()=>{throw Error("denied")});
  await page.click("#profileCopy");
  const selected=await page.locator("#profileJSON").evaluate(el=>el.value.slice(el.selectionStart,el.selectionEnd));
  assert.deepEqual(JSON.parse(selected),{...defaults,...modernResearch});
  await page.fill("#profileJSON",JSON.stringify(clean));
  await page.click("#profileApply");
  await page.check('[name="profile_memory"]');
  await submit(page);
  assert.equal(calls[0].action,"worker");
  assert.deepEqual(calls[0].profile,{...clean,...defaults,memory:true});
  assert.ok(!Object.hasOwn(calls[0],"memory"));
});
