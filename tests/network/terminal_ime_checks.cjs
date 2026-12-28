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

test("输入法 229 按下后延迟提交，首个问号立即送达，连按不漏不重",async t=>{
  const page=await fixture(t),k=page.keyboard;
  const ime=type=>page.evaluate(type=>new Promise(resolve=>{
    view.term.textarea.dispatchEvent(new KeyboardEvent(type,{
      key:"Process",code:"Slash",keyCode:229,shiftKey:true,bubbles:true,composed:true
    }));
    // Let xterm's deferred textarea comparison run before the native commit.
    setTimeout(resolve,0);
  }),type);
  await k.down("Shift");
  await ime("keydown");
  await k.insertText("？");
  assert.deepEqual(await page.evaluate(()=>bytes),["？"]);
  await ime("keyup");
  await ime("keydown");
  await k.insertText("？");
  await k.insertText("？");
  await ime("keyup");
  await k.up("Shift");
  await k.type("abc123");
  await k.press("Backspace");
  await k.press("Enter");
  assert.equal(await page.evaluate(()=>bytes.join("")),"？？？abc123\x7f\r");
});

test("229 同轮提交、组词后立即另交问号，均只输出一次且顺序不变",async t=>{
  const page=await fixture(t);
  const output=await page.evaluate(async()=>{
    const el=view.term.textarea;
    const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
    const key=type=>el.dispatchEvent(new KeyboardEvent(type,{key:"Process",keyCode:229,bubbles:true}));
    // Replay WebKit's cancelable direct commit within the same event loop turn.
    function commit(){
      const init={inputType:"insertText",data:"？",bubbles:true,composed:true};
      if(!el.dispatchEvent(new InputEvent("beforeinput",{...init,cancelable:true})))return;
      el.value+=init.data;
      el.dispatchEvent(new InputEvent("input",init));
    }
    key("keydown");
    commit();
    key("keyup");
    commit(); // Key release can precede the deferred textarea comparison.
    await tick();
    el.dispatchEvent(new CompositionEvent("compositionstart"));
    el.value+="问";
    el.dispatchEvent(new CompositionEvent("compositionend",{data:"问"}));
    commit();
    await tick();
    return bytes.join("");
  });
  assert.equal(output,"？？问？");
});

test("不接管组词中、不可取消、已处理或非直接输入的问号",async t=>{
  const page=await fixture(t);
  const result=await page.evaluate(()=>{
    const el=view.term.textarea;
    const probe=options=>el.dispatchEvent(new InputEvent("beforeinput",{
      inputType:"insertText",data:"？",cancelable:true,...options
    }));
    const untouched=[probe({isComposing:true}),probe({cancelable:false}),
      probe({inputType:"insertFromPaste"}),probe({inputType:"insertFromComposition"})];
    el.dispatchEvent(new KeyboardEvent("keypress",{charCode:0xff1f,key:"？",bubbles:true}));
    untouched.push(probe({}));
    return {untouched,bytes};
  });
  assert.deepEqual(result,{untouched:[true,true,true,true,true],bytes:["？"]});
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
