// Run via chat_checks.Chats.test_browser_focus. Temporary HTTP Space, no native sessions.
const assert=require("node:assert/strict"),{chromium}=require("playwright");
const host=process.argv[2],key=process.env.TAB_KEY;
async function exercise(browser,width){
  const mobile=width<700,ctx=await browser.newContext({viewport:{width,height:mobile?640:780},
    locale:"zh-CN",isMobile:mobile,hasTouch:mobile,colorScheme:mobile?"dark":"light"});
  const p=await ctx.newPage(),errors=[],writes=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.setDefaultTimeout(4000);
  await p.addInitScript(key=>sessionStorage.setItem("space-key",key),key);
  const request=async(data,peer=false)=>{
    const r=await ctx.request.post(host+(peer?"/peer":"/api"),{
      headers:{"X-KoKoRo":"1",...(peer?{"X-Codex-Thread":"thread-b"}:{"X-Space-Key":key})},data});
    assert.equal(r.status(),200,await r.text());
    return r.json();
  };
  const title="安装讨论 "+width;
  const {room}=await request({action:"chat-create",members:["a","b"],title});
  const post=(text,peer=false)=>request({action:"chat-send",room,text},peer);
  const root=await post("本轮目标：发起安装演练 "+width+"，核查弱网环境中自动恢复。");
  await post("「引用 #"+root.id+"」\n更正，安装失败。",true);
  for(let i=0;i<22;i++)await post("环境记录 "+i,true);
  const owner=await post("@主人 请确认本轮范围？",true);
  const ask=await post("@向导 请确认本轮演练时间 "+width);
  const seen=async()=> (await request({action:"chat-inbox",as_sid:"a"})).rooms.find(r=>r.id===room).seen;
  const before=await seen();
  p.on("request",req=>{
    if(req.url()!==host+"/api")return;
    const d=req.postDataJSON();
    if(d.mark||["chat-done","chat-topic","chat-caught"].includes(d.action))writes.push(d);
  });
  const shot=async name=>{
    assert(await p.evaluate(()=>["chFocus","cfItems"].every(id=>{
      const el=document.getElementById(id);
      return el.scrollWidth<=el.clientWidth+1&&el.clientHeight>0;
    })));
    if(process.env.WATCH_SHOTS)await p.screenshot({path:process.env.WATCH_SHOTS+"/focus-"+name+"-"+width+".png"});
  };
  await p.goto(host+"/#agent=a&view=log");
  await p.waitForSelector('#scroll[data-current="a"]');
  if(mobile)await p.click("#toggle");
  await p.click("#chatBtn");
  await p.click("#chInbox");
  await p.waitForSelector(`[data-open="${owner.id}"]`);
  await p.waitForSelector('#cfInfo button:has-text("其他消息")');
  assert.equal(await p.locator("#cfItems img").count(),0);
  await shot("inbox");
  await p.click(`[data-done="${owner.id}"]`);
  await p.waitForSelector(`[data-done="${owner.id}"]`,{state:"detached"});
  await p.waitForSelector(`[data-open="${ask.id}"]`);
  assert.equal(await p.locator(`[data-open="${owner.id}"]`).count(),0);
  await p.selectOption("#cfRoom",room);
  await p.click('[data-mode="topics"]');
  await p.click("#cfMore");
  const openCorrection=()=>p.locator("#cfItems [data-open]").filter({hasText:"安装失败"}).click();
  await openCorrection();
  await p.waitForSelector('.cf-text:has-text("发起安装演练")');
  await post("「引用 #"+root.id+"」\n我在排查连接问题。",true);
  await p.click("#cfResolve");
  await p.waitForSelector('#cfStatusText:has-text("新消息")');
  await p.click("#cfReload");
  await p.waitForSelector('.cf-text:has-text("排查连接")');
  await p.click("#cfResolve");
  await p.waitForSelector('#cfResolve:has-text("重开话题")');
  await shot("thread");
  await p.keyboard.press("Escape");
  await p.selectOption("#cfResolved","closed");
  await p.click('#cfItems [data-open]:has-text("排查连接")');
  await p.click("#cfResolve");
  await p.waitForSelector('#cfResolve:has-text("标为已解决")');
  await p.click("#cfBack");
  await p.click('[data-mode="search"]');
  await p.fill("#cfQuery","环境记录");
  await p.fill("#cfAuthor","安装检查");
  await p.click("#cfSearch button");
  await p.waitForSelector("#cfMore");
  await p.click("#cfMore");
  await p.waitForSelector('#cfItems span:text-is("环境记录 0")');
  assert.equal(await p.locator("#cfItems [data-open]").count(),22);
  await shot("search");
  await p.fill("#cfQuery","");
  await p.fill("#cfSince",String(root.id));
  await p.check("#cfMine");
  await p.click("#cfSearch button");
  await p.click(`[data-open="${owner.id}"]`);
  await p.click(`[data-respond="${owner.id}"]`);
  await p.waitForSelector("#chQuoteOpen:has-text('本轮范围')");
  await p.waitForSelector('#chRows .ch-status:has-text("自由接话")',{state:"attached"});
  const meta=await p.locator("#chRows .ch-post .ch-post-stamp").first().innerText();
  assert.match(meta, /^#\d+ · .*\d{2}:\d{2}$/);
  assert.ok(await p.locator("#chRows .ch-post .ch-post-stamp").evaluateAll(
    items=>items.every(e=>e.textContent.startsWith("#"+e.closest("[data-post]").dataset.post+" · "))));

  await p.fill("#chText","保留草稿");
  await p.click("#chCatch");
  await p.waitForSelector('#cfItems span:text-is("环境记录 21")');
  await p.click("#cfGoal");
  await p.waitForSelector(".cf-target .cf-text:has-text('自动恢复')");
  await p.click("#cfBack");
  await p.click('[data-cat="other"]');
  await p.waitForSelector('#cfItems span:has-text("环境记录")');
  await p.click("#cfCaught");
  await p.waitForSelector('[data-cat="other"] b:text-is("0")');
  await p.click("#chFocus [data-hide]");
  assert.equal(await p.inputValue("#chText"),"保留草稿");
  await p.waitForSelector("#chQuoteOpen:has-text('本轮范围')");
  if(mobile)await p.click("#chBack");
  await p.selectOption("#chWho","a");
  await p.waitForSelector("#chReadOnly:has-text('向导')",{state:"attached"});
  await p.waitForSelector(`[data-room="${room}"]`);
  writes.length=0;
  await p.click("#chInbox");
  await p.click(`[data-open="${ask.id}"]`);
  await p.waitForSelector('.cf-text:has-text("请确认")');
  assert.equal(await p.locator("#cfItems img,[data-respond],#cfResolve,[data-done],#cfCaught").count(),0);
  await p.click("#cfBack");
  await p.selectOption("#cfRoom",room);
  await p.click('[data-mode="catchup"]');
  await p.waitForSelector(`[data-open="${ask.id}"]`);
  await shot("observer");
  if(mobile){
    await p.setViewportSize({width,height:340});
    await shot("short");
    await p.setViewportSize({width,height:640});
  }
  assert.equal(await p.locator("[data-done],#cfCaught").count(),0);
  assert.equal(await seen(),before);
  await post("@向导 请确认 <img src=x onerror=alert(1)>",true);
  await p.click("#cfReload");
  await p.waitForSelector('#cfItems span:has-text("onerror")');
  assert.equal(await p.locator("#cfItems img").count(),0);
  await request({action:"chat-remove",room,members:["a"]});
  await request({action:"chat-add",room,members:["a"]});
  await p.waitForSelector("#chFocus",{state:"hidden",timeout:8000});
  assert.deepEqual(writes,[]);
  assert.deepEqual(errors,[]);
  await ctx.close();
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [1180,320])await exercise(browser,width)}
  finally{await browser.close()}
})();
