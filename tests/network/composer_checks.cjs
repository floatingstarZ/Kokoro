// Isolated tab storage and record composer. No live sessions or network.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const serveStatic=require("./static.cjs");

async function fixture(t){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const context=await browser.newContext({viewport:{width:320,height:568}});
  const lab={cwd:"/demo",sent:[],errors:[],fail:false};
  context.setDefaultTimeout(5000);
  context.on("page",p=>p.on("pageerror",e=>lab.errors.push(e.message)));
  await context.routeWebSocket("**/*",()=>lab.errors.push("unexpected terminal"));
  await context.route("**/*",route=>{
    const r=route.request(),file=new URL(r.url()).pathname.slice(1)||"index.html";
    if(file==="xterm.js")return route.fulfill({path:require("node:path").join(__dirname,"../../src/kokoro/web/static/vendor/xterm.js")});
    if(file!=="api")return serveStatic(route,file);
    const body=r.postDataJSON();
    if(body.action==="state")return route.fulfill({json:{
      cwd:lab.cwd,agents:["a","b"].map(sid=>({sid,name:sid,state:"idle",thread:sid,terminal:"attached"})),
      messages:[],timers:[],alignment:true,running_count:0,agent_limit:20
    }});
    lab.sent.push(body);
    return route.fulfill({status:lab.fail?503:200,json:lab.fail?{error:"未知结果"}:{}});
  });
  t.after(()=>assert.deepEqual(lab.errors,[]));
  lab.open=async()=>{
    const p=await context.newPage();
    await p.goto("https://composer.test/#agent=a&view=log");
    await p.waitForSelector("#prompt");
    return p;
  };
  return lab;
}
async function reload(p){
  await p.reload();
  await p.waitForSelector("#prompt");
}

test("不同会话草稿刷新恢复，新标签不继承，成功后清空",async t=>{
  const lab=await fixture(t),p=await lab.open();
  await p.fill("#prompt","A 的草稿");
  await p.evaluate(()=>choose("b"));
  await p.fill("#prompt","B\n第二行");
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),"B\n第二行");
  assert.equal(await p.locator('[data-sid="a"] .hasDraft').count(),1);
  const popup=p.context().waitForEvent("page");
  await p.evaluate(()=>openTab("a",0,false));
  const q=await popup;
  await q.waitForSelector("#prompt");
  assert.equal(await q.inputValue("#prompt"),"");
  await p.evaluate(()=>choose("a"));
  assert.equal(await p.inputValue("#prompt"),"A 的草稿");
  await p.click("#send");
  await p.waitForFunction(()=>!$("prompt").value);
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),"");
  assert.deepEqual(lab.sent.map(m=>m.text),["A 的草稿"]);
  lab.cwd="/different";
  await reload(p);
  assert.equal(await p.locator(".hasDraft").count(),0);
});

test("结果未确认时刷新不会把已尝试投递的内容当新草稿",async t=>{
  const lab=await fixture(t),p=await lab.open();
  lab.fail=true;
  await p.fill("#prompt","请勿重复派工");
  await p.click("#send");
  await p.getByText("未知结果",{exact:true}).waitFor();
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),"");
  assert.equal(lab.sent.length,1);
});

test("模板只追加，跨标签复用、按项目隔离，窄屏可操作",async t=>{
  const lab=await fixture(t),p=await lab.open();
  const message="<img src=x>\n验证这次发布";
  await p.fill("#prompt",message);
  await p.press("#prompt","Control+/");
  assert.ok(await p.evaluate(()=>$("dialog").scrollWidth<=$("dialog").clientWidth));
  await p.fill("#templateSave input",'"<svg>');
  await p.click("#templateSave button");
  await p.getByText("已保存模板").waitFor();
  assert.equal(await p.locator("#templateList img,#templateList svg").count(),0);
  await p.click("#templateSave button");
  await p.getByText(/检查名称是否重复/).waitFor();
  await p.getByText("独立验收",{exact:true}).click();
  assert.ok((await p.inputValue("#prompt")).startsWith(message+"\n请独立"));
  assert.ok(await p.evaluate(()=>$("send").getBoundingClientRect().right<=innerWidth));
  const q=await lab.open();
  await q.click("#templatesBtn");
  await q.click("[data-use='4']");
  assert.equal(await q.inputValue("#prompt"),message);
  lab.cwd="/other";
  const other=await lab.open();
  await other.click("#templatesBtn");
  assert.equal(await other.locator("[data-remove]").count(),0);
  lab.cwd="/demo";
  await q.click("#templatesBtn");
  q.once("dialog",d=>d.accept());
  await q.click("[data-remove]");
  assert.equal(await q.locator("[data-remove]").count(),0);
  assert.deepEqual(lab.sent,[]);
});

test("粘贴多文件替换选区、保留草稿，纯文本走原生，切换会话不串写",async t=>{
  const lab=await fixture(t),p=await lab.open(),posted=[];
  let release,hold;
  await p.route("**/attachment",async route=>{
    const req=route.request(),headers=req.headers();
    const name=decodeURIComponent(headers["x-kokoro-name"]);
    posted.push([name,req.postDataBuffer().toString(),decodeURIComponent(headers["x-kokoro-cwd"])]);
    if(hold)await hold;
    await route.fulfill({json:{path:"/本机/"+name}});
  });
  const paste=names=>p.evaluate(names=>{
    const target=$("prompt"),data=new DataTransfer();
    data.setData("text/plain","ignore this when files are present");
    for(const name of names)data.items.add(new File(["bytes"],name));
    return target.dispatchEvent(new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:data}));
  },names);
  await p.fill("#prompt","前替换后");
  await p.evaluate(()=>$("prompt").setSelectionRange(1,3));
  assert.equal(await paste([]),true);
  assert.equal(await paste(["图 1.png","说明.pdf"]),false);
  await p.waitForFunction(()=>$("prompt").value.includes("说明.pdf"));
  assert.deepEqual(posted,[["图 1.png","bytes","/demo"],["说明.pdf","bytes","/demo"]]);
  const text='前"/本机/图 1.png" /本机/说明.pdf 后';
  assert.equal(await p.inputValue("#prompt"),text);
  await reload(p);
  assert.equal(await p.inputValue("#prompt"),text);
  hold=new Promise(resolve=>release=resolve);
  await paste(["late.txt"]);
  await p.press("#prompt","Enter");
  await p.evaluate(()=>choose("b"));
  await p.fill("#prompt","乙");
  release();
  await p.getByText("会话或草稿已变化，未插入路径").waitFor();
  assert.equal(await p.inputValue("#prompt"),"乙");
  await p.evaluate(()=>choose("a"));
  assert.equal(await p.inputValue("#prompt"),text);
  assert.deepEqual(lab.sent,[]);
});

test("桌面原路径、截图和终端粘贴都不自动发送",async t=>{
  const lab=await fixture(t),p=await lab.open();
  let png;
  await p.route("**/attachment",route=>{
    png=route.request().postDataBuffer().toString("hex");
    return route.fulfill({json:{path:"/tmp/clipboard.png"}});
  });
  await p.focus("#prompt");
  assert.equal(await p.evaluate(()=>kokoroPasteFiles(["/原 路径/文件.pdf"],"")),true);
  assert.equal(await p.inputValue("#prompt"),'"/原 路径/文件.pdf" ');
  await p.evaluate(()=>kokoroPasteFiles([],"iVBORw=="));
  await p.waitForFunction(()=>$("prompt").value.includes("clipboard.png"));
  assert.equal(png,"89504e47");
  const captured=await p.evaluate(async()=>{
    const captured=[];
    clearTimeout(timer);
    $("console").hidden=false;
    const term=cli.term=new Terminal();
    term.open($("terminal"));
    await new Promise(done=>term.write("\x1b[?2004h",done));
    term.onData(text=>captured.push(text));
    // This fixture bypasses NativeView.open but still receives ResizeObserver callbacks.
    cli.addon={fit(){}};
    cli.agent={sid:selected};cli.ready=true;
    term.focus();
    kokoroPasteFiles(["/tmp/one.txt","/tmp/two.png"],"");
    kokoroPasteFiles(["/tmp/unsafe\nname"],"");
    const transfer=new DataTransfer();
    transfer.setData("text/plain","duplicate");
    transfer.items.add(new File(["image"],"screen.png"));
    term.textarea.dispatchEvent(new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:transfer}));
    for(let i=0;i<100&&captured.length<2;i++)await new Promise(r=>setTimeout(r,10));
    term.dispose();cli.ready=false;cli.term=null;
    return captured;
  });
  assert.deepEqual(captured,["\x1b[200~/tmp/one.txt /tmp/two.png \x1b[201~","\x1b[200~/tmp/clipboard.png \x1b[201~"]);
  assert.deepEqual(lab.sent,[]);
});
