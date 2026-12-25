// Real Chromium layout, pointer, keyboard, storage, and xterm fit regression.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const serveStatic=require("./static.cjs");
const {chromium}=require("playwright");

const html=`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="/style.css"><script defer src="/vendor/xterm.js"></script><script defer src="/vendor/addon-fit.js"></script>
<script>const $=id=>document.getElementById(id)</script><script defer src="/terminal.js"></script><script defer src="/sessions.js"></script></head><body>
<aside><div class="brand">KoKoRo</div><button id="terminalsBtn"></button><button id="searchBtn"></button><input id="search"><nav id="agents"></nav><footer>状态</footer>
<button id="sidebarSizer" type="button" role="separator" aria-orientation="vertical" aria-label="调整会话栏宽度" aria-valuemin="220" aria-valuemax="520" aria-valuenow="270"></button></aside>
<main><header><button id="toggle">菜单</button><div id="current">会话</div><button id="closeSession"></button><button id="interrupt"></button><button id="reopen"></button><button id="details"></button></header><div id="console"><div id="terminal"></div><div id="termStatus"><span></span><button id="retry"></button></div></div></main>
<dialog id="dialog"></dialog></body></html>`;

test("桌面拖宽、键盘调整、双击复位、刷新记忆、窄屏沿用抽屉并重排终端",async t=>{
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const context=await browser.newContext({viewport:{width:1280,height:800}});
  const page=await context.newPage();
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  const routeStatic=route=>{
    const url=new URL(route.request().url());
    if(url.pathname==="/")return route.fulfill({contentType:"text/html",body:html});
    if(url.pathname.startsWith("/vendor/"))return route.fulfill({path:path.resolve(__dirname,"../../src/kokoro/web/static",url.pathname.slice(1)),contentType:"text/javascript"});
    return serveStatic(route,url.pathname.slice(1));
  };
  await context.route("**/*",routeStatic);
  await page.goto("http://sidebar.test/");
  await page.evaluate(()=>{
    window.WebSocket=class {
      static OPEN=1;
      readyState=1;
      constructor(){queueMicrotask(()=>this.onopen?.())}
      send(){}
      close(){this.readyState=3}
    };
    window.view=new NativeView(()=>{});
    view.open({sid:"test"},{url:"ws://sidebar.test/terminal",token:"test"});
    view.ready=true;
    view.fit();
  });
  await page.waitForFunction(()=>view.term.cols>20);
  const colsBefore=await page.evaluate(()=>view.term.cols);
  const handle=page.locator("#sidebarSizer");
  const box=await handle.boundingBox();
  await page.mouse.move(box.x+box.width/2,box.y+120);
  await page.mouse.down();
  await page.mouse.move(450,box.y+120,{steps:5});
  await page.mouse.up();
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===450);
  await page.waitForFunction(cols=>view.term.cols<cols,colsBefore);
  assert.equal(await page.evaluate(()=>localStorage.getItem("kokoro.sidebar-width")),"450");

  await page.setViewportSize({width:780,height:800});
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===360);
  assert.equal(await page.locator("aside").evaluate(node=>Math.round(node.getBoundingClientRect().width)),360);
  assert.equal(await page.evaluate(()=>localStorage.getItem("kokoro.sidebar-width")),"450");
  await page.setViewportSize({width:1280,height:800});
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===450);
  assert.equal(await page.locator("aside").evaluate(node=>Math.round(node.getBoundingClientRect().width)),450);

  const sibling=await context.newPage();
  await sibling.goto("http://sidebar.test/");
  await sibling.evaluate(()=>localStorage.setItem("kokoro.sidebar-width","420"));
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===420);
  await sibling.evaluate(()=>localStorage.setItem("kokoro.sidebar-width","450"));
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===450);
  await sibling.close();

  await handle.focus();
  await page.keyboard.press("ArrowLeft");
  assert.equal(await page.evaluate(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)),438);
  await page.keyboard.press("Shift+ArrowRight");
  assert.equal(await page.evaluate(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)),478);
  await handle.dblclick();
  assert.equal(await page.evaluate(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)),270);
  assert.equal(await page.evaluate(()=>localStorage.getItem("kokoro.sidebar-width")),"270");

  const resetBox=await handle.boundingBox();
  await page.mouse.move(resetBox.x+5,resetBox.y+140);
  await page.mouse.down();
  await page.mouse.move(390,resetBox.y+140,{steps:4});
  await page.mouse.up();
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===390);
  await page.reload();
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===390);
  await page.evaluate(()=>{
    window.WebSocket=class {static OPEN=1;readyState=1;constructor(){queueMicrotask(()=>this.onopen?.())}send(){}close(){this.readyState=3}};
    window.view=new NativeView(()=>{});view.open({sid:"test"},{url:"ws://sidebar.test/terminal",token:"test"});view.ready=true;view.fit();
  });
  await page.waitForFunction(()=>view.term.cols>20);
  const desktopMain=await page.locator("main").boundingBox();
  const desktopCols=await page.evaluate(()=>view.term.cols);
  assert.equal(desktopMain.x,390);

  await page.setViewportSize({width:390,height:800});
  await page.evaluate(()=>document.body.classList.add("collapsed"));
  assert.equal(await handle.evaluate(node=>getComputedStyle(node).display),"none");
  assert.equal(await page.locator("aside").evaluate(node=>getComputedStyle(node).position),"absolute");
  assert.equal(await page.locator("aside").evaluate(node=>Math.round(node.getBoundingClientRect().width)),282);
  assert.equal((await page.locator("main").boundingBox()).x,0);
  await page.setViewportSize({width:1280,height:800});
  await page.evaluate(()=>document.body.classList.remove("collapsed"));
  await page.waitForFunction(()=>Math.round(document.querySelector("aside").getBoundingClientRect().width)===390);
  await page.waitForFunction(cols=>view.term.cols===cols,desktopCols);

  const narrowContext=await browser.newContext({viewport:{width:390,height:800}});
  await narrowContext.route("**/*",routeStatic);
  const narrow=await narrowContext.newPage();
  await narrow.goto("http://sidebar.test/");
  await narrow.evaluate(()=>document.body.classList.add("collapsed"));
  assert.equal(await narrow.evaluate(()=>localStorage.getItem("kokoro.sidebar-width")),null);
  await narrow.setViewportSize({width:1280,height:800});
  await narrow.evaluate(()=>document.body.classList.remove("collapsed"));
  assert.equal(await narrow.locator("aside").evaluate(node=>Math.round(node.getBoundingClientRect().width)),270);
  assert.equal(await narrow.evaluate(()=>localStorage.getItem("kokoro.sidebar-width")),null);
  await narrowContext.close();
  assert.deepEqual(errors,[]);
});
