// Run via history_search_checks.py. Do not simulate search or history responses.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const [,,url,size,scenario]=process.argv, total=Number(process.env.TOTAL);
const shots=process.env.SEARCH_SHOTS&&path.join(process.env.SEARCH_SHOTS,scenario==="stream"?"stream":"");
if(shots)fs.mkdirSync(shots,{recursive:true});
const viewport=size==="narrow"?{width:360,height:740}:{width:1366,height:850};
const [main,other,fork,closed]=[..."abcd"].map(c=>c.repeat(32));
const range=(a,b)=>Array.from({length:b-a+1},(_,i)=>"msg:a-"+(a+i));

(async()=>{
  const browser=await chromium.launch({args:["--disable-background-networking","--no-proxy-server"]});
  const ctx=await browser.newContext({viewport,locale:"zh-CN",timezoneId:"Asia/Shanghai",serviceWorkers:"block"});
  ctx.setDefaultTimeout(6000);
  const p=await ctx.newPage(),errors=[],requests=[],measurements=[],network=[],pending=[];
  await p.addInitScript(k=>sessionStorage.setItem("space-key",k),process.env.TAB_KEY);
  p.on("pageerror",e=>errors.push(e.message));
  p.on("dialog",d=>{errors.push("unexpected dialog");d.dismiss()});
  p.on("request",r=>{if(r.url()===url+"/api")requests.push(r.postDataJSON())});
  p.on("response",r=>{
    if(r.url()!==url+"/api")return;
    const q=r.request().postDataJSON();
    pending.push((async()=>{
      const raw=await r.body(),result=JSON.parse(raw);
      network.push({action:q.action,sid:q.sid,before:q.before,around:q.around,after:q.after,cached:!!q.history_version,
        status:r.status(),rows:result.messages?.length??null,hits:result.hits?.length,bytes:raw.length});
    })());
  });
  let hold,disconnect;
  await ctx.route("**/*",async route=>{
    const r=route.request();
    if(new URL(r.url()).origin!==url)return route.abort();
    if(disconnect&&r.url()===url+"/api"&&r.postDataJSON().action===disconnect){
      disconnect=null;
      return route.abort("failed");
    }
    if(hold&&r.url()===url+"/api"&&r.postDataJSON().action===hold.action){
      const task=hold;
      hold=null;
      const response=await route.fetch();
      task.seen();
      await task.gate;
      await route.fulfill({response});
      task.done();
    }else await route.continue();
  });
  await ctx.routeWebSocket("**/*",ws=>ws.onMessage(msg=>{
    if(typeof msg!=="string")return;
    const {cols,rows,sid}=JSON.parse(msg);
    if(sid)ws.send(JSON.stringify({cols,rows,ready:true}));
  }));
  const paint=()=>p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const shot=async label=>{
    await paint();
    if(shots)await p.screenshot({path:path.join(shots,size+"-"+label+".png")});
  };
  const fit=async label=>{
    const overflow=await p.evaluate(()=>[...document.querySelectorAll("header,#logNav,#historyPane,#findForm,.findHead,.findFoot,#findHits,.findHit,#findContext,#historyPane .bubble")]
      .filter(n=>n.clientWidth&&n.scrollWidth>n.clientWidth+1).map(n=>n.id||n.className));
    assert.deepEqual(overflow,[],label);
  };
  const click=selector=>p.click(selector);
  const jump=async (sid,suffix="")=>{
    await p.goto(url+"/#agent="+sid+"&view=log"+suffix);
    await p.locator('#scroll[data-current="'+sid+'"]').waitFor();
  };
  const pick=async sid=>{
    if(!await p.isVisible("aside"))await click("#toggle");
    await click('button.agent[data-sid="'+sid+'"]');
    await p.locator('#scroll[data-current="'+sid+'"]').waitFor();
  };
  const arrive=async text=>{
    const res=await ctx.request.post(url+"/api",{headers:{"X-KoKoRo":"1","X-Space-Key":process.env.TAB_KEY},
      data:{action:"send",sid:main,text:String(text)}});
    assert.equal(res.status(),200);
    await p.evaluate(()=>refresh());
    await p.locator("#logGap").waitFor({state:"hidden"});
    await paint();
  };
  const open=async()=>{await click("#historyFind");await p.locator("#findText").waitFor()};
  const submit=async q=>{await p.fill("#findText",q);await p.press("#findText","Enter")};
  const search=async q=>{
    const response=p.waitForResponse(r=>r.url()===url+"/api"&&r.request().postDataJSON().action==="history_search");
    await submit(q);
    const res=await response;
    assert.equal(res.status(),200);
    await res.finished();await paint();
    const page=await res.json();
    assert.equal(await p.locator(".findHit").count(),page.hits.length);
    return page;
  };
  const select=async (word,part="answer")=>{
    const marked=p.locator("#findContext article.hit ."+(part==="answer"?"response":"question")+" mark");
    await click('.findHit [data-part="'+part+'"]');
    await marked.waitFor();
    assert.equal(await marked.textContent(),word);
    assert(await marked.evaluate(m=>{
      const r=m.getBoundingClientRect(),v=m.closest("#findContext").getBoundingClientRect();
      return r.top<v.bottom&&r.bottom>v.top;
    }));
  };
  const delay=async (action,first,second)=>{
    let seen,release,done;
    const started=new Promise(r=>seen=r), gate=new Promise(r=>release=r), end=new Promise(r=>done=r);
    hold={action,seen,gate,done};
    try{await first();await started;await second()}
    finally{release()}
    await end;await paint();
  };
  const measure=async (n,label)=>{
    await paint();
    const value=await p.locator('#messages [data-record="msg:a-'+n+'"]').evaluate(el=>
      el.getBoundingClientRect().top-el.closest("#scroll").getBoundingClientRect().top);
    measurements.push({label,n,value});
    return value;
  };
  const windowKeys=()=>p.locator("#findContext article").evaluateAll(nodes=>nodes.map(n=>n.dataset.record));
  const page=async (id,number)=>{
    await click(id);
    await p.locator("#findCount").filter({hasText:"第 "+number+" 页"}).waitFor();
  };
  const windowPage=async(id,expected)=>{
    await click(id);
    await p.locator('#findContext article:first-child[data-record="'+expected[0]+'"]').waitFor();
    assert.deepEqual(await windowKeys(),expected);
  };
  const move=(id,a,b)=>windowPage(id,range(a,b));
  async function streamCases(){
    const area=p.locator("#findContext"),mark=".hit mark",earlier='[data-record="msg:a-'+(total+1)+'"]';
    const position=async(label,selector=mark)=>{
      await paint();
      const pos=await area.evaluate((box,sel)=>{
        const v=box.getBoundingClientRect(),r=box.querySelector(sel).getBoundingClientRect();
        return {y:r.top-v.top,visible:r.bottom>v.top&&r.top<v.bottom,height:v.height,top:box.scrollTop,
          max:box.scrollHeight-box.clientHeight,hit:box.querySelector(".hit mark").getBoundingClientRect().top-v.top};
      },selector);
      measurements.push({label,selector,...pos});
      return pos;
    };
    const stable=async(label,reference,selector=mark)=>{
      const pos=await position(label,selector);
      assert(pos.visible&&Math.abs(pos.y-reference.y)<=1,label+" "+JSON.stringify({reference,pos}));
    };
    const wheel=async delta=>{
      const rect=await area.boundingBox(),top=await area.evaluate(el=>el.scrollTop);
      await p.mouse.move(rect.x+rect.width/2,rect.y+rect.height/2);
      await p.mouse.wheel(0,delta);
      await p.waitForFunction(top=>document.getElementById("findContext").scrollTop!==top,top);
      await paint();
    };
    const target=async()=>{
      const response=p.waitForResponse(r=>r.url()===url+"/api"&&r.request().postDataJSON().around);
      await click("#findTarget");await (await response).finished();await paint();
    };
    await arrive("start");await arrive("queue");
    const draft="等观测记录齐全再发送";
    await p.fill("#prompt",draft);
    const original=total-20;
    assert(await p.evaluate(n=>locateRecord("msg:a-"+n,40),original));
    const start=await measure(original,"reader");
    await open();await search("松涛问笺");await select("松涛问笺","question");
    const first=await position("queued");
    assert(first.visible&&first.y>first.height/2);
    await shot("01-queued");
    // Accumulating the rounded delta of each small change will drift over time.
    for(let i=1;i<=6;i++){
      await arrive("lines:1");
      assert.equal((await area.locator(earlier+" .response p").innerText()).split("\n").length,i+1);
      await stable("line "+i,first);
    }
    await shot("02-six");
    await arrive("lines:34");await stable("forty",first);await shot("03-forty");
    // Changing the line wraps moves the target even without a state update.
    await p.setViewportSize({width:size==="narrow"?1000:390,height:viewport.height-40});
    await stable("reflow",first);
    await p.setViewportSize(viewport);await stable("reflow restored",first);
    // Allow the full page to fit, leaving 60 px of idle space. The first
    // update can only compensate part of its height. Subsequent ones can fit.
    const page=await position("before full height");
    await p.setViewportSize({...viewport,height:viewport.height+page.max+60});
    const fits=await position("full page");
    assert(fits.visible&&fits.max<=1);
    await arrive("lines:6");
    const limited=await position("range limit");
    assert(limited.visible&&limited.max>1&&Math.abs(limited.top-limited.max)<=1);
    await arrive("lines:6");await stable("range available",limited);
    await p.setViewportSize(viewport);await stable("normal height",first);
    assert.equal(requests.filter(r=>r.action!=="state").length,2);
    // The reader scrolls back into the middle of the long, growing answer.
    const text=earlier+" .response p";
    const end=await area.evaluate(el=>el.getBoundingClientRect().bottom-el.querySelector(".hit").getBoundingClientRect().top);
    await wheel(8-Math.round(end));
    const clipped=await position("next question below edge",text);
    assert(clipped.visible&&clipped.hit>clipped.height);
    await arrive("lines:6");await stable("no jump to clipped question",clipped,text);
    await wheel(-480);
    const middle=await position("reading inside answer",text);
    assert(middle.visible&&middle.y<0&&middle.hit>middle.height);
    await shot("04-answer");
    await arrive("lines:40");await stable("no jump to hit",middle,text);await shot("04-answer-after");
    // Read a different record, then return explicitly to the queued match.
    const other='[data-record="msg:a-'+total+'"] .bubble';
    await area.locator(other).evaluate(el=>el.scrollIntoView({block:"center"}));
    const away=await position("other question",other);
    assert(away.visible&&away.hit>away.height);
    await arrive("lines:6");await stable("stay on other question",away,other);
    await wheel(200);const down=await position("wheel down",earlier+" .bubble");
    assert(down.visible);await arrive("lines:6");await stable("stay after wheel",down,earlier+" .bubble");
    await target();
    const again=await position("back to hit");
    assert(again.visible);
    // Shrink the reading viewport, then restore it without a manual recenter.
    await p.setViewportSize({...viewport,height:viewport.height-195});
    assert((await position("short viewport")).visible);
    await p.setViewportSize(viewport);await stable("viewport restored",again);
    await arrive("complete");await stable("previous finished",again);
    await arrive("dequeue");await stable("queue running",again);
    assert.match(await area.locator(".hit .meta").innerText(),/运行中/);
    await arrive("lines:40");await stable("own answer",again);
    assert.equal(requests.filter(r=>r.action!=="state").length,3);
    await arrive("queue");await target();await wheel(8000);
    const tail='[data-record="msg:a-'+(total+3)+'"] .bubble';
    const last=await position("next question",tail);
    assert(last.visible&&last.hit<0);
    await arrive("lines:6");await stable("next question after more",last,tail);
    await arrive("complete");await stable("next question after finish",last,tail);
    await shot("05-complete");
    assert.equal(requests.filter(r=>r.action!=="state").length,4);
    await move("#findOlder",total-29,total-9);await move("#findNewer",total-8,total+3);
    await target();await click("#findBack");await click("#findClose");
    assert(Math.abs(start-await measure(original,"reader returned"))<=1);
    assert.equal(await p.inputValue("#prompt"),draft);

    // Scroll past an answer hit to read line 34. The next question is just
    // clipped or just inside the viewport, one wheel pixel apart.
    const margin=()=>area.evaluate(el=>el.getBoundingClientRect().bottom-
      el.querySelector("article:last-child .bubble").getBoundingClientRect().bottom);
    const line=async label=>{
      const pos=await area.evaluate(el=>{
        const box=el.getBoundingClientRect(),body=el.querySelector(".hit .response p"),node=body.lastChild;
        const start=node.data.indexOf("观测点 34"),range=document.createRange();
        range.setStart(node,start);range.setEnd(node,start+6);
        const r=range.getBoundingClientRect();
        return {y:r.top-box.top,visible:r.top>=box.top&&r.bottom<=box.bottom,lines:body.textContent.split("\n").length,
          hit:el.querySelector(".hit mark").getBoundingClientRect().bottom-box.top};
      });
      measurements.push({label,margin:await margin(),...pos});
      return pos;
    };
    for(const edge of ["clipped","full"]){
      await arrive("dequeue");await arrive("lines:40");await arrive("queue");
      const i=requests.length;
      await open();await search("观测点 20");await select("观测点 20");
      await wheel(-Math.floor(await margin())-(edge==="clipped"?1:0));
      const gap=await margin(),reading=await line(edge);
      assert(edge==="clipped"?gap>=-1&&gap<0:gap>=0&&gap<1);
      assert(reading.visible&&reading.hit<0&&reading.lines===41);
      for(const op of ["lines:40","complete"]){
        await arrive(op);
        const pos=await line(edge+" "+op);
        assert.equal(pos.lines,81);
        assert(pos.visible&&Math.abs(pos.y-reading.y)<=1,edge+" "+op+" "+JSON.stringify({reading,pos}));
      }
      assert.match(await area.locator(".hit .meta").innerText(),/已完成/);
      assert.deepEqual(requests.slice(i).filter(r=>r.action!=="state").map(r=>r.action),["history_search","history"]);
      await click("#findClose");
    }
    assert.deepEqual(errors,[]);
    await Promise.all(pending);
  }
  try{
    await jump(main);
    if(scenario==="stream")return await streamCases();
    if(scenario==="native"){
      await open();
      const page=await search("原生追加词");
      assert.equal(page.hits.length,1);
      assert.equal(page.hits[0].record,"input:a-19:input-browser");
      await click('.findHit [data-part="question"]');
      await p.locator('#findContext article[data-record="input:a-19:input-browser"] .bubble').filter({hasText:"原生追加词"}).waitFor();
      await p.locator('#findContext article[data-record="input:a-19:input-browser"] .meta').filter({hasText:"你 · 同轮追加"}).waitFor();
      assert((await windowKeys()).includes("input:a-19:input-browser"));
      assert.deepEqual(errors,[]);
      await Promise.all(pending);
      console.log(size,"native input search result preserved its record key into history");
      return;
    }
    assert.equal(await p.locator("#messages article").count(),100);
    const draft="复核后再导出";
    await p.fill("#prompt",draft);
    const n=total-48;
    assert(await p.evaluate(n=>locateRecord("msg:a-"+n,36),n));
    const initial=await measure(n,"original");
    await shot("01-reader");await open();await p.fill("#findText","蓝");await p.evaluate(()=>refresh());
    assert(requests.every(r=>r.action==="state"));
    await p.fill("#findText","   ");assert(await p.isDisabled("#findSubmit"));
    const i=requests.length;
    await search("老码头");await select("老码头");
    assert.deepEqual(await windowKeys(),range(9,29));
    assert.deepEqual(requests.slice(i).filter(r=>r.action!=="state").map(r=>r.action),["history_search","history"]);
    await shot("02-old");await fit("old");
    disconnect="history";
    await click("#findNewer");await p.locator("#findNote[data-error]").waitFor();
    assert.deepEqual(await windowKeys(),range(9,29));
    await move("#findNewer",30,50);
    await shot("03-next");
    await move("#findOlder",9,29);
    await move("#findOlder",1,8);
    assert(await p.isDisabled("#findOlder"));
    await move("#findTarget",9,29);
    await click("#findBack");
    const first=await search("蓝桥");assert.equal(first.hits.length,20);
    assert(await p.locator(".findHit [data-part=question]").count()>0&&await p.locator(".findHit [data-part=answer]").count()>0);
    await fit("results");await shot("04-results");
    await arrive(1);
    assert.match(await p.innerText("#findNote"),/搜索.*刷新/);
    await shot("18-stale-results");
    for(let k=2;k<=4;k++)await page("#findNext",k);
    const fourth=await p.innerText("#findHits");
    await page("#findNext",5);assert(await p.isDisabled("#findNext"));
    await page("#findPrev",4);assert.equal(await p.innerText("#findHits"),fourth);
    const item=p.locator(".findHit").filter({hasText:"第 0012 批"});
    await item.scrollIntoViewIfNeeded();
    const y=await p.locator("#findHits").evaluate(el=>el.scrollTop);
    assert(y>0);await shot("05-page4");
    await item.locator("[data-part=answer] mark").click();
    await p.locator("#findContext .hit .response mark").waitFor();
    assert.deepEqual(await windowKeys(),range(2,22));
    await arrive(112);
    assert.deepEqual(await windowKeys(),range(2,22));
    await click("#findBack");
    assert.equal(await p.innerText("#findHits"),fourth);
    assert.equal(await p.locator("#findHits").evaluate(el=>el.scrollTop),y);
    await item.locator("[data-part=question] mark").click();
    await p.locator("#findContext .hit .question mark").waitFor();
    await p.keyboard.press("Escape");await p.keyboard.press("Escape");
    assert(await p.isHidden("#historyPane"));
    assert(Math.abs(initial-await measure(n,"return after 1+112"))<=1);
    assert.equal(await p.inputValue("#prompt"),draft);
    await shot("06-return");

    // Changing size while searching must not reset the hidden reader to a heading.
    assert(await p.evaluate(n=>locateRecord("msg:a-"+n,-72),n));
    const partial=await measure(n,"partly visible");
    await open();await search("老码头");await select("老码头");
    await click("#fontBtn");
    await p.locator("#logFont button:last-child").click({clickCount:10});
    await paint();
    assert(await p.locator("#findContext .hit mark").evaluate(m=>{
      const r=m.getBoundingClientRect(),v=m.closest("#findContext").getBoundingClientRect();
      return getComputedStyle(m).fontSize==="24px"&&r.top<v.bottom&&r.bottom>v.top;
    }));
    await click("#fontReset");await click("#fontBtn");await click("#findClose");
    assert(Math.abs(partial-await measure(n,"return after resizing"))<=1);
    assert.equal(await p.inputValue("#prompt"),draft);

    await open();
    assert.equal((await search("蓝桥")).hits[0].record,"msg:a-"+(total+113));
    await search("同刻同文");assert.equal(await p.locator(".findHit").count(),2);
    await p.locator(".findHit").last().click();
    await p.locator('#findContext .hit[data-record="msg:a-33"]').waitFor();
    await click("#findBack");
    for(const [q,word,part] of [["  strasse ","Straße","question"],["Repo/CASE.aA","Repo/CaSe.AA","answer"],
        ["折叠关键词","折叠关键词","question"],["😀末尾唯一位置✦","😀末尾唯一位置✦","answer"],
        [process.env.SPECIAL,process.env.SPECIAL,"answer"]]){
      await search(q);await fit("literal");await select(word,part);
      assert.equal(await p.locator("#historyPane img,#historyPane script").count(),0);
      await fit("highlight");
      if(q==="😀末尾唯一位置✦")await shot("07-long");
      await click("#findBack");
    }
    await shot("08-literal");
    assert.equal((await search("异会话独有")).hits.length,0);
    disconnect="history_search";
    await submit("老码头");await p.locator("#findNote[data-error]").waitFor();
    await search("老码头");disconnect="history";
    await click(".findHit");await p.locator("#findNote[data-error]").waitFor();
    await select("老码头");await click("#findBack");
    await delay("history_search",()=>submit("核对"),()=>search("老码头"));
    assert.equal(await p.locator(".findHit").count(),1);
    await delay("history_search",()=>submit("蓝桥"),()=>p.fill("#findText",""));
    assert.equal(await p.locator(".findHit").count(),0);
    await jump(other);await jump(main);await open();await search("老码头");
    await delay("history",()=>click(".findHit"),async()=>{
      await pick(other);await open();await search("异会话独有");
      await pick(main);await open();await search("蓝桥");
    });
    assert(await p.isHidden("#findContext")&&await p.isVisible("#findHits"));
    assert.equal(await p.inputValue("#prompt"),draft);
    await delay("history_search",()=>submit("老码头"),async()=>{
      await pick(other);await open();await search("异会话独有");
    });
    assert.equal(await p.locator(".findHit").count(),3);
    assert(!(await p.innerText("#findHits")).includes("老码头"));
    await jump(fork);await open();
    assert.equal((await search("分叉之后的私有内容")).hits.length,0);
    assert.equal((await search("同刻同文")).hits.length,2);
    await p.locator(".findHit").last().click();
    await p.locator('#findContext .hit[data-record="base:'+fork+':109"]').waitFor();
    await click("#findBack");await search("分叉界线");await select("分叉界线","question");
    const seam=await windowKeys();
    assert.deepEqual(seam.slice(9,13),["base:"+fork+":2","base:"+fork+":1","msg:c-1","msg:c-2"]);
    await fit("fork");await shot("09-fork");
    const branch=Array.from({length:141+128},(_,i)=>i<141?"base:"+fork+":"+(141-i):"msg:c-"+(i-140));
    assert.deepEqual(seam,branch.slice(130,151));
    for(let i=151;i<branch.length;i+=21)await windowPage("#findNewer",branch.slice(i,i+21));
    assert(await p.isDisabled("#findNewer"));
    await windowPage("#findTarget",seam);
    for(let i=130;i>0;i-=21)await windowPage("#findOlder",branch.slice(Math.max(0,i-21),i));
    assert(await p.isDisabled("#findOlder"));
    await jump(closed);await open();await search("旧版导出");await select("旧版导出");
    assert(await p.isDisabled("#findOlder")&&await p.isDisabled("#findNewer")&&await p.isHidden("#bottom"));
    await jump(main,"&reply=1");
    await p.locator(".located").waitFor();
    const link=p.url();await open();await search("老码头");await select("老码头");await click("#findClose");
    assert.equal(p.url(),link);assert.equal(await p.innerText(".located .response p"),"仅这一段最终答复");
    await jump(main);await arrive("start");await open();await search("正在复核流水");await select("正在复核流水");
    const calls=requests.filter(r=>r.action!=="state").length;
    await arrive("delta");
    assert((await p.innerText("#findContext .hit")).includes("新增两笔"));
    assert.equal(await p.locator("#findContext button").count(),0);
    await shot("10-live");
    await arrive("finish");assert((await p.innerText("#findContext .hit")).includes("结算已核定"));
    assert.equal(await p.locator("#findContext mark").count(),0);
    assert.equal(requests.filter(r=>r.action!=="state").length,calls);
    await shot("11-complete");
    await click("#findBack");
    assert.match(await p.innerText("#findNote"),/搜索.*刷新/);
    await click(".findHit");
    await p.locator("#findNote").filter({hasText:"记录已更新"}).waitFor();
    await arrive(100);
    await move("#findNewer",total+115,total+135);
    await click("#findClose");
    assert.equal(await p.inputValue("#prompt"),draft);
    await click("#toCLI");await p.locator("#console").waitFor();
    assert(await p.isHidden("#historyPane"));
    await click("#toLog");await p.locator("#historyFind").waitFor();
    await open();await search("蓝桥");
    if(size==="narrow"){
      for(const width of [320,390,740,741,900,1024]){
        await p.setViewportSize({width,height:640});await fit("resize "+width);
        if(width===320)await shot("12-320");
      }
      await p.setViewportSize(viewport);
    }
    await click("#findClose");
    assert.equal(await p.inputValue("#findText"),"");
    // The normal bookmark can be the first row of a rolling 100-row view.
    if(await p.isVisible("#latest"))await click("#latest");
    await jump(other);await jump(main);
    const scroll=p.locator("#scroll");
    await scroll.evaluate(el=>el.scrollTop=0);await paint();
    const edge=Number((await p.locator("#messages article").first().getAttribute("data-record")).split("-")[1]);
    const edgeY=await measure(edge,"rolling head");
    await open();await search("老码头");await select("老码头");await arrive(1);await click("#findClose");
    assert.equal(await p.locator('#messages [data-record="msg:a-'+edge+'"]').count(),1,"rolling head lost on return");
    assert(Math.abs(edgeY-await measure(edge,"rolling head after append"))<=1);
    await shot("13-rolling-head");
    await scroll.evaluate(el=>el.scrollTop=0);await click("#older");
    const previous=edge-42;
    await p.locator('#messages [data-record="msg:a-'+previous+'"]').waitFor();
    assert(await p.evaluate(n=>locateRecord("msg:a-"+n,32),previous));
    const deep=await measure(previous,"already expanded");
    await open();await search("老码头");await select("老码头");await arrive(100);await click("#findClose");
    assert(Math.abs(deep-await measure(previous,"expanded after 100"))<=1);
    await shot("14-expanded");
    // A completion can overtake the response that first opens a running hit.
    await arrive("start");await open();await search("正在复核流水");
    await delay("history",()=>click(".findHit"),()=>arrive("finish"));
    await p.locator("#findContext .hit").filter({hasText:"结算已核定"}).waitFor();
    assert.equal(await p.locator("#findContext mark").count(),0);
    await click("#findClose");
    // A running record may complete just as it falls beyond the live state window.
    await arrive("start");await open();await search("正在复核流水");await select("正在复核流水");
    const searchCalls=requests.filter(r=>r.action==="history_search").length;
    await arrive("finish_burst");
    await p.locator("#findContext .hit").filter({hasText:"结算已核定"}).waitFor();
    assert.equal(requests.filter(r=>r.action==="history_search").length,searchCalls);
    assert(await p.isEnabled("#findNewer"));
    await shot("15-live-burst");await click("#findClose");
    // A delayed initial window can arrive *after* the ordinary reader has
    // already recovered the completed answer beyond its most recent 100 rows.
    await arrive("start");await open();
    const key=(await search("正在复核流水")).hits[0].record;
    const count=requests.length;
    await delay("history",()=>click(".findHit"),()=>arrive("finish_burst"));
    assert.deepEqual(requests.slice(count).filter(r=>r.action!=="state").map(r=>r.around||r.action),[key,"history"]);
    assert.equal(await p.locator('#messages article[data-record="'+key+'"] .response p').textContent(),"结算已核定");
    assert.equal(await p.locator("#findContext .hit .response p").textContent(),"结算已核定");
    assert(await p.isEnabled("#findNewer"));
    await shot("16-delayed-burst");await click("#findClose");
    // At the live edge a rolling reader may not hold the displaced record.
    // Show how to refresh it without issuing a background request.
    await click("#latest");await jump(other);await jump(main);
    await arrive("start");await open();await search("正在复核流水");await select("正在复核流水");
    const callsAtEnd=requests.filter(r=>r.action!=="state").length;
    await arrive("finish_burst");
    assert.equal(requests.filter(r=>r.action!=="state").length,callsAtEnd);
    assert((await p.innerText("#findNote")).includes("回到命中"));
    await shot("17-live-edge");await click("#findTarget");
    await p.locator("#findContext .hit").filter({hasText:"结算已核定"}).waitFor();
    assert.equal(requests.filter(r=>r.action!=="state").length,callsAtEnd+1);
    await click("#findClose");
    assert.equal(await p.inputValue("#prompt"),draft);
    // Open a second real log tab. Each burst starts with just 100 ordinary rows
    // and no manual paging, even when it will displace the whole window.
    if(!await p.isVisible("aside"))await click("#toggle");
    const [writer]=await Promise.all([ctx.waitForEvent("page"),
      p.locator('button.agent[data-sid="'+main+'"]').click({modifiers:["ControlOrMeta"]})]);
    writer.on("pageerror",e=>errors.push(e.message));
    await writer.locator("#historyFind").waitFor();
    if(size==="narrow")await p.mouse.click(viewport.width-8,200);
    for(const extra of [1,3,99,100,137]){
      if(await p.isVisible("#latest"))await click("#latest");
      await jump(other);await jump(main);
      const first=p.locator("#messages article").first();
      assert.equal(await p.locator("#messages article").count(),100);
      const number=Number((await first.getAttribute("data-record")).split("-")[1]);
      await scroll.evaluate(el=>el.scrollTop=0);
      const y=await measure(number,"first window before +"+extra);
      await open();await search("老码头");await select("老码头");
      const before=requests.length;
      await writer.bringToFront();await writer.fill("#prompt",String(extra));
      const sent=writer.waitForResponse(r=>r.url()===url+"/api"&&r.request().postDataJSON().action==="send");
      await writer.click("#send");assert.equal((await sent).status(),200);
      await p.bringToFront();await p.evaluate(()=>refresh());
      await p.locator('#messages article[data-record="msg:a-'+(number+99+extra)+'"]').waitFor({state:"attached"});
      await p.locator("#logGap").waitFor({state:"hidden"});
      assert.deepEqual(await windowKeys(),range(9,29));
      await click("#findBack");assert.match(await p.innerText("#findNote"),/搜索.*刷新/);
      await click("#findClose");
      assert.deepEqual(await p.locator("#messages article").evaluateAll(rows=>rows.map(r=>r.dataset.record)),
        range(number,number+99+extra));
      assert(Math.abs(y-await measure(number,"first window after +"+extra))<=1);
      assert.deepEqual(requests.slice(before).filter(r=>r.action!=="state").map(r=>r.action),
        extra<100?[]:["history"]);
      assert.equal(await p.inputValue("#prompt"),draft);
      assert.equal(await writer.inputValue("#prompt"),"");
      if(extra===137)await shot("19-other-tab");
    }
    await writer.close();
    assert(await p.evaluate(async()=>pageMatches((await api({action:"web-version"})).page)));
    assert(requests.filter(r=>r.action==="state").every(r=>!["around","before","after","start","query","limit"].some(k=>k in r)));
    assert(!p.url().includes("query"));
    await Promise.all(pending);
    assert(network.every(r=>r.status===200));
    assert(network.filter(r=>r.around||r.after).every(r=>r.rows<=21));
    assert.deepEqual(errors,[]);
    console.log(size,"original",initial,"old result, adjacent windows, repeated pages, live, fork and navigation OK");
  }catch(e){
    await shot("failure");
    throw e;
  }finally{
    if(shots)fs.writeFileSync(path.join(shots,size+".json"),JSON.stringify({viewport,network,measurements,errors},null,2));
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
