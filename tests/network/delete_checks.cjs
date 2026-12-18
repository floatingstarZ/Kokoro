// Isolated real terminals. dev has a running and a queued turn, qa is idle.
const {chromium}=require("playwright"),assert=require("node:assert/strict");

(async()=>{
  const browser=await chromium.launch();
  try{
    const p=await browser.newPage(),errors=[],deletions=[];
    p.setDefaultTimeout(10000);
    p.on("pageerror",e=>errors.push(e.message));
    p.on("request",r=>{
      if(!r.url().endsWith("/api"))return;
      const req=r.postDataJSON();
      if(["close","delete"].includes(req.action))deletions.push(req.action);
    });
    await p.goto(process.argv[2]+"/#key="+process.env.TAB_KEY);
    const open=async name=>{
      await p.getByRole("button",{name:"会话操作 "+name}).click();
      await p.click("#menu [data-op=delete]");
      assert.equal(await p.innerText("#title"),"删除「"+name+"」？");
    };
    // Another client renames a running session while its delete dialog is open.
    await p.waitForFunction(()=>current()?.name==="dev"&&cli.ready);
    await open("dev");
    await p.evaluate(async()=>{
      window.originalSocket=cli.socket;
      const {sid,name}=current();
      await api({action:"rename",sid,name,new_name:"build"});
    });
    const conflict=p.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().action==="delete");
    await p.click("#confirm");
    const response=await conflict;
    assert.equal(response.status(),409);
    assert.equal((await response.json()).code,"conflict");
    await p.locator("#error").filter({hasText:"会话名称已变化"}).waitFor();
    await p.click("#cancel");
    await p.waitForFunction(()=>current()?.name==="build"&&current().active_id&&current().queued===1);
    assert(await p.evaluate(()=>cli.ready&&cli.socket===window.originalSocket));
    for(const name of ["build","qa"]){
      await p.waitForFunction(n=>current()?.name===n&&cli.ready,name);
      await open(name);
      assert.equal(await p.innerText("#confirm"),name==="build"?"中断并删除":"确认删除");
      await p.click("#cancel");
      assert(await p.evaluate(n=>current().name===n&&cli.ready,name));
      await open(name);
      await p.click("#confirm");
      await p.waitForSelector("#dialog",{state:"hidden"});
    }
    await p.waitForSelector("#welcome");
    assert.deepEqual(deletions,["delete","delete","delete"]);
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
