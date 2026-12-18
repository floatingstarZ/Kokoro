// From repository root. Drive real WebServer + Space with synthetic native notifications.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const {once}=require("node:events");
const {chromium}=require("playwright");

test("星图展开后读取原生事件，新建、并行、嵌套、结束、收起",async t=>{
  const server=spawn(process.env.PYTHON||"nightly/.venv/bin/python",
    ["-B",path.join(__dirname,"subagent_checks.py"),"--demo"],
    {cwd:process.cwd(),stdio:["pipe","pipe","inherit"]});
  t.after(()=>server.stdin.end());
  const lines=createInterface({input:server.stdout});
  const {url,key}=JSON.parse((await once(lines,"line"))[0]);
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:1216,height:760}});
  page.setDefaultTimeout(5000);
  const errors=[],requests=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("websocket",()=>errors.push("unexpected terminal"));
  page.on("request",r=>{if(r.url()===url+"/api")requests.push(r.postDataJSON())});
  if(key)await page.addInitScript(k=>sessionStorage.setItem("space-key",k),key);
  const shot=async name=>{
    if(process.env.SUBAGENT_SHOTS)await page.screenshot({path:path.join(process.env.SUBAGENT_SHOTS,name+".png")});
  };
  await page.goto(url+"/#network");
  await page.locator('[data-star="dev"] .core').click();
  assert(requests.every(r=>!r.subagents));
  await page.locator("#toggleNative").click();
  await page.locator(".netEmpty").waitFor();
  server.stdin.write("one\n");
  await page.locator('.nativeNode[data-state="running"]').waitFor();
  await shot("01-one");
  server.stdin.write("parallel\n");
  await page.locator(".nativeEdge").nth(2).waitFor({state:"attached"});
  assert.equal(await page.locator('.nativeNode[data-state="running"]').count(),3);
  assert.equal(await page.locator('.nativeEdge[data-from="dev"]').count(),2);
  await shot("02-parallel");
  server.stdin.write("finish\n");
  await page.locator('.nativeNode[data-state="failed"]').waitFor();
  assert.equal(await page.locator('.nativeNode[data-state="completed"]').count(),2);
  assert.equal(await page.locator(".nativeChange").count(),6);
  assert(!(await page.content()).includes("SENSITIVE_MARKER"));
  await shot("03-finish");
  await page.setViewportSize({width:360,height:720});
  await shot("04-mobile");
  server.stdin.write("wide\n");
  await page.locator("[data-locate]").nth(23).waitFor();
  const last=page.locator("[data-locate]").last();
  const id=await last.getAttribute("data-locate");
  await last.click();
  const tag=await page.locator(`[data-native="${id}"] .starName`).boundingBox();
  assert(tag.height>14&&tag.x>0&&tag.x+tag.width<360);
  await page.locator("#fit").click();
  await page.locator("#toggleNative").click();
  await page.locator(".ownership").waitFor();
  assert.equal(await page.locator(".nativeNode").count(),0);
  assert.equal(await page.locator("#orbits .fork").count(),1);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert(requests.every(r=>r.action==="state"&&r.panel==="network"));
  assert(requests.some(r=>r.subagents==="dev"));
  assert.deepEqual(errors,[]);
});
