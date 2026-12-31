// Run against the isolated WebLab, with no workstation terminal attached.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const path=require("node:path");

(async()=>{
  const browser=await chromium.launch();
  try{
    const page=await browser.newPage({viewport:{width:1180,height:800}});
    const errors=[];
    page.setDefaultTimeout(5000);
    page.on("pageerror",e=>errors.push(e.message));
    await page.routeWebSocket(/\/terminal/,ws=>ws.close());
    const shot=async name=>{
      if(process.env.TWIN_SHOTS)await page.screenshot({path:path.join(process.env.TWIN_SHOTS,name+".png")});
    };
    const menu=async name=>{
      await page.locator('button[aria-label="会话操作 '+name+'"]').click();
      await page.locator('#menu [data-op="decision"]').click();
    };
    await page.goto(process.argv[2]+"/#key="+process.argv[3]);
    if(process.argv[4]==="memory"){
      await page.click("#toLog");
      await page.locator("#messages article").first().waitFor();
      await page.locator("[data-new]:visible").first().click();
      await page.fill("#modal [name=name]","初见");
      assert.equal(await page.isChecked("[name=withMemory]"),false);
      await page.check("[name=withMemory]");
      assert.equal(await page.isChecked("[name=lunaWorkspace]"),false);
      await page.check("[name=lunaWorkspace]");
      assert.equal(await page.isChecked("[name=withWorker]"),true);
      assert.equal(await page.isChecked("[name=withHeartbeat]"),false);
      assert.ok(await page.isDisabled("[name=interval]"));
      await page.selectOption("[name=source]",{label:"继承 · 织心"});
      await page.locator("#inheritNote").waitFor();
      for(const width of [1180,360,320]){
        await page.setViewportSize({width,height:650});
        assert.ok(await page.locator("#dialog").evaluate(el=>el.scrollWidth<=el.clientWidth));
      }
      await page.click("#confirm");
      await page.locator("#dialog").waitFor({state:"hidden"});
      await page.waitForFunction(()=>data.agents.some(a=>a.owner_name==="初见"));
      await page.setViewportSize({width:1180,height:760});
      const memory=page.locator("#agents [data-memory]");
      const sid=await memory.getAttribute("data-memory");
      assert.equal(await page.locator(".node.memoryLink [data-sid],.node.memoryLink .more").count(),0);
      assert.equal(await page.evaluate(()=>data.agents.filter(a=>a.owner_name==="初见").length),1);
      const fold=page.locator('[data-fold="'+sid+'"]');
      await fold.click();
      assert.equal(await memory.count(),0);
      await fold.click();
      await page.click("#searchBtn");
      await page.fill("#search","记忆助手");
      await memory.click();
      await page.locator("#memoryPanel .memStats").waitFor();
      assert.match(await page.innerText("#memoryPanel"),/还没有联想记录/);
      await page.locator(".memSwitch",{hasText:"恢复经典模式"}).click();
      await page.locator(".memSwitch",{hasText:"启用工作区"}).click();
      await page.locator(".memSwitch",{hasText:"恢复经典模式"}).waitFor();
      const fallback=await page.evaluate(()=>memoryEntry({
        id:4,ts:1,status:"TimeoutError",body:"输入",ms:16000,
        hits:[{id:1,kind:"E",source:"当前输入",body:"旧记录"}]
      },true));
      assert.match(fallback,/联想超时 · 本地检索 1 条/);
      assert.match(fallback,/旧记录/);
      const revised=await page.evaluate(()=>memoryEntry({
        id:5,ts:1,status:"late",body:"输入",engine:"AgentRecall",fast_ms:11,version:"12345678",
        packets:[{revision:1,offered:false,items:[{slot:"A",text:"<img src=x>",ids:[1],
          confidence:.8,code_score:.5,reason:"<script>",review:null}]}]
      },true));
      assert.match(revised,/本轮已结束 · 未提示修订/);
      assert.match(revised,/原分 0.50/);
      assert.doesNotMatch(revised,/<img|<script/);
      await page.locator(".memHead button").click();
      await page.locator(".memStats").waitFor();
      assert.ok(await page.isHidden("#confirm"));
      await page.click("#cancel");
      await page.fill("#search","");
      await page.setViewportSize({width:320,height:620});
      await page.evaluate(id=>location.hash="agent="+id+"&view=log&memory=1",sid);
      await page.locator("#memoryPanel .memStats").waitFor();
      assert.ok(await page.locator("#dialog").evaluate(el=>el.scrollWidth<=el.clientWidth));
      assert.deepEqual(errors,[]);
      return;
    }
    if(process.argv[4]==="report"){
      await page.click("#networkLink");
      await page.click("#orbits .star.twin");
      await page.click("#focusTeam");
      await page.waitForSelector("#orbits path.signal");
      const route=async cls=>page.locator("#orbits path."+cls).evaluate(el=>[el.dataset.from,el.dataset.to]);
      assert.deepEqual(await route("patrol"),(await route("signal")).reverse());
      assert.match(await page.innerText("#traffic"),/巡检报告/);
      assert.equal(await page.locator("#orbits .star.worker").count(),1);
      await shot("report");
      assert.deepEqual(errors,[]);
      return;
    }
    await page.click("#toLog");
    await page.locator("#messages article").first().waitFor();
    await menu("织心");
    assert.equal(await page.innerText("#confirm"),"创建并对齐");
    await page.click(".twinMode label:last-child");
    await page.fill("#fields input[name=name]","知意");
    await page.fill("#fields textarea","完成独立可验收的交互改进");
    await page.fill("#fields input[name=count]","5");
    await page.fill("#fields input[name=focus]","优先 TUI，保留快捷键，代码尽量简单");
    assert.equal(await page.inputValue("[name=minutes]"),"30");
    assert.ok(await page.isChecked("[name=research]"));
    assert.equal(await page.isChecked("[name=watch]"),false);
    assert.ok(await page.isDisabled("[name=minutes]"));
    await page.check("[name=watch]");
    await shot("goal");
    await page.click("#confirm");
    await page.waitForSelector("#goalBar b");
    assert.equal(await page.innerText("#count"),"6");
    assert.equal(await page.innerText("#runningCount"),"运行中 0/20");
    assert.match(await page.innerText("#goalBar b"),/0\/5/);
    assert.equal(await page.innerText(".branches .node.twin .identity b"),"知意");
    assert.equal(await page.innerText("#current .twinLink"),"织心");
    await page.click("#messages .bubble summary");
    assert.match(await page.innerText("#messages"),/保持代码简洁/);
    await page.click("#messages .bubble summary");
    await page.click("#goalBar summary");
    assert.match(await page.innerText("#goalBar"),/知意-巡检[\s\S]*下次/);
    assert.equal(await page.innerText(".node.patrol .patrolBadge"),"巡检");
    assert.match(await page.innerText("#timers .watchTimer"),/知意/);
    await shot("tree");
    await page.click("#goalBar .watch [data-sid]");
    await page.waitForSelector("#current .patrolLink");
    assert.equal(await page.innerText("#current .patrolLink"),"知意");
    await page.click("#current .patrolLink");
    await page.click('[data-action="goal-check"]');
    await page.locator("#goalBar .watch:has-text('巡检排队中')").waitFor();
    await page.click('[data-action="goal-pause"]');
    await page.waitForSelector('[data-action="goal-resume"]');
    assert.match(await page.innerText("#goalBar .watch"),/已停止/);
    assert.equal(await page.locator(".watchTimer").count(),0);
    await page.click('[data-action="goal-resume"]');
    await page.waitForSelector('[data-action="goal-pause"]');
    await page.click("#current .twinLink");
    await page.locator("#current>b:text-is('织心')").waitFor();
    await page.click("#networkLink");
    await page.waitForSelector("#orbits .star.twin");
    for(const type of ["decision","fork","ownership","patrol"])assert.equal(await page.locator("#orbits path."+type).count(),1);
    const colors=await page.locator("#orbits>path").evaluateAll(els=>els.map(el=>getComputedStyle(el).stroke));
    assert.equal(new Set(colors).size,4);
    await page.click("#orbits .star.patrol");
    await page.locator("#inspector:has-text('巡检对象 知意')").waitFor();
    await shot("map");
    await page.setViewportSize({width:320,height:720});
    assert.ok(await page.locator(".netKey").evaluate(el=>el.getBoundingClientRect().right<=innerWidth));
    await page.setViewportSize({width:1180,height:800});
    await page.goBack();
    await menu("织心-复核");
    await page.setViewportSize({width:360,height:720});
    await page.click(".twinMode label:last-child");
    await shot("mobile");
    assert.ok(await page.locator("#dialog").evaluate(el=>el.scrollWidth<=el.clientWidth));
    for(const [width,height] of [[360,740],[320,568]]){
      await page.setViewportSize({width,height});
      if(height===740)assert.ok(await page.locator("#fields").evaluate(el=>el.scrollHeight<=el.clientHeight),"常用手机尺寸下表单应完整展示");
      assert.ok(await page.locator("#confirm").evaluate(el=>{
        const box=el.getBoundingClientRect();
        return box.bottom<=innerHeight && el.contains(document.elementFromPoint(box.x+4,box.bottom-5));
      }),"Goal 提交按钮应完整可见");
    }
    await page.click(".twinMode label:first-child");
    await page.click("#confirm");
    await page.waitForSelector('#current .twinLink[title="主 Agent · 织心-复核"]',{state:"attached"});
    assert.equal(await page.isVisible("#goalBar"),false);
    assert.match(await page.textContent("#current"),/取名中/);
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
