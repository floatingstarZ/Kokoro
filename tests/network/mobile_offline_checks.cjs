// Synthetic Android bridge. No device, credentials, network or persistent browser profile.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");

async function launch(t,delta=false){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:360,height:720}});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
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
    const agents=["a","b","c"].map(sid=>({sid,name:"测试"+sid,state:"idle",goal:{count:3,done:1}}));
    const rows=(sid,count)=>Array.from({length:count},(_,i)=>({
      record:sid+(i+1),ts:1,sender:"user",state:"completed",body:sid+" 消息 "+(i+1),output:"合成回复"
    }));
    const remote={a:rows("a",70),b:rows("b",41),c:rows("c",3)};
    window.extend=()=>{remote.b=rows("b",101)};
    const db={a:[],b:rows("b",40),c:[]};
    window.calls=[];
    window.mode="waiting";
    window.blocked=[];
    window.historyBusy=0;
    window.maxBusy=0;
    window.holdHistory=true;
    window.release=()=>{while(blocked.length)blocked.shift()()};
    function pageOf(list,before){
      const end=before?list.findIndex(m=>m.record===before):list.length;
      return {messages:list.slice(Math.max(0,end-30),end),has_more:end>30};
    }
    const cursors={a:{cursor:"a0",complete:true},b:{cursor:"b0",complete:true},c:{cursor:"c0",complete:true}};
    window.KoKoRo={supportsCache:()=>true,supportsDelta:()=>delta,request(id,json){
      const body=JSON.parse(json),{action,sid,before}=body;
      calls.push({action,sid,before,cursor:body.cursor});
      const finish=data=>queueMicrotask(()=>mobileResult(id,structuredClone(data)));
      const at=1735700000;
      if(action==="cache-list")return finish({agents,sid:"b",synced_at:at,cursors:delta?cursors:{}});
      if(delta && action==="list")return finish({agents,history_sync:1,delta:1});
      if(delta && action==="sync"){
        if(!body.foreground)return finish({unchanged:true,writable:true});
        const meta={delta:1,history_sync:1,writable:true,view_version:"version",agents};
        if(mode==="waiting")return blocked.push(()=>finish({...meta,messages:null}));
        if(body.cursor==="b0")return finish({...meta,cursor:"b1",base_cursor:"b0",messages:[
          {record:"b39",omit_body:true,append_output:"后缀",state:"running",steps:["查找文件和内容"]},
          remote.b[40]
        ]});
        return finish({...meta,messages:null});
      }
      if(delta && action==="cache-save"){
        const {cursor,base_cursor,messages}=body;
        if(base_cursor!==cursors[sid].cursor)return finish({error:"stale"});
        const patched=[];
        for(const m of messages){
          const old=db[sid].find(r=>r.record===m.record);
          if(old){
            old.output+=m.append_output;
            old.steps=m.steps;
            old.state=m.state;
            patched.push(old);
          }else db[sid].push(m);
        }
        cursors[sid].cursor=cursor;
        return finish({cursor,complete:true,synced_at:at+1,patched});
      }
      if(action==="cache-read"){
        const page={...pageOf(db[sid],before),synced_at:at,complete:true};
        if(window.holdLocal){
          page.messages=page.messages.map(m=>({...m,body:"迟到的旧记录"}));
          window.late=()=>finish(page);
        }else finish(page);
        return;
      }
      if(action==="cache-select"||action==="cache-index")return finish({});
      if(action==="cache-save"){
        const records=new Map(db[sid].map(m=>[m.record,m]));
        for(const m of body.messages)records.set(m.record,m);
        db[sid]=remote[sid].filter(m=>records.has(m.record));
        const complete=db[sid].length===remote[sid].length;
        const gap=remote[sid].findLast((m,i)=>i&&records.has(m.record)&&!records.has(remote[sid][i-1].record));
        return finish({complete,resume:gap?.record||null,synced_at:at+100});
      }
      function answer(){
        if(mode==="paused"||mode==="revoked")return finish({error:"访问已关闭",access:mode});
        if(mode==="offline")return finish({error:"连接中断"});
        if(action==="send")return finish({ok:true});
        const target=sid||"b";
        const page=pageOf(remote[target],before);
        if(mode==="legacy")return finish({agents,writable:false,messages:[{id:1,body:"旧服务消息"}]});
        if(action==="history")return finish({...page,history_sync:1});
        finish({agents,initial_sid:target,writable:true,history_sync:1,...page});
      }
      if(action==="history"){
        maxBusy=Math.max(maxBusy,++historyBusy);
        const reply=()=>{historyBusy--;answer()};
        return holdHistory?blocked.push(reply):reply();
      }
      if(mode==="waiting")return blocked.push(answer);
      answer();
    }};
  },delta);
  await page.goto("https://mobile.invalid/index.html");
  await page.getByText("b 消息 40",{exact:true}).waitFor();
  return page;
}

test("Android reads local pages before connection, keeps the scroll anchor and changes sessions offline",async t=>{
  const page=await launch(t);
  assert.deepEqual(await page.evaluate(()=>calls.map(c=>c.action)),["cache-list","cache-read","list"]);
  assert.match(await page.textContent("#offline"),/离线只读.*\d+:\d+.*同步/);
  for(const id of ["compose","tabs","goalStrip"])assert(await page.isHidden("#"+id));
  assert(await page.isDisabled("#send"));
  const first=page.locator('article[data-key="b11"]');
  await page.locator("#main").evaluate(m=>m.scrollTop=0);
  const y=(await first.boundingBox()).y;
  await page.click("#older");
  await page.getByText("b 消息 1",{exact:true}).waitFor();
  assert(Math.abs((await first.boundingBox()).y-y)<2);
  assert.equal(await page.locator("article").count(),40);
  for(const id of ["a","b"]){
    await page.click("#who");
    await page.click('[data-agent="'+id+'"]');
    if(id==="a")await page.getByText("本机暂未保存此会话的消息").waitFor();
    else await page.getByText("b 消息 40",{exact:true}).waitFor();
  }
  assert.equal(await page.evaluate(()=>calls.filter(c=>c.action==="list").length),1);
  await page.evaluate(()=>{mode="offline";release()});
  await page.getByText("b 消息 40",{exact:true}).waitFor();
  await page.evaluate(()=>{mode="legacy";dispatchEvent(new Event("online"))});
  await page.getByText("旧服务消息",{exact:true}).waitFor();
  assert(!(await page.evaluate(()=>calls.some(c=>["cache-index","cache-save","send","history"].includes(c.action)))));
});

test("Android syncs active sessions in order without delaying writes and locks on authenticated denial",async t=>{
  const page=await launch(t);
  await page.evaluate(()=>{mode="ready";release()});
  await page.getByText("b 消息 41",{exact:true}).waitFor();
  await page.waitForFunction(()=>historyBusy===1);
  assert.equal(await page.evaluate(()=>calls.find(c=>c.action==="cache-save").sid),"b");
  assert.equal(await page.evaluate(()=>calls.find(c=>c.action==="history").sid),"a");
  await page.fill("#msg","合成消息");
  await page.click("#send");
  await page.waitForFunction(()=>calls.some(c=>c.action==="send"&&c.sid==="b"));
  await page.click("#who");
  assert.match(await page.textContent("#syncProgress"),/还剩 2 个会话/);
  await page.evaluate(()=>{holdHistory=false;release()});
  await page.getByText("全部会话已同步").waitFor();
  await page.click('[data-act="close"]');
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c.action==="history").map(c=>[c.sid,c.before||null])),
    [["a",null],["c",null],["a","a41"],["a","a11"]]);
  assert.equal(await page.evaluate(()=>maxBusy),1);
  assert.equal(await page.locator('article[data-key^="a"]').count(),0);
  await page.fill("#msg","保留草稿");
  await page.evaluate(()=>{mode="offline";dispatchEvent(new Event("online"))});
  await page.locator("#offline").waitFor();
  assert(await page.isHidden("#compose"));
  assert(await page.isHidden("#goalStrip"));
  assert(await page.getByText("b 消息 41",{exact:true}).isVisible());
  await page.click("#who");
  await page.click('[data-agent="a"]');
  await page.getByText("a 消息 70",{exact:true}).waitFor();
  await page.click("#older");
  await page.getByText("a 消息 11",{exact:true}).waitFor();
  assert.equal(await page.locator('article[data-key^="b"]').count(),0);
  for(const access of ["paused","revoked"]){
    await page.evaluate(()=>{mode="ready";dispatchEvent(new Event("online"))});
    await page.locator("#compose").waitFor();
    if(access==="paused"){
      assert(await page.getByText("a 消息 11",{exact:true}).isVisible());
      assert(!(await page.evaluate(()=>calls.some(c=>c.action==="history"&&c.sid==="b"))));
    }
    await page.evaluate(mode=>{window.mode=mode;dispatchEvent(new Event("online"))},access);
    await page.getByText(/访问已关闭/).waitFor();
    assert.equal(await page.locator("article").count(),0);
    assert(await page.isHidden("#compose"));
    assert(await page.isHidden("#offline"));
    assert(!(await page.textContent("#who")).includes("测试"));
  }
});

test("Running replies do not starve history, and late local reads cannot replace live rows",async t=>{
  const page=await launch(t);
  await page.evaluate(()=>{extend();mode="ready";release()});
  await page.getByText("b 消息 101",{exact:true}).waitFor();
  for(const [sid,before] of [["a",null],["c",null],["b","b72"]]){
    await page.waitForFunction(([id,anchor])=>calls.some(c=>c.action==="history"&&c.sid===id&&(c.before||null)===anchor),[sid,before]);
    await page.fill("#msg","更新"+sid);
    await page.click("#send");
    await page.waitForFunction(()=>document.getElementById("msg").value==="");
    await page.evaluate(()=>release());
  }
  await page.evaluate(()=>{holdHistory=false;release()});
  await page.click("#who");
  await page.getByText("全部会话已同步").waitFor();
  const tasks=await page.evaluate(()=>calls.filter(c=>c.action==="history").map(c=>c.before||c.sid));
  assert.deepEqual(tasks,["a","c","b72","a41","b42","a11"]);
  assert.equal(await page.locator("article").count(),30);
  await page.evaluate(()=>{window.holdLocal=true});
  await page.click('[data-agent="a"]');
  await page.waitForFunction(()=>!!window.late);
  await page.evaluate(()=>dispatchEvent(new Event("online")));
  await page.getByText("a 消息 70",{exact:true}).waitFor();
  await page.evaluate(()=>late());
  assert.equal(await page.getByText("迟到的旧记录").count(),0);
  assert.equal(await page.locator('article[data-key^="b"]').count(),0);
});

test("A warm link requests cursors only, merges patches in place and does not replay on reconnect",async t=>{
  const page=await launch(t,true);
  await page.evaluate(()=>release());
  await page.locator("#compose").waitFor();
  await page.waitForFunction(()=>calls.filter(c=>c.action==="sync").length===3);
  assert.equal(await page.evaluate(()=>calls.filter(c=>["cache-save","state","history"].includes(c.action)).length),0);
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c.action==="sync").map(c=>c.cursor)),["b0","a0","c0"]);
  await page.evaluate(()=>{mode="ready";dispatchEvent(new Event("online"))});
  await page.getByText("查找文件和内容").waitFor();
  assert.equal(await page.locator('article[data-key="b39"] .answer').textContent(),"合成回复后缀");
  assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll("article")].slice(-3).map(m=>m.dataset.key)),
    ["b39","b40","b41"]);
  await page.evaluate(()=>dispatchEvent(new Event("online")));
  await page.waitForFunction(()=>calls.some(c=>c.action==="sync"&&c.cursor==="b1"));
  assert.equal(await page.evaluate(()=>calls.filter(c=>c.action==="cache-save").length),1);
});
