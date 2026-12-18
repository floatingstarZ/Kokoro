// NODE_PATH=... node --test tests/network/refresh_checks.cjs. No service, PTY or model.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("playwright");

async function fixture(t){
  const browser=await chromium.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage({locale:"zh-CN"});
  page.setDefaultTimeout(5000);
  const agent=sid=>({sid,name:"会话"+sid,thread:sid,state:"idle",terminal:"attached"});
  const state={cwd:"/demo",agents:[agent("a"),agent("b")],timers:[],running_count:0,agent_limit:20};
  const lab={page,state,version:1,cpu:10,requests:[],errors:[]};
  page.on("pageerror",e=>lab.errors.push(e.message));
  await page.routeWebSocket("**/*",()=>lab.errors.push("unexpected PTY"));
  await page.route("**/*",route=>{
    const request=route.request(),file=new URL(request.url()).pathname.slice(1)||"index.html";
    if(file!=="api"){
      if(!/^[a-z]+\.(js|css|html)$/.test(file)||file==="xterm.js"||file==="xterm.css")
        return route.fulfill({status:204});
      return route.fulfill({path:path.join(__dirname,"../../src/kokoro/web/static",file)});
    }
    const body=request.postDataJSON();
    lab.requests.push(body);
    if(body.action!=="state"||lab.fail)return route.fulfill({status:503,json:{error:"短暂故障"}});
    const system={cpu:[lab.cpu],memory:{percent:50},time:100,boot:1,load:[]};
    const version=lab.legacy?undefined:body.sid+"-"+lab.version;
    if(version&&body.state_version===version)return route.fulfill({json:{unchanged:true,system}});
    const messages=lab.messages||Array.from({length:35},(_,id)=>({id,sender:"user",ts:1,state:"completed",
      body:body.sid+"-"+id,output:lab.answer||"完成"}));
    const result={...state,system,messages,state_version:version};
    if(state.replies?.items){
      if(body.reply_version===state.replies.version)result.replies={version:body.reply_version};
      else delete result.state_version;
    }
    return route.fulfill({json:result});
  });
  await page.goto("https://refresh.test/#agent=a&view=log");
  await page.waitForSelector("#messages article");
  await page.evaluate(()=>{
    const original=agentList;
    window.lists=0;
    agentList=()=>{window.lists++;original()};
  });
  return lab;
}

test("条件轮询保留阅读与草稿，仍更新采样、运行时长、消息和连接状态",async t=>{
  const lab=await fixture(t),{page,state,requests}=lab;
  await page.fill("#prompt","保留这份草稿");
  const top=await page.locator("#scroll").evaluate(el=>el.scrollTop=500);
  lab.cpu=25;
  await page.getByText("25%",{exact:true}).waitFor();
  assert.equal(requests.at(-1).state_version,"a-1");
  assert.equal(await page.evaluate(()=>window.lists),0);
  assert.equal(await page.locator("#scroll").evaluate(el=>el.scrollTop),top);
  assert.equal(await page.inputValue("#prompt"),"保留这份草稿");

  Object.assign(state.agents[0],{state:"running",started:Date.now()/1000-5,active_id:"turn"});
  state.running_count=1;lab.answer="新的输出";lab.version++;
  await page.evaluate(()=>refresh(true));
  assert.equal(await page.locator(".response p").last().innerText(),lab.answer);
  const before=await page.innerText("#current");
  assert.match(before,/运行中/);
  await page.waitForFunction(text=>document.getElementById("current").innerText!==text,before);
  assert.equal(await page.evaluate(()=>window.lists),1);
  assert.match(await page.innerText("#agents"),/运行中/);

  lab.fail=true;
  await page.evaluate(()=>refresh(true));
  assert.equal(await page.innerText("#connectionText"),"重新连接中");
  lab.fail=false;
  await page.waitForSelector("#connection.online");
  assert.equal(requests.at(-1).state_version,null);
  assert.equal(await page.inputValue("#prompt"),"保留这份草稿");
  assert.match(await page.innerText("#notice"),/^其他窗口正在使用此终端/);
  lab.legacy=true;
  lab.answer="旧服务的更新";
  await page.evaluate(()=>refresh(true));
  assert.equal(await page.locator(".response p").last().innerText(),lab.answer);
  await page.evaluate(()=>refresh(true));
  assert.equal(requests.at(-1).state_version,null);
  assert.deepEqual(lab.errors,[]);
});

test("切换会话或回到前台都不复用旧视图，迟到的条件响应不能覆盖新页面",async t=>{
  const lab=await fixture(t),{page,requests}=lab;
  const hold=async()=>{
    let receive;
    const waiting=new Promise(resolve=>receive=resolve);
    await page.route("**/api",receive,{times:1});
    await page.evaluate(()=>{window.flight=refresh(true)});
    return waiting;
  };
  await page.fill("#prompt","A 草稿");
  const a=await hold();
  assert.equal(a.request().postDataJSON().state_version,"a-1");
  lab.cpu=37;
  await page.click('button.agent[data-sid="b"]');
  await page.getByText("b-34",{exact:true}).waitFor();
  assert.equal(requests.at(-1).state_version,null);
  await page.fill("#prompt","B 草稿");
  await a.fulfill({json:{unchanged:true,system:null}});
  await page.evaluate(()=>window.flight);
  assert.equal(await page.innerText(".cpu b"),"37%");
  assert.equal(await page.inputValue("#prompt"),"B 草稿");

  const b=await hold();
  const hide=hidden=>page.evaluate(hidden=>{
    Object.defineProperty(document,"hidden",{value:hidden,configurable:true});
    document.dispatchEvent(new Event("visibilitychange"));
  },hidden);
  await hide(true);
  lab.answer="后台期间完成";lab.version++;
  await hide(false);
  await page.locator(".response p").last().filter({hasText:lab.answer}).waitFor();
  assert.equal(requests.at(-1).state_version,null);
  await b.fulfill({status:503,json:{error:"迟到的错误"}});
  await page.evaluate(()=>window.flight);
  assert.equal(await page.innerText("#connectionText"),"本地服务已连接");
  assert.equal(await page.inputValue("#prompt"),"B 草稿");
  await page.click('button.agent[data-sid="a"]');
  await page.getByText("a-34",{exact:true}).waitFor();
  assert.equal(await page.inputValue("#prompt"),"A 草稿");
  assert.deepEqual(lab.errors,[]);
});

test("状态正文中途截断后自动恢复，不重发失败的操作",async t=>{
  const {page,requests,errors}=await fixture(t);
  await page.fill("#prompt","不能重发");
  await page.click("#send");
  await page.locator("#notice").filter({hasText:"短暂故障"}).waitFor();
  await page.route("**/api",r=>r.fulfill({contentType:"application/json",body:'{"agents":'}),{times:1});
  await page.evaluate(()=>refresh(true));
  assert.equal(await page.innerText("#connectionText"),"重新连接中");
  await page.waitForSelector("#connection.online");
  assert.equal(requests.filter(r=>r.action==="send").length,1);
  assert.equal(await page.inputValue("#prompt"),"不能重发");
  assert.deepEqual(errors,[]);
});

test("星图宽度变化时即使同一批会话也重新排布",async t=>{
  const {page,requests,errors}=await fixture(t);
  await page.click("#networkLink");
  await page.locator(".star").first().waitFor();
  const box=()=>page.getAttribute("#atlas","viewBox");
  const desktop=await box();
  await page.evaluate(()=>refresh(true));
  assert(requests.at(-1).state_version);
  await page.setViewportSize({width:360,height:740});
  await page.evaluate(()=>refresh(true));
  assert.notEqual(await box(),desktop);
  assert.deepEqual(errors,[]);
});

for(const final of [false,true])for(const same of [false,true]){
  test("连续换轮首帧计时 · "+(final?"有":"无")+"最终回复 · 正文"+(same?"相同":"变化"),async t=>{
    const lab=await fixture(t),{page,state,requests}=lab;
    const now=1760100000;
    // Fix only Date. Leave scheduled reads and animation frames running normally.
    const clock=sec=>page.clock.setFixedTime(new Date((now+sec)*1000));
    const start=(id,started,body)=>{
      Object.assign(state.agents[0],{active_id:id,started:now+started,state:"running"});
      state.running_count=1;
      lab.version++;
      return {id,ts:now+started,body,sender:"user",state:"running",output:"核对中"};
    };
    await clock(0);
    lab.messages=[start("A",0,"核对清单")];
    await page.evaluate(()=>refresh(true));
    assert.match(await page.innerText("#current"),/运行中 · 0s/);
    await clock(4);
    await page.waitForFunction(()=>$("current").textContent.includes("4s"));
    assert.match(await page.innerText("#agents"),/运行中 · 4s/);
    assert.equal(requests.at(-1).state_version,"a-2");
    assert.equal(await page.evaluate(()=>window.lists),1);
    await page.evaluate(()=>{
      const clocks=()=>["#current small","#agents .active small"].map(q=>document.querySelector(q).textContent.split(" · ")[1]);
      const observer=new MutationObserver(()=>{
        const row=$("messages").lastElementChild;
        if(current().active_id!=="B"||row.dataset.record!=="msg:B")return;
        observer.disconnect();
        const dom=clocks(),body=row.querySelector(".bubble").textContent;
        requestAnimationFrame(()=>{window.firstFrame={dom,paint:clocks(),body}});
      });
      observer.observe($("messages"),{childList:true});
    });
    const body=same?"核对清单":"复查总额";
    Object.assign(lab.messages[0],{state:"completed",output:final?"已核对":""});
    if(final)state.replies={version:"r2",scope:"test",items:[{sid:"a",seq:1,preview:"已核对"}]};
    lab.messages.push(start("B",4,body));
    await page.waitForFunction(()=>window.firstFrame);
    assert.deepEqual(await page.evaluate(()=>window.firstFrame),{dom:["0s","0s"],paint:["0s","0s"],body});
    if(final){
      await page.evaluate(()=>refresh(true));
      assert.equal(requests.at(-1).reply_version,"r2");
      assert.equal(requests.at(-1).state_version,null);
    }
    const lists=await page.evaluate(()=>window.lists);
    await clock(7);
    await page.waitForFunction(()=>$("current").textContent.includes("3s"));
    assert.match(await page.innerText("#agents"),/运行中 · 3s/);
    assert.equal(await page.evaluate(()=>window.lists),lists);
    assert.deepEqual(lab.errors,[]);
  });
}
