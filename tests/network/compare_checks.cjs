const {test} = require("node:test");
const assert = require("node:assert/strict");
const {chromium} = require("playwright");
const {TEST_PORT,TEST_KEY,TEST_CWD,TEST_ROOT,REPORT} = process.env;

async function openComparison(t,width=1120){
  const browser=await chromium.launch();
  const page=await browser.newPage({viewport:{width,height:width<640?730:870},permissions:["clipboard-read","clipboard-write"]});
  page.setDefaultTimeout(4500);
  const errors=[],unexpected=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(r.method()==="POST"&&!["state","compare_forks","list"].includes(r.postDataJSON().action))unexpected.push(r.url());
  });
  t.after(async()=>{await browser.close();assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[])});
  await page.addInitScript(([dir,sid])=>sessionStorage.setItem("agent:"+dir,sid),[TEST_CWD,TEST_ROOT]);
  await page.goto("http://127.0.0.1:"+TEST_PORT+"/#key="+TEST_KEY);
  async function open(){
    if(width<640)await page.click("#toggle");
    await page.getByRole("button",{name:"会话操作 小步试点"}).click();
    await page.click("[data-op=compare]");
    await page.waitForSelector("#branches article");
  }
  await open();
  const select=async name=>{
    await page.selectOption("#otherBranch",{label:name});
    await page.waitForSelector("#branches section:nth-child(2) h3");
  };
  const shot=async name=>{
    if(REPORT)await page.locator("#comparison").screenshot({path:REPORT+"/"+name+".png"});
  };
  return {page,open,select,shot};
}

test("关闭的父会话、同源不同分叉点、复制与追加",async t=>{
  const {page,open,select,shot}=await openComparison(t);
  const cards=page.locator("#branches article");
  assert.equal(await cards.count(),3);
  assert.match(await page.innerText("#forkPoint"),/101 轮.*原案（已关闭）.*base-100/);
  assert.doesNotMatch(await page.innerText("#otherBranch"),/相同提问/);
  assert.doesNotMatch(await page.innerText("#mergeTarget"),/原案/);
  await select("分批开放");
  assert.equal(await cards.count(),3);
  assert.doesNotMatch(await page.innerText("#branches"),/共同答复|中间消息/);
  await cards.nth(0).locator("button").click();
  await cards.nth(1).locator("button").click();
  const draft=await page.inputValue("#mergeText");
  assert.match(draft,/小步试点 · 轮次 pilot-01.*\n先邀请/);
  assert.match(draft,/原案（已关闭） · 由 分批开放 继承 · 轮次 launch-1.*\n本周/);
  await shot("sibling");
  await page.fill("#mergeText","已有输入");
  await page.click("#useMerge");
  await page.waitForSelector("#prompt");
  assert.equal(await page.inputValue("#prompt"),"已有输入");
  await open();
  await select("分批开放");
  await cards.nth(2).locator("button").click();
  const edited=await page.inputValue("#mergeText")+"\n保留编辑";
  await page.fill("#mergeText",edited);
  await page.click("#copyMerge");
  await page.getByText("草稿已复制").waitFor();
  assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),edited);
  await page.click("#useMerge");
  await page.waitForSelector("#comparison",{state:"hidden"});
  assert.equal(await page.inputValue("#prompt"),"已有输入\n\n"+edited);
});

test("窄屏空分支与超长内容",async t=>{
  const {page,select,shot}=await openComparison(t,350);
  await select("空分支");
  assert.match(await page.innerText("#branches"),/暂无/);
  await shot("narrow");
  await select("长文本");
  assert.equal(await page.locator("#branches article b").count(),2);
  assert.equal(await page.locator("#comparison, #branches section").evaluateAll(els=>els.every(x=>x.scrollWidth<=x.clientWidth)),true);
  await page.locator("#branches article button").last().click();
  assert.ok((await page.inputValue("#mergeText")).endsWith("尾部"));
  await page.click("#useMerge");
  await page.getByText(/超过 50000/).waitFor();
  assert.equal(await page.inputValue("#prompt"),"");
});

test("删除唯一的中间分支后仍可从根和孙辈双向进入",async t=>{
  const {page}=await openComparison(t);
  for(const [from,to] of [["旧方案","修订版"],["修订版","旧方案"]]){
    await page.click("#endCompare");
    await page.getByRole("button",{name:"会话操作 "+from}).click();
    await page.click("[data-op=compare]");
    await page.waitForSelector("#branches article");
    assert.equal(await page.innerText("#otherBranch"),to);
    assert.match(await page.innerText("#forkPoint"),/共同历史 1 轮 · 旧方案/);
    assert.match(await page.innerText("#branches"),/已移除来源/);
    assert.deepEqual(await page.locator(".forkAnswer").allTextContents(),["中间答复","最后答复"]);
  }
});
