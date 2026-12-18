// Run via history_page_checks.py. Only the native terminal and injected failures are simulated.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const [,,url,size,scenario]=process.argv,shots=process.env.HISTORY_SHOTS;
const viewport=size==="narrow"?{width:360,height:740}:{width:1366,height:850};
const [main,other,fork,closed]=[..."abcd"].map(c=>c.repeat(32));
const key=i=>"msg:"+i.toString(16).padStart(32,"0");
const range=(first,last)=>Array.from({length:last-first+1},(_,i)=>key(i+first));

(async()=>{
  const browser=await chromium.launch({args:["--disable-background-networking","--no-proxy-server"]});
  const ctx=await browser.newContext({viewport,locale:"zh-CN",serviceWorkers:"block"});
  ctx.setDefaultTimeout(8000);
  const p=await ctx.newPage(),network=[],positions=[],errors=[],requests=[];
  const shot=async name=>{
    if(shots)await p.screenshot({path:path.join(shots,size+"-"+name+".png")});
  };
  const paint=()=>p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const scroll=p.locator("#scroll"),older=p.locator("#older");
  const keys=()=>p.locator("#messages article").evaluateAll(nodes=>nodes.map(n=>n.dataset.record));
  const count=n=>p.waitForFunction(n=>document.querySelectorAll("#messages article").length===n,n);
  const top=async()=>{
    await scroll.hover();
    await p.mouse.wheel(0,-1000000);
    await p.waitForFunction(()=>document.getElementById("scroll").scrollTop===0);
    await paint();
  };
  const measure=async label=>{
    await paint();
    const info=await scroll.evaluate(s=>{
      const viewport=s.getBoundingClientRect(),rows=[...s.querySelectorAll("article")];
      const visible=rows.filter(el=>{
        const r=el.getBoundingClientRect();
        return r.bottom>viewport.top&&r.top<viewport.bottom;
      }).map(el=>[el.dataset.record,el.getBoundingClientRect().top-viewport.top]);
      return {visible,top:s.scrollTop,height:s.clientHeight,gap:s.scrollHeight-s.scrollTop-s.clientHeight,overflow:s.scrollWidth-s.clientWidth,
        count:rows.length,first:rows[0].dataset.record,last:rows.at(-1).dataset.record};
    });
    positions.push({label,...info});
    assert(info.overflow<=1);
    return info;
  };
  async function stable(before,label){
    const now=await measure(label);
    const offsets=new Map(now.visible);
    for(const [record,y] of before.visible)
      assert(Math.abs(offsets.get(record)-y)<=1,JSON.stringify({label,before,now}));
    const [anchor,y]=before.visible[0];
    console.log(size,label,now.count,anchor,y,"->",offsets.get(anchor));
  }
  const nav=async()=>{if(!await p.isVisible("aside"))await p.click("#toggle")};
  const pick=async sid=>{await nav();await p.click('button.agent[data-sid="'+sid+'"]')};
  const jump=async(sid,suffix="")=>p.goto(url+"/#agent="+sid+"&view=log"+suffix);
  const arrive=async n=>{
    const res=await ctx.request.post(url+"/api",{headers:{"X-KoKoRo":"1","X-Space-Key":process.env.TAB_KEY},
      data:{action:"send",sid:main,text:String(n)}});
    assert.equal(res.status(),200);
  };
  let fail=false,hold,documents=0;
  async function delayPage(trigger=()=>older.click()){
    const started=Promise.withResolvers(),release=Promise.withResolvers(),done=Promise.withResolvers();
    hold=async r=>{
      const response=await r.fetch();
      started.resolve();
      await release.promise;
      await r.fulfill({response});
      done.resolve();
    };
    await trigger();
    await started.promise;
    return async()=>{release.resolve();await done.promise;await paint()};
  }
  p.on("pageerror",e=>errors.push(e.message));
  p.on("request",r=>{
    if(r.isNavigationRequest())documents++;
    if(r.url()===url+"/api")requests.push(r.postDataJSON());
  });
  p.on("response",async r=>{
    if(r.url()!==url+"/api")return;
    const q=r.request().postDataJSON(),body=await r.json();
    network.push({action:q.action,sid:q.sid,before:q.before,cached:!!q.history_version,status:r.status(),
      rows:body.messages?.length??null,has_more:body.has_more,reply:q.reply});
  });
  await ctx.route("**/*",r=>{
    if(new URL(r.request().url()).origin!==url)return r.abort();
    if(r.request().url()===url+"/api"&&r.request().postDataJSON().action==="history"){
      if(fail){fail=false;return r.fulfill({status:503,json:{error:"模拟离线"}})}
      if(hold){const run=hold;hold=null;return run(r)}
    }
    return r.continue();
  });
  await ctx.routeWebSocket("**/*",ws=>ws.onMessage(msg=>{
    if(typeof msg!=="string")return;
    const {cols,rows,sid}=JSON.parse(msg);
    if(sid)ws.send(JSON.stringify({cols,rows,ready:true}));
  }));
  await p.addInitScript(k=>sessionStorage.setItem("space-key",k),process.env.TAB_KEY);
  const history=()=>requests.filter(q=>q.action==="history");
  async function firstWindow(){
    let last=365;
    const tail=async n=>{
      last+=n;
      await p.locator('article:last-child[data-record="'+key(last)+'"]').waitFor();
      await p.waitForSelector("#logGap",{state:"hidden"});
    };
    await top();
    await p.fill("#prompt","保留长卷草稿");
    const head=await measure("before first arrival"),node=await p.locator("article").first().elementHandle();
    assert.equal(head.visible[0][0],key(266));
    await shot("first-before");
    await arrive("queue");
    await tail(1);
    assert.match(await p.innerText("article:last-child .meta"),/排队中/);
    await stable(head,"one queued without paging");
    assert(await node.evaluate(n=>n.isConnected));
    await shot("first-after");

    await pick(other);
    await p.waitForSelector("#console");
    await p.click("#toLog");
    await count(3);
    await p.fill("#prompt","另一份草稿");
    await arrive(3);
    await pick(main);
    await tail(3);
    await stable(head,"three while away");
    assert.match(await p.innerText('article[data-record="'+key(366)+'"] .meta'),/已完成/);
    assert.equal(await p.inputValue("#prompt"),"保留长卷草稿");
    assert.equal(history().length,0);

    // The new window still overlaps but its leading edge passes the middle reader.
    await p.locator('article[data-record="'+key(315)+'"]').evaluate(el=>el.scrollIntoView({block:"center"}));
    const middle=await measure("middle");
    for(const n of [61,99,100,137]){
      const sent=history().length;
      await arrive(n);
      await tail(n);
      await stable(middle,"middle +"+n);
      assert.deepEqual(await keys(),range(266,last));
      assert.equal(history().length-sent,n<100?0:1);
    }
    await top();
    const before=await measure("first manual page");
    await older.click();
    await count(last-165);
    await stable(before,"manual page after arrivals");
    assert.deepEqual(await keys(),range(166,last));
    await p.click("#latest");
    const sent=history().length;
    for(const n of [1,137]){
      await arrive(n);
      await tail(n);
      assert((await measure("follow +"+n)).gap<=1);
      assert.deepEqual(await keys(),range(last-99,last));
    }
    assert.equal(history().length,sent);

    // A late gap page must not reattach old rows after returning to the live tail.
    for(const newState of [false,true]){
      await top();
      const pending=history().length;
      const release=await delayPage(()=>arrive(235));
      last+=235;
      if(newState){
        await scroll.hover();
        await p.mouse.wheel(0,1000000);
        await p.waitForSelector("#latest",{state:"hidden"});
        await arrive(137);
        await tail(137);
      }else await p.click("#latest");
      await release();
      await p.waitForSelector("#logGap",{state:"hidden"});
      assert.equal(history().length,pending+1);
      assert.deepEqual(await keys(),range(last-99,last));
      assert((await measure("late gap after latest, new state "+newState)).gap<=1);
    }
    await pick(other);
    await count(3);
    assert.equal(await p.inputValue("#prompt"),"另一份草稿");
    assert.equal(documents,1);
    assert.deepEqual(errors,[]);
  }
  try{
    await jump(main);
    await count(100);
    assert.deepEqual(await keys(),range(266,365));
    const initial=await measure("initial");
    assert(initial.gap<=1);
    if(scenario==="first"){
      await firstWindow();
      return;
    }
    await top();
    const first=await measure("top");
    assert.equal(first.height,initial.height);
    await shot("01-top");
    await p.waitForResponse(r=>r.url()===url+"/api"&&r.request().postDataJSON().history_version);
    assert.equal(history().length,0);
    fail=true;
    await older.click();
    await p.getByRole("button",{name:"加载失败 · 重试"}).waitFor();
    await stable(first,"position on HTTP 503");
    await shot("02-retry");
    const release=await delayPage();
    const box=await older.boundingBox();
    await p.mouse.dblclick(box.x+8,box.y+8);
    assert.equal(history().length,2);
    assert(await older.isDisabled());
    const node=await p.locator("article").first().elementHandle();
    await release();
    await count(200);
    assert(await node.evaluate(n=>n.isConnected));
    assert.deepEqual(await keys(),range(166,365));
    await stable(first,"prepend");
    await shot("03-prepend");
    await arrive("live");
    await p.getByText("正在核对第 365 组",{exact:true}).waitFor();
    await stable(first,"live reply");
    await arrive(112);
    await count(312);
    assert.equal(await p.innerText('article[data-record="'+key(365)+'"] .response p'),"第 365 组完成");
    assert.deepEqual(await keys(),range(166,477));
    await stable(first,"112 new");
    await shot("04-burst");

    await top();
    const second=await measure("second");
    const late=await delayPage();
    await pick(other);
    await p.waitForSelector("#console");
    await p.click("#toLog");
    await count(3);
    assert(await older.isHidden());
    await pick(main);
    await count(312);
    await late();
    assert.deepEqual(await keys(),range(166,477));
    await stable(second,"switch and late page");
    const delayed=await delayPage();
    await p.click("#toCLI");
    await p.waitForSelector("#console");
    await delayed();
    await p.click("#toLog");
    await count(312);
    await stable(second,"terminal");
    await nav();
    await p.click("#networkLink");
    await p.waitForSelector("#network");
    await p.click(".netHome");
    await count(312);
    if(size==="narrow"&&await p.isVisible("aside"))await p.mouse.click(viewport.width-12,viewport.height/2);
    await stable(second,"network");
    const moving=await delayPage();
    await p.locator('article[data-record="'+key(198)+'"]').evaluate(el=>el.scrollIntoView({block:"center"}));
    const tall=await measure("continued scrolling");
    assert.equal(tall.visible.length,1);
    await moving();
    await count(412);
    await stable(tall,"moved during request");
    await top();
    const third=await measure("third");
    await older.click();
    await count(477);
    await stable(third,"oldest page");
    await top();
    assert.deepEqual(await keys(),range(1,477));
    assert.equal(await older.innerText(),"已到最早记录");
    assert(await older.isDisabled());
    assert.equal(await p.locator("article .bubble").filter({hasText:"同秒、同内容"}).count(),2);
    await shot("05-first");
    const oldest=await measure("first record");
    fail=true;
    await arrive(235);
    await p.getByRole("button",{name:"中间记录加载失败 · 重试"}).click();
    await count(712);
    assert.deepEqual(await keys(),range(1,712));
    await stable(oldest,"235 new and retry");
    await arrive(100);
    await count(812);
    await p.waitForSelector("#logGap",{state:"hidden"});
    assert.deepEqual(await keys(),range(1,812));
    await stable(oldest,"exactly 100 new");
    assert(await p.evaluate(k=>locateRecord(k,38),key(165)));
    assert(!await p.evaluate(k=>locateRecord(k),key(0)));
    const located=await measure("locate identical input");
    assert(Math.abs(new Map(located.visible).get(key(165))-38)<=1);
    await shot("08-identical");
    await p.click("#latest");
    assert((await measure("latest")).gap<=1);
    await arrive(1);
    await p.locator('article[data-record="'+key(813)+'"]').waitFor();
    assert((await measure("follow")).gap<=1);
    await shot("06-latest");

    await jump(fork);
    await count(100);
    for(const n of [200,268]){
      await top();
      const before=await measure("fork "+n);
      await older.click();
      await count(n);
      await stable(before,"fork prepend "+n);
    }
    const base=Array.from({length:231},(_,i)=>"base:"+fork+":"+(231-i));
    assert.deepEqual(await keys(),base.concat(Array.from({length:37},(_,i)=>"msg:c-"+(999-i))));
    assert.equal(await p.locator("article .meta").filter({hasText:"继承"}).count(),231);
    assert.equal(await p.locator("article button").count(),0);
    await top();
    await shot("07-fork");
    await jump(closed);
    await count(100);
    await top();
    await older.click();
    await count(200);
    assert(await older.isDisabled());
    assert(!await p.isVisible("#prompt"));
    await jump(main,"&reply=1");
    await p.waitForSelector(".located");
    assert.equal(await p.innerText(".located .response p"),"仅显示这一条最终回复");
    assert.equal(await p.locator(".historyGap").count(),1);
    for(const n of [201,301,401,501,601,700,800]){
      await top();
      await older.click();
      await count(n);
    }
    assert.deepEqual(await keys(),range(14,813));
    assert.equal(await p.locator(".located").count(),1);
    assert.equal(await p.locator(".historyGap").count(),0);
    assert.equal(await p.innerText(".located .response p"),"仅显示这一条最终回复");
    // Two disjoint state windows can arrive while the same manual page is in flight.
    await p.click("#latest");
    await jump(other);
    await count(3);
    await jump(main);
    await count(100);
    await top();
    const before=await measure("pending");
    const releasePending=await delayPage();
    for(const last of [925,1037]){
      await arrive(112);
      await p.locator('article[data-record="'+key(last)+'"]').waitFor();
    }
    await releasePending();
    await count(424);
    await stable(before,"two bursts during one request");
    assert.deepEqual(await keys(),range(614,1037));
    assert.equal(documents,1);
    assert(network.some(e=>e.action==="state"&&e.cached&&e.rows===null));
    assert.deepEqual(network.filter(e=>e.status!==200).map(e=>[e.action,e.status]),[["history",503],["history",503]]);
    assert(network.every(e=>e.rows<=100||e.action==="state"&&e.reply&&e.rows===101));
    assert(requests.filter(q=>q.action==="state").every(q=>!("before" in q||"limit" in q)));
    assert.deepEqual(errors,[]);
    console.log(size,documents,"document,",history().length,"history requests, OK");
  }catch(e){
    await shot(scenario==="first"?"first-failure":"failure");
    throw e;
  }finally{
    if(shots)fs.writeFileSync(path.join(shots,size+(scenario==="first"?"-first":"")+".json"),JSON.stringify({viewport,documents,network,positions,errors},null,2));
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
