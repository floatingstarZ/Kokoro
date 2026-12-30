// Delayed, rejected and missing receipts through an in-memory Android bridge.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");

async function launch(t,delta=false){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:340,height:720}});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  t.after(()=>assert.deepEqual(errors,[]));
  const root=path.join(__dirname,"../../src/kokoro/web/mobile");
  await page.route("**/*",route=>{
    const name=new URL(route.request().url()).pathname.slice(1);
    if(name==="index.html"){
      const body=fs.readFileSync(path.join(root,name),"utf8")
        .replace('<script defer src="/mqtt.min.js"></script>',"").replace("/wire.js","/native.js");
      return route.fulfill({contentType:"text/html",body});
    }
    if(name==="native.js")return route.fulfill({path:path.join(__dirname,"../../android/app/src/main/assets/native.js")});
    if(!/^(app|panels|style)\.(css|js)$/.test(name))return route.abort();
    return route.fulfill({path:path.join(root,name)});
  });
  await page.addInitScript(delta=>{
    const agents=["a","b"].map(sid=>({sid,name:"测试"+sid,state:"idle"}));
    const message=id=>"phone-"+id.replaceAll("-","");
    window.rows={a:[],b:[]};
    window.sends=[];
    window.offline=false;
    window.changes=[];
    window.KoKoRo={supportsCache:()=>true,supportsDelta:()=>delta,request(id,json){
      const body=JSON.parse(json),{action,sid="a"}=body;
      const reply=data=>queueMicrotask(()=>mobileResult(id,structuredClone(data)));
      if(action==="send"){sends.push({...body,id});return}
      if(delta&&action==="list")return reply({agents,delta:1,history_sync:1,writable:true});
      if(delta&&action==="sync"){
        if(!body.foreground)return reply({unchanged:true,writable:true});
        const update=changes.shift()||{messages:null};
        return reply({agents,delta:1,history_sync:1,writable:true,base_cursor:body.cursor,...update});
      }
      if(delta&&action==="cache-save"){
        return reply({complete:true,cursor:body.cursor,synced_at:1});
      }
      if(action==="cache-list")return reply({agents:[]});
      if(action==="cache-read")return reply({messages:[],complete:true});
      if(action.startsWith("cache-"))return reply({complete:true,synced_at:1});
      if(offline)return reply({error:"网络断开"});
      reply({agents,initial_sid:sid,writable:true,messages:rows[sid],history_sync:1,has_more:false});
    }};
    window.finish=(i,result)=>mobileResult(sends[i].id,result||{ok:true,id:message(sends[i].request_id)});
    window.publish=(i,changes={})=>{
      const {sid,request_id,text}=sends[i],id=message(request_id);
      rows[sid]=[{id,record:"msg:"+id,sender:"user",ts:1,body:text,state:"running",...changes}];
      dispatchEvent(new Event("online"));
    };
  },delta);
  await page.goto("https://mobile.invalid/index.html");
  await page.locator("#compose").waitFor();
  return page;
}
async function send(page,text){
  await page.fill("#msg",text);
  await page.click("#send");
  await page.locator('[data-delivery="sending"]').last().waitFor();
  assert.equal(await page.inputValue("#msg"),"");
}

test("Optimistic message reconciles with the desktop and execution steps stay expandable",async t=>{
  const page=await launch(t);
  await send(page,"检查 <标签>");
  assert.equal(await page.textContent(".bubble"),"检查 <标签>");
  assert.match(await page.textContent(".delivery"),/发送中/);
  await page.fill("#msg","检查 <标签>"); // The new draft may even equal the previous text.
  await page.evaluate(()=>finish(0));
  await page.locator('[data-delivery="sent"]').waitFor();
  assert.equal(await page.inputValue("#msg"),"检查 <标签>");
  await page.evaluate(()=>publish(0,{steps:["步骤一","步骤二","步骤三","<i>步骤四</i>"],activity:"日志正文"}));
  await page.locator(".steps").waitFor();
  assert.equal(await page.locator(".bubble").count(),1);
  assert.equal(await page.locator("[data-delivery]").count(),0);
  assert.deepEqual(await page.locator(".steps li:visible").allTextContents(),["步骤二","步骤三","<i>步骤四</i>"]);
  assert.equal(await page.locator(".steps li i").count(),0);
  await page.click(".steps summary");
  await page.click(".activity summary");
  await page.getByText("步骤一").waitFor();
  await page.getByText("日志正文").waitFor();
  await page.evaluate(()=>{
    window.stable=document.querySelector("article .bubble");
    dispatchEvent(new Event("online"));
  });
  assert(await page.evaluate(()=>stable===document.querySelector("article .bubble")));
  await page.evaluate(()=>publish(0,{steps:["步骤一","步骤二","步骤三","步骤四","步骤五"],activity:"日志更新"}));
  await page.getByText("步骤五").waitFor();
  assert(await page.getByText("步骤一").isVisible());
  assert(await page.getByText("日志更新").isVisible());
  assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
});

test("Streaming updates preserve the expanded text and a reader's scroll position",async t=>{
  const page=await launch(t);
  await send(page,"长回复");
  await page.evaluate(()=>publish(0,{output:"已完成一项检查。".repeat(220)}));
  await page.click(".answer .moreText summary");
  const scroll=await page.evaluate(()=>{
    const main=document.getElementById("main");
    main.scrollTop=160;
    window.expanded=document.querySelector(".answer details");
    return main.scrollTop;
  });
  assert(scroll>0);
  await page.evaluate(()=>publish(0,{output:rows.a[0].output+"继续检查后续项目",steps:["同步进度"]}));
  await page.getByText("同步进度",{exact:true}).waitFor();
  assert(await page.evaluate(()=>expanded===document.querySelector(".answer details")&&expanded.open));
  assert((await page.textContent(".answer")).endsWith("继续检查后续项目"));
  assert.equal(await page.locator("#main").evaluate(el=>el.scrollTop),scroll);
  await page.click("#latest");
  await page.evaluate(()=>publish(0,{output:rows.a[0].output+"已完成。".repeat(50),state:"completed"}));
  await page.getByText(/你.*已完成/).first().waitFor();
  assert(await page.locator("#main").evaluate(el=>el.scrollHeight-el.scrollTop-el.clientHeight<2));
});

test("A rejection retries with the same request, and a timeout stays unconfirmed until history arrives",async t=>{
  const page=await launch(t);
  await send(page,"请求一");
  await page.evaluate(()=>finish(0,{error:"拒绝 <b>发送</b>",rejected:true}));
  await page.locator('[data-delivery="failed"]').waitFor();
  assert.match(await page.textContent(".delivery"),/发送失败.*拒绝 <b>发送<\/b>/);
  assert.equal(await page.locator(".delivery b").count(),0);
  await page.fill("#msg","下一条");
  await page.click(".retrySend");
  assert(await page.evaluate(()=>sends.length===2&&sends[0].request_id===sends[1].request_id&&sends[1].text==="请求一"));
  await page.evaluate(()=>{window.offline=true;finish(1,{error:"连接超时"})});
  await page.locator("#offline").waitFor();
  assert.match(await page.textContent(".delivery"),/待核对.*连接超时/);
  assert(await page.isDisabled(".retrySend"));
  await page.evaluate(()=>{window.offline=false;dispatchEvent(new Event("online"))});
  await page.locator("#compose").waitFor();
  assert.equal(await page.inputValue("#msg"),"下一条");
  assert.equal(await page.evaluate(()=>sends.length),2);
  await page.click(".retrySend");
  assert(await page.evaluate(()=>sends.length===3&&sends[0].request_id===sends[2].request_id));
  await page.evaluate(()=>publish(2,{output:"已收到"}));
  await page.getByText("已收到").waitFor();
  await page.evaluate(()=>finish(2,{error:"连接超时"}));
  assert.equal(await page.locator(".bubble").count(),1);
  assert.equal(await page.locator(".delivery").count(),0);
  assert.equal(await page.inputValue("#msg"),"下一条");
});

test("A delayed send stays in its session and never clears a different draft",async t=>{
  const page=await launch(t);
  const select=async sid=>{
    await page.click("#who");
    await page.click('[data-agent="'+sid+'"]');
  };
  await send(page,"会话 A 的消息");
  await page.fill("#msg","A 草稿");
  await select("b");
  await page.fill("#msg","B 草稿");
  await page.evaluate(()=>finish(0,{error:"连接超时"}));
  assert.equal(await page.locator(".bubble").count(),0);
  assert.equal(await page.inputValue("#msg"),"B 草稿");
  await select("a");
  await page.locator('[data-delivery="unknown"]').waitFor();
  assert.equal(await page.inputValue("#msg"),"A 草稿");
  await page.evaluate(()=>publish(0,{output:"迟到的回信"}));
  await page.getByText("迟到的回信").waitFor();
  assert.equal(await page.locator(".delivery").count(),0);
  assert.equal(await page.evaluate(()=>sends.length),1);
});

test("Two identical sends have independent receipts, even when history beats the ACK",async t=>{
  const page=await launch(t,true);
  await send(page,"继续");
  await send(page,"继续");
  await page.fill("#msg","第三条草稿");
  assert.equal(await page.locator('[data-delivery="sending"]').count(),2);
  const ids=await page.evaluate(()=>sends.map(s=>"phone-"+s.request_id.replaceAll("-","")));
  assert.notEqual(ids[0],ids[1]);
  await page.evaluate(()=>finish(1));
  await page.locator('[data-delivery="sent"]').waitFor();
  assert.deepEqual(await page.locator(".delivery span").allTextContents(),["你 · 发送中","你 · 已发送"]);
  await page.evaluate(ids=>{
    changes.push({cursor:"1",messages:ids.map((id,i)=>({
      record:"msg:"+id,id,sender:"user",body:"继续",state:i?"queued":"running"
    }))});
    dispatchEvent(new Event("online"));
  },ids);
  await page.locator("article").nth(1).waitFor();
  await page.evaluate(()=>finish(0,{error:"超时"}));
  assert.deepEqual(await page.locator("article").evaluateAll(nodes=>nodes.map(n=>n.dataset.key)),ids.map(id=>"msg:"+id));
  assert.equal(await page.locator(".bubble").count(),2);
  assert.equal(await page.locator(".delivery").count(),0);
  assert.equal(await page.inputValue("#msg"),"第三条草稿");
  assert.equal(await page.evaluate(()=>sends.length),2);
});

test("A long conversation keeps the reader's place through streaming progress and final replacement",async t=>{
  const page=await launch(t,true);
  await page.evaluate(()=>{
    window.update=(cursor,messages)=>{
      changes.push({cursor:String(cursor),messages});
      dispatchEvent(new Event("online"));
    };
    const history=Array.from({length:59},(_,i)=>({
      id:String(i),record:"msg:"+i,sender:"user",body:"旧问题"+i,output:"历史答案".repeat(300),state:"completed"
    }));
    window.liveRow={id:"live",record:"msg:live",sender:"user",body:"当前问题",state:"running"};
    update(1,[...history,liveRow]);
  });
  await page.locator("article").nth(59).waitFor();
  const top=await page.evaluate(()=>{
    const main=document.querySelector("#main");
    main.scrollTop=320;
    window.savedNodes=[...main.querySelectorAll("article")];
    return main.scrollTop;
  });
  assert(top>0);
  for(let i=1;i<=32;i++){
    await page.evaluate(i=>update(i+1,[{...liveRow,output:"进行中".repeat(i*24),
      steps:["查找文件和内容","修改文件","运行检查","步骤"+i]}]),i);
    await page.waitForFunction(i=>
      document.querySelector(".steps>ul li:last-child")?.textContent==="步骤"+i,i);
  }
  await page.evaluate(()=>update(34,[{...liveRow,state:"completed",output:"精简终答",steps:["查看文件","运行检查"]}]));
  await page.getByText("精简终答",{exact:true}).waitFor();
  assert.equal(await page.locator(".steps li:visible").count(),0);
  assert.equal(await page.locator("#main").evaluate(el=>el.scrollTop),top);
  assert(await page.evaluate(()=>savedNodes.every((n,i)=>n===document.querySelectorAll("article")[i])));
  assert.equal(await page.locator(".answer").last().textContent(),"精简终答");
  await page.click("#latest");
  await page.click(".steps summary");
  assert.deepEqual(await page.locator(".steps li:visible").allTextContents(),["查看文件","运行检查"]);
});
