// Run via version_checks.py. TEST_REPO holds a disposable copy of the Web source.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {execFileSync}=require("node:child_process");
const fs=require("node:fs"), path=require("node:path");
const {TEST_PYTHON,TEST_REPO,TEST_PROJECT,VERSION_SHOTS}=process.env;
const version="v0.17.0",versionLabel=`#version:text-is('${version} · Web')`;
const dir=path.join(TEST_REPO,"src/kokoro/core");
const git=(...args)=>execFileSync("git",["-c","user.name=Test","-c","user.email=test@localhost",...args],
  {cwd:TEST_REPO,encoding:"utf8"}).trim();
const web=action=>execFileSync(TEST_PYTHON,["-B",path.join(TEST_REPO,"src/kokoro_web.py"),action,
  "-C",TEST_PROJECT,"--port","0"],{cwd:TEST_PROJECT,encoding:"utf8",timeout:15000}).trim();
const commit=()=>{
  git("add","--all");
  git("commit","-qm","isolated build");
  return git("rev-parse","HEAD").slice(0,10);
};

(async()=>{
  git("init","-q");
  const base=commit();
  const browser=await chromium.launch();
  try{
    const p=await browser.newPage({viewport:{width:1120,height:760}});
    p.setDefaultTimeout(9000);
    const errors=[],requests=[];
    p.on("pageerror",e=>errors.push(e.message));
    p.on("request",r=>{if(r.url().endsWith("/api")&&r.postDataJSON().action==="web-version")requests.push(r)});
    const shot=async id=>{
      if(VERSION_SHOTS)await p.screenshot({path:path.join(VERSION_SHOTS,id+".png")});
    };
    async function report(id,title,revision){
      const before=requests.length;
      await p.click(await p.isVisible("#updateCheck")?"#checkAgain":"#checkVersion");
      await p.waitForSelector("#updateCheck strong");
      const result=await p.innerText("#updateCheck");
      console.log(id,result.replaceAll("\n"," "));
      await shot(id);
      assert.equal(await p.innerText("#updateCheck strong"),title);
      assert(result.includes(revision)&&result.includes(version));
      assert(!result.includes(TEST_REPO)&&!result.includes(TEST_PROJECT));
      assert.equal(requests.length,before+1);
      return result;
    }
    await p.goto(web("start"));
    await p.waitForSelector(versionLabel);
    await p.locator("#welcome [data-new]").click();
    await p.fill("#fields input","dev");
    await p.click("#confirm");
    await p.waitForFunction(()=>cli.ready&&document.querySelector(".xterm-rows").innerText.includes("OpenAI Codex"));
    await p.click("#terminal");
    await p.keyboard.type("keep-draft",{delay:40});
    await p.waitForFunction(()=>document.querySelector(".xterm-rows").innerText.includes("keep-draft"));
    await p.evaluate(()=>window.original=cli.socket);
    assert.equal(requests.length,0);
    const sync="页面和后台已同步",restart="后台需要重启";
    const clean=await report("sync",sync,base);
    assert(!clean.includes("含本地改动"));
    await p.waitForSelector("#restartCheck:has-text('1 个终端开着')");
    const checkedAt=await p.innerText("#restartCheckedAt");
    assert.match(checkedAt,/\d{2}:\d{2}:\d{2} 更新/);
    assert.match(await p.innerText("#restartCheck"),/未发送的输入/);
    assert(! (await p.innerText("#dialog")).includes("keep-draft"));
    const checks=await p.evaluate(()=>{
      const idle={name:"甲",terminal:"none",state:"idle",queued:0};
      const reader={...idle,name:"<b>乙</b>",state:"running",active_id:"chat-listen-123"};
      const blocked={...idle,name:"丙",state:"waiting",queued:2,terminal:"background"};
      const state={agents:[idle,reader,blocked],capture:false,running_count:2};
      const first=restartSummary(state);
      const empty=restartSummary({...state,agents:[idle],running_count:0});
      const dm=restartSummary({...state,agents:[{...reader,active_id:"chat-listen-dm-123"}],running_count:1});
      return {first,empty,dm,offline:restartSummary(null),missing:restartSummary({...state,agents:[]}),
        capture:restartSummary({...state,agents:[],running_count:0,capture:true})};
    });
    assert.match(checks.first,/2 个会话待处理/);
    assert.match(checks.first,/&lt;b&gt;乙&lt;\/b&gt;/);
    assert.match(checks.first,/旁听群聊/);
    assert.match(checks.dm,/查看私聊/);
    assert.doesNotMatch(checks.dm,/旁听群聊/);
    assert.match(checks.first,/等待审批 · 排队 2 条/);
    assert.match(checks.first,/1 个终端开着/);
    assert.match(checks.empty,/没有运行或排队的任务/);
    assert.match(checks.offline,/重新连接/);
    assert.match(checks.missing,/待核对/);
    assert.match(checks.capture,/采集/);
    await p.waitForTimeout(2200);
    assert.notEqual(await p.innerText("#restartCheckedAt"),checkedAt);
    assert.equal(requests.length,1);
    fs.writeFileSync(path.join(TEST_REPO,"README.md"),"documentation only");
    assert.notEqual(commit(),base);
    assert.equal(await report("docs",sync,base),clean);
    fs.appendFileSync(path.join(dir,"../web/static/style.css"),"\n/* page update */\n");
    await report("page","本页需要刷新",base);
    await p.click("#cancel");
    assert(await p.evaluate(()=>cli.ready&&cli.socket===window.original&&
      document.querySelector(".xterm-rows").innerText.includes("keep-draft")));
    await p.reload();
    await p.waitForSelector(versionLabel);
    await report("refreshed",sync,base);
    fs.appendFileSync(path.join(dir,"archive.py"),"\n# backend update\n");
    await report("uncommitted",restart,base);
    fs.appendFileSync(path.join(dir,"../web/static/app.js"),"\n// page update\n");
    assert((await report("both",restart,base)).includes("需要刷新"));
    const head=commit();
    await p.reload();
    await p.waitForSelector(versionLabel);
    await report("backend",restart,base);
    await p.click("#cancel");
    await p.setViewportSize({width:320,height:630});
    await p.click("#toggle");
    await shot("sidebar");
    await report("narrow",restart,base);
    assert(await p.locator("#dialog").evaluate(d=>d.scrollWidth<=d.clientWidth));
    await p.goto("about:blank");
    web("stop");
    await p.goto(web("start"));
    await p.waitForSelector(versionLabel,{state:"attached"});
    await p.click("#toggle");
    await report("restarted",sync,head);
    await p.goto("about:blank");
    web("stop");
    fs.appendFileSync(path.join(dir,"space.py"),"\n# local edit\n");
    await p.setViewportSize({width:1120,height:760});
    await p.goto(web("start"));
    await p.waitForSelector(versionLabel);
    assert((await report("dirty",sync,head)).includes("含本地改动"));
    await p.goto("about:blank");
    web("stop");
    fs.renameSync(path.join(TEST_REPO,".git"),path.join(TEST_REPO,".test-git"));
    await p.goto(web("start"));
    await p.waitForSelector(versionLabel);
    await report("package",sync,"无提交信息");
    fs.renameSync(path.join(dir,"decision.py"),path.join(dir,"decision.old"));
    try{
      await report("missing","暂时无法确认","无提交信息");
    }finally{
      fs.renameSync(path.join(dir,"decision.old"),path.join(dir,"decision.py"));
    }
    await p.addInitScript(()=>{performance.getEntriesByType=()=>[]});
    await p.reload();
    await p.waitForSelector(versionLabel);
    await report("no-timing","暂时无法确认","无提交信息");
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
