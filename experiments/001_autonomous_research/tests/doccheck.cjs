const assert = require("node:assert/strict");
const {chromium} = require("playwright");
const {pathToFileURL} = require("node:url");
const path = require("node:path");

(async () => {
  const browser = await chromium.launch();
  const url = pathToFileURL(path.join(__dirname, "../docs/DESIGN.html")).href;
  try {
    for (const width of [1360, 390, 320]) {
      const page = await browser.newPage({viewport:{width, height:800}});
      const external = [];
      page.on("request", request => { if (request.url() !== url) external.push(request.url()); });
      await page.goto(url);
      for (const section of await page.locator("details summary").all()) {
        if (!await section.evaluate(el=>el.parentElement.open)) await section.click();
      }
      assert.equal(await page.locator("details[open]").count(),4);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
      assert.deepEqual(external,[]);
      await page.close();
      console.log(width, "OK");
    }
  } finally {await browser.close();}
})().catch(e => {console.error(e); process.exitCode=1;});
