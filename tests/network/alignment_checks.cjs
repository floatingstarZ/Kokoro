// Invoked by alignment_checks.py test_browser against the temporary WebServer.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
const path=require("node:path");

(async()=>{
  const browser=await chromium.launch();
  try{
    const page=await browser.newPage({viewport:{width:1180,height:800}});
    const errors=[],ops=[];
    page.on("pageerror",e=>errors.push(e.message));
    page.on("request",r=>{
      if(r.url().endsWith("/api") && r.postDataJSON().op)ops.push(r.postDataJSON().op);
    });
    page.setDefaultTimeout(6000);
    await page.routeWebSocket(/\/terminal/,ws=>ws.close());
    const shot=async name=>{
      if(process.env.ALIGNMENT_SHOTS)await page.screenshot({path:path.join(process.env.ALIGNMENT_SHOTS,name+".png")});
    };
    const click=id=>page.locator("#"+id).click();
    await page.goto(process.argv[2]+"/#key="+process.argv[3]);
    await click("toLog");
    await page.locator("#messages article").first().waitFor();
    await shot("01-records");
    await click("align");
    await page.locator("#decision").selectOption({index:2});
    await page.locator("#respondent").selectOption({label:"qa"});
    await click("previewTrial");
    await page.locator("#sendTrial").waitFor();
    assert.deepEqual(ops,["list","preview"]);
    assert.doesNotMatch(await page.innerText("#trial"),/当时原话|哨兵/);
    await shot("02-preview");
    await click("sendTrial");
    await page.locator("#revealTrial").waitFor();
    assert.equal(await page.locator("#trial dt").count(),4);
    assert.doesNotMatch(await page.innerText("#trial"),/只看移动版/);
    assert.equal(await page.locator("#trial img").count(),0);
    await click("revealTrial");
    await page.locator("#correction").waitFor();
    assert.match(await page.innerText("#trial blockquote"),/只看移动版/);
    await click("agreeTrial");
    await page.locator("#exportTrial").waitFor();
    const text="请先给出移动端布局，留白优先。";
    await page.fill("#correction",text);
    await click("correctTrial");
    await page.getByText("已保存纠正",{exact:true}).waitFor();
    await shot("03-feedback");
    await page.reload();
    await click("toLog");
    await page.locator("#messages article").first().waitFor();
    await click("align");
    await page.locator(".trialItem").click();
    await page.setViewportSize({width:360,height:720});
    assert.equal(await page.inputValue("#correction"),text);
    assert.ok(await page.locator("#trial").evaluate(el=>el.scrollWidth<=el.clientWidth));
    await shot("04-mobile");
    const [download]=await Promise.all([page.waitForEvent("download"),click("exportTrial")]);
    const file=await fs.readFile(await download.path(),"utf8");
    assert.ok(file.includes(text));
    assert.doesNotMatch(file,/onerror|哨兵|offline-ok|当时原话/);
    assert.equal(ops.filter(op=>op==="send").length,1);
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
