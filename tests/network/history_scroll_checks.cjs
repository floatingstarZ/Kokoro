// Run via tabs_checks.py. The first of 100 real turns is taller than the viewport.
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");

(async()=>{
  const browser=await chromium.launch(),ctx=await browser.newContext({viewport:{width:1120,height:760}});
  ctx.setDefaultTimeout(10000);
  const errors=[];
  ctx.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
  const shot=async(p,name)=>{
    if(process.env.TAB_SHOTS)await p.screenshot({path:path.join(process.env.TAB_SHOTS,name+".png")});
  };
  // Fixture prompts identify turns independently of the implementation's DOM keys.
  const measure=p=>p.locator("#scroll").evaluate(area=>{
    const viewport=area.getBoundingClientRect(),visible=[];
    const rows=area.querySelectorAll("article");
    for(const row of rows){
      const question=row.querySelector(".bubble");
      for(const part of [question,row.querySelector(".response")]){
        if(!part)continue;
        const r=part.getBoundingClientRect();
        if(r.bottom>viewport.top&&r.top<viewport.bottom)
          visible.push([question.textContent,part.className,r.top-viewport.top]);
      }
    }
    return {visible,count:rows.length,gap:area.scrollHeight-area.scrollTop-area.clientHeight,
      completed:rows[rows.length-1].querySelector(".meta").textContent.includes("已完成")};
  });
  const complete=(p,n)=>p.waitForFunction(n=>{
    const row=document.querySelector("#messages article:last-child");
    return row?.querySelector(".bubble")?.textContent==="ordinary-"+n&&row.querySelector(".meta").textContent.includes("已完成");
  },n);
  const popup=async(click)=>{
    const [p]=await Promise.all([ctx.waitForEvent("page"),click()]);
    await complete(p,100);
    return p;
  };
  try{
    const c=await ctx.newPage();
    await c.goto(process.argv[2]+"/#key="+process.env.TAB_KEY);
    await c.click("#toLog");
    await complete(c,100);
    const log=()=>popup(()=>c.locator("button.agent").filter({hasText:"dev"}).click({modifiers:["ControlOrMeta"]}));
    const tall=await log();
    await tall.locator("#scroll").evaluate(s=>s.scrollTop=1100);
    const firstPart=(await measure(tall)).visible;
    assert.deepEqual(firstPart.map(x=>x[0]),["long-head"]);
    const ordinary=await log();
    await ordinary.setViewportSize({width:320,height:630});
    await ordinary.locator("#scroll").evaluate(s=>s.scrollTop=s.scrollHeight-s.clientHeight-930);
    await c.click("#repliesBtn");
    const a=await popup(()=>c.click('#replyList [data-reply="92"]'));
    const b=await popup(()=>c.click('#replyList [data-reply="100"]'));
    await c.click("#cancel");
    assert.equal(await a.innerText(".located .bubble"),"ordinary-92");
    assert.equal(await b.innerText(".located .bubble"),"ordinary-100");
    await b.locator("#scroll").evaluate(s=>s.scrollTop-=1200);
    const readers=[a,b,ordinary],samples=[];
    async function record(label){
      const readings=await Promise.all(readers.map(measure));
      console.log(label,JSON.stringify(readings));
      samples.push(readings);
      for(const [i,p] of readers.entries())await shot(p,"history-"+label+"-"+i);
    }
    await record("before");
    assert(samples[0][0].visible.some(([q,part])=>q==="ordinary-92"&&part==="response"));
    assert(samples[0][1].visible.some(([q])=>q==="ordinary-93"));
    assert(samples[0][1].visible.every(([q])=>q!=="ordinary-100"));
    for(const n of [101,102,103]){
      await c.fill("#prompt","ordinary-"+n);
      await c.click("#send");
      if(n===101){
        await Promise.all(readers.map(p=>p.waitForSelector('article:last-child .bubble:text-is("ordinary-101")')));
        await record("incoming");
      }
      await Promise.all([...readers,c,tall].map(p=>complete(p,n)));
      await record(String(n));
      assert((await measure(c)).gap<=1);
      if(n===101){
        console.log("oldest retained",JSON.stringify(await measure(tall)));
        await shot(tall,"history-tall");
      }
    }
    await a.reload();
    await complete(a,103);
    const reload=await measure(a);
    console.log("reload",JSON.stringify(reload));
    assert.equal(await a.innerText(".located .bubble"),"ordinary-92");
    assert(reload.visible.some(([q,part])=>q==="ordinary-92"&&part==="response"));
    await b.locator("#scroll").evaluate(s=>s.scrollTop=s.scrollHeight);
    await b.fill("#prompt","ordinary-104");
    await b.click("#send");
    await Promise.all([b,tall].map(p=>complete(p,104)));
    const followed=await measure(b);
    console.log("bottom follow",JSON.stringify(followed));
    assert(followed.gap<=1&&followed.visible.some(([q,part])=>q==="ordinary-104"&&part==="response"));
    for(const [i,first] of samples[0].entries()){
      assert(first.visible.length>0);
      for(const sample of samples.slice(1)){
        const now=sample[i];
        assert.equal(now.count,100);
        assert.deepEqual(now.visible.map(x=>x.slice(0,2)),first.visible.map(x=>x.slice(0,2)));
        now.visible.forEach((x,j)=>assert(Math.abs(x[2]-first.visible[j][2])<=1));
      }
    }
    const lastPart=(await measure(tall)).visible;
    assert.deepEqual(lastPart.map(x=>x.slice(0,2)),firstPart.map(x=>x.slice(0,2)));
    assert(Math.abs(lastPart[0][2]-firstPart[0][2])<=1);
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
