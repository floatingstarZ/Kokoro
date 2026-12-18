// Real page and xterm, synthetic Space and terminal. No user profile or PTY.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function fixture(t,width=1180){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width,height:width===320?568:780}});
  page.setDefaultTimeout(5000);
  const sockets=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  t.after(()=>assert.deepEqual(errors,[]));
  await page.routeWebSocket("**/*",socket=>{
    const writes=[];
    sockets.push(writes);
    socket.onMessage(message=>{
      writes.push(message);
      if(writes.length===1){
        const {cols,rows}=JSON.parse(message);
        socket.send(JSON.stringify({cols,rows,ready:true}));
        socket.send(Buffer.from("KoKoRo sample"));
      }
    });
  });
  const messages=Array.from({length:44},(_,i)=>({
    id:String(i+1),sender:"user",body:"用户提问 "+i,output:"结果 "+i+" · 核对进展".repeat(8),state:"completed",ts:i+1
  }));
  await page.route("**/*",route=>{
    const req=route.request(),file=new URL(req.url()).pathname.slice(1)||"index.html";
    if(file==="api")return route.fulfill({json:{
      cwd:"/demo",timers:[],agents:[{name:"字号测试",sid:"s",state:"idle",terminal:"none"}],
      messages,terminal:{url:"ws://font.test/pty",token:"test"}
    }});
    if(!/^[\w.-]+\.(?:html|css|js)$/.test(file))return route.fulfill({status:204});
    const vendor=/^(xterm|addon-)/.test(file)?"vendor":"";
    return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",vendor,file)});
  });
  return {page,sockets};
}

test("记录字号随浏览器保留，放大不丢草稿和阅读位置，窄屏可恢复默认",async t=>{
  const {page,sockets}=await fixture(t,320);
  const size=()=>page.locator(".bubble").first().evaluate(el=>getComputedStyle(el).fontSize);
  const plus=page.getByRole("button",{name:"增大记录字号"});
  await page.goto("http://font.test/#agent=s&view=log");
  await page.fill("#prompt","保留我的草稿");
  await page.click("#fontBtn");
  await plus.click();
  assert.equal(await size(),"15px");
  assert.equal(await page.inputValue("#prompt"),"保留我的草稿");
  const area=page.locator("#scroll");
  assert(await area.evaluate(s=>s.scrollHeight-s.clientHeight-s.scrollTop<=1));
  for(const height of [726,568]){
    await page.setViewportSize({width:320,height});
    await page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok))));
    assert(await area.evaluate(s=>s.scrollHeight-s.clientHeight-s.scrollTop<=1));
  }
  const row=page.locator("article[data-record]").nth(9);
  await row.evaluate(el=>el.scrollIntoView());
  await page.locator("#latest").waitFor();
  const y=(await row.boundingBox()).y;
  await plus.click();
  assert(Math.abs((await row.boundingBox()).y-y)<2);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
  await page.reload();
  assert.equal(await size(),"16px");
  await page.click("#fontBtn");
  await page.click("#fontReset");
  assert.equal(await size(),"14px");
  assert.equal(sockets.length,0);
});

test("终端字号独立生效，仅调整行列，不断开或发送输入",async t=>{
  const {page,sockets}=await fixture(t);
  await page.goto("http://font.test/#agent=s");
  await page.waitForFunction(()=>cli.ready);
  const dimensions=()=>page.evaluate(()=>[cli.term.options.fontSize,cli.term.cols,cli.term.rows]);
  const [initial,cols,rows]=await dimensions();
  await page.click("#fontBtn");
  await page.getByRole("button",{name:"增大终端字号"}).click();
  await page.waitForFunction(([cols,rows])=>cli.term.cols<cols&&cli.term.rows<rows,[cols,rows]);
  assert.equal((await dimensions())[0],initial+1);
  assert.equal(sockets.length,1);
  assert(sockets[0].length>1);
  for(const message of sockets[0].slice(1))assert.deepEqual(Object.keys(JSON.parse(message)).sort(),["cols","rows"]);
  await page.reload();
  await page.waitForFunction(()=>cli.ready);
  assert.equal((await dimensions())[0],initial+1);
  await page.click("#fontBtn");
  await page.click("#fontReset");
  assert.equal((await dimensions())[0],initial);
});
