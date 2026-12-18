// Real Web service, two different authors now called dev, one renamed.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");

(async()=>{
  const browser=await chromium.launch();
  try{
    const p=await browser.newPage({viewport:{width:1100,height:760}});
    p.setDefaultTimeout(8000);
    const errors=[];
    let requests=0;
    p.on("pageerror",e=>errors.push(e.message));
    p.on("request",r=>{if(r.url().endsWith("/api")&&r.postDataJSON().action==="preferences")requests++});
    await p.goto(process.argv[2]+"/#key="+process.env.TAB_KEY);
    await p.click("#toLog");
    await p.fill("#prompt","保留草稿");
    assert.equal(requests,0);
    await p.click("#preferencesBtn");
    await p.waitForSelector("#prefList .prefRow");
    assert.equal(await p.locator(".prefRow").count(),3);
    assert.equal(await p.locator(".prefGroup").count(),2);
    assert.equal(await p.locator("#prefList img").count(),0);
    assert.match(await p.innerText("#prefList"),/<img src=x>/);
    const labels=await p.locator("#prefAuthor option").allTextContents();
    assert(labels.slice(1).every(s=>s.startsWith("dev · ")));
    assert.notEqual(labels[1],labels[2]);
    for(const width of [1100,320]){
      await p.setViewportSize({width,height:740});
      assert(await p.locator("#dialog").evaluate(d=>d.scrollWidth<=d.clientWidth));
      if(process.env.TAB_SHOTS)await p.screenshot({path:path.join(process.env.TAB_SHOTS,"notes-"+width+".png")});
    }
    await p.fill("#prefQuery","原型");
    assert.equal(await p.locator(".prefRow").count(),1);
    await p.selectOption("#prefAuthor","f".repeat(32));
    assert.match(await p.innerText("#prefList"),/没有匹配/);
    await p.fill("#prefQuery","");
    assert.equal(await p.locator(".prefRow").count(),1);
    assert.equal(requests,1);
    await Promise.all([p.waitForResponse(r=>r.url().endsWith("/api")&&r.request().postDataJSON().action==="preferences"),p.click("#prefRefresh")]);
    await p.waitForSelector("#prefRefresh:enabled");
    assert.equal(await p.inputValue("#prefAuthor"),"f".repeat(32));
    assert.equal(requests,2);
    await p.click("#cancel");
    assert.equal(await p.inputValue("#prompt"),"保留草稿");
    await p.click("#toggle");
    await p.click("#preferencesBtn");
    await p.waitForSelector("#prefList .prefRow");
    assert.equal(await p.locator(".prefRow").count(),3);
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
