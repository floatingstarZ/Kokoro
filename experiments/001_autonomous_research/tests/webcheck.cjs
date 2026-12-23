const {chromium}=require('playwright'),assert=require('node:assert/strict'),meta=JSON.parse(require("fs").readFileSync("desk/group.json","utf8"));
(async()=>{
 const b=await chromium.launch({channel:'chrome'}), p=await b.newPage(),errors=[]
 p.setDefaultTimeout(5000)
 p.on('pageerror',e=>errors.push(e.message));p.on('websocket',()=>errors.push('terminal'))
 await p.route('**/api',async route=>{
 const v=route.request().postDataJSON()
 if(v.mark||!['state','chat-inbox','read','history'].includes(v.action)){errors.push('unexpected '+v.action);return route.abort()}
 return route.continue()
 })
 for(const [name,rid] of [['OpenSTA',meta.room],['实验说明',meta.guide]]){
  await p.goto(new URL('/#chat/room-'+rid,process.env.LAB_URL).href);await p.locator('#chRooms .chosen').waitFor()
  assert.equal(await p.locator('#chRooms .chosen').getAttribute('data-room'),rid)
  await p.waitForTimeout(450)
  console.log(name,await p.locator('#chTitle').getAttribute('title'),await p.locator('#chRows [data-post]').count(),await p.locator('[data-pair]').count(),await p.locator('#chError').textContent())
  const rows=await p.locator('#chRows').textContent()
  if(rid===meta.guide){
    assert.ok(rows.includes('6.3 Astra'))
  }else{
   assert.ok(rows.includes('Master'))
   const titles=await p.locator('[data-pair]').evaluateAll(els=>els.map(e=>e.title))
   assert.ok(titles.includes('Master ↔ Servant'))
   for(const title of titles){
     const btn=p.locator('[data-pair][title="'+title+'"]')
     await btn.click()
     await p.locator('#chRows [data-pair-msg]').first().waitFor()
     await p.waitForTimeout(280)
     console.log(title,await p.locator('#chRows [data-pair-msg]').count(),await p.locator('#chRows [data-origin]').count())
   }
  }
 }
 console.log(errors);assert.deepEqual(errors,[]);await b.close()
})().catch(e=>{console.error(e);process.exit(1)})
