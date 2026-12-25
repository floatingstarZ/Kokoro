// Real Chromium and bundled xterm. Capture the bytes without attaching a live CLI.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function fixture(t){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage();
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  t.after(()=>assert.deepEqual(errors,[]));
  await page.setContent('<dialog id="dialog"></dialog><div id="termStatus"><span></span></div>'+
    '<button id="retry"></button><div id="terminal" style="width:800px;height:400px"></div>');
  for(const file of ["vendor/xterm.js","vendor/addon-fit.js","terminal.js"])
    await page.addScriptTag({path:path.resolve(__dirname,"../../src/kokoro/web/static",file)});
  await page.evaluate(()=>{
    window.bytes=[];
    window.WebSocket=class {
      static OPEN=1;
      readyState=1;
      send(data){if(typeof data!=="string")bytes.push(new TextDecoder().decode(data))}
      close(){this.readyState=3}
    };
    window.view=new NativeView(()=>{});
    view.open({sid:"test"},{url:"ws://test",token:"test"});
    view.ready=true;
    view.focus();
  });
  return page;
}

test("中文输入法按住 Shift 直接提交全角标点，不丢失也不重复",async t=>{
  const page=await fixture(t),k=page.keyboard;
  await k.insertText("你好");
  await k.down("Shift");
  // The IME consumes the physical Slash key. Only insertText reaches Chromium.
  await k.insertText("？");
  await k.insertText("！");
  await k.insertText("？");
  await k.up("Shift");
  await k.insertText("。");
  assert.equal(await page.evaluate(()=>bytes.join("")),"你好？！？。");
});

test("英文问号、斜线、Shift 组合键、中文组词仍使用原输入路径",async t=>{
  const page=await fixture(t),k=page.keyboard;
  await k.press("Shift+Slash");
  await k.press("Slash");
  await k.press("Shift+KeyA");
  await k.press("Shift+ArrowLeft");
  const cdp=await page.context().newCDPSession(page);
  await k.down("Shift");
  await cdp.send("Input.imeSetComposition",{text:"wen",selectionStart:3,selectionEnd:3});
  await k.insertText("问？");
  await k.up("Shift");
  await page.waitForFunction(()=>bytes.includes("问？"),null,{timeout:2000});
  assert.deepEqual(await page.evaluate(()=>bytes),["?","/","A","\x1b[1;2D","问？"]);
});
