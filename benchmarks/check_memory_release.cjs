// Browser regression for the standalone file. Only public artifacts needed.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

async function run() {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PW_CHANNEL === "chromium" ? {} : { channel: "chrome" }),
  });
  try {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 970 },
      locale: "zh-CN",
      offline: true,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(6000);
    const issues = [];
    page.on("pageerror", (e) => issues.push(e.stack));
    page.on("request", (r) => {
      if (/^https?:/.test(r.url())) issues.push("External request " + r.url());
    });
    const home = pathToFileURL(path.join(__dirname, "leaderboard", "standalone.html")).href;
    const where = (target) => page.goto(home + target, { waitUntil: "load" });
    const checkWidth = async () =>
      assert.equal(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
        true,
      );
    const download = async (selector) => {
      const pending = page.waitForEvent("download");
      await page.locator(selector).first().click();
      const d = await pending;
      const bytes = fs.readFileSync(await d.path());
      return { file: d.suggestedFilename(), bytes };
    };
    await where("");
    await checkWidth();
    assert.equal(await page.locator("#mainTable tbody tr").count(), 32);
    assert.equal(await page.locator("#mainTable [data-entry=TrackB]").count(), 0);
    await page.click("#trackPlan summary");
    assert.match(await page.innerText("#trackTerms"), /4,096 token/);
    assert.match(await page.innerText("#trackTerms"), /最多 5 次|至多 5 次/);
    await page.click("#trackPlan summary");
    const sizes = { all: 23, test: 23, confirm: 16, Y528: 5 };
    for (const [panel, size] of Object.entries(sizes)) {
      await page.click(`[data-scope="${panel}"]`);
      assert.equal(await page.locator("#mainTable tr.measured").count(), size);
      assert.equal(await page.locator("#mainTable .sourceTitle").count(), 7);
      assert.equal(
        await page.evaluate((key) => {
          const p = memoryBook.panels[key];
          let last = Infinity;
          for (const row of document.querySelectorAll("#mainTable tr.measured")) {
            const id = row.dataset.entry,
              m = p[id === "hindsight" ? "native" : id];
            if (!m || m.mi > last) return false;
            last = m.mi;
            const cells = [...row.querySelectorAll("td[data-suite]")];
            if (
              cells.length !== 7 ||
              cells.some((td, i) => td.innerText !== showScore(m.scores[i]))
            )
              return false;
            const [mi, gain] = row.querySelectorAll("td.mainValue");
            if (mi.innerText !== showScore(m.mi)) return false;
            if (gain.innerText !== (p.none ? showScore(m.mi - p.none.mi, true) : "—")) return false;
          }
          return true;
        }, panel),
        true,
      );
      assert.equal(new URL(page.url()).searchParams.get("scope"), panel);
    }
    await page.selectOption("#methodFilter", { label: "程序检索" });
    assert.equal(await page.locator("#mainTable tbody tr").count(), 3);
    const csv = (await download("#mainExport")).bytes.toString("utf8");
    assert.equal(csv.split("\r\n").length, 4);
    assert.ok(csv.includes("Y528") && csv.includes("Index") && !csv.includes("Codex + Ask"));
    assert.ok(
      csv.includes("data URL") && csv.includes("huggingface.co/datasets/ai-hyz/MemoryAgentBench"),
    );
    await page.reload();
    assert.equal(await page.locator("#mainTable tbody tr").count(), 3);
    await page.click("#dataJump");
    assert.equal(await page.locator("#datasetUrls[open] [data-source]").count(), 8);
    const data = JSON.parse(fs.readFileSync(path.join(__dirname, "results", "datasets.json")));
    for (const [key, r] of Object.entries(data)) {
      const a = page.locator(`[data-source="${key}"] a`).first();
      assert.equal(await a.textContent(), r.url);
      assert.equal(await a.getAttribute("href"), r.url);
    }
    const names = await page
      .locator(".memDownloads a")
      .evaluateAll((as) => as.map((a) => a.dataset.packedAsset));
    assert.equal(names.length, 11);
    for (const name of names) {
      await page.waitForTimeout(145); // Avoid Chrome's rapid download throttle.
      const d = await download(`.memDownloads [data-packed-asset="${name}"]`);
      assert.equal(d.file, name);
      assert.ok(d.bytes.equals(fs.readFileSync(path.join(__dirname, "results", name))), name);
    }
    await Promise.all([
      page.waitForURL(/atlas=files.*algo=Index/),
      page.click("#mainTable tr[data-entry=Index] .toMethod"),
    ]);
    assert.match(await page.innerText(".fileDetail h2"), /Index/);
    const ids = await page
      .locator(".filesList [data-file]")
      .evaluateAll((as) => as.map((a) => a.dataset.file));
    assert.equal(new Set(ids).size, 52);
    for (const id of ids) {
      const entry = page.locator(`.filesList [data-file="${id}"]`);
      await entry.click();
      assert.equal(await entry.getAttribute("aria-current"), "true");
      assert.equal(new URL(page.url()).searchParams.get("algo"), id);
      assert.equal(await page.locator(".fileDetail li").count(), 3);
      assert.equal(await page.locator(".memSequence svg").count(), 1);
      const size = await page.locator(".memSequence svg").boundingBox();
      assert.ok(size.height > 140 && size.width > 450, id + " diagram");
      assert.equal(await page.locator(".methodScroll").count(), id === "TrackB" ? 0 : 1);
      assert.equal((await page.locator(".fileDetail .fileSource a").count()) >= 2, true);
    }
    await page.fill("#guideSearch", "this-does-not-match-any-profile");
    assert.equal(await page.locator(".emptyFiles").count(), 1);
    await page.fill("#guideSearch", "matched.py");
    assert.equal(await page.locator(".filesList [data-file]").count(), 2);
    await page.click(".filesList [data-file=AM8]");
    await page.click(".compareFile");
    assert.match(await page.innerText(".fileDetail h2"), /RM8/);
    assert.equal(await page.locator(".traceGrid article").count(), 2);
    await page.fill("#guideSearch", "");
    await page.click(".maTabs [data-view=flow]");
    await page.click(".maTabs [data-view=files]");
    assert.equal(await page.locator(".filesList [data-file]").count(), 52);
    await where("?view=file-search");
    assert.ok((await page.locator("#fsBoard a[data-packed-asset]").count()) >= 5);
    await where("?view=file-search&study=v2");
    assert.ok((await page.locator("#fsBoard a[data-packed-asset]").count()) >= 4);
    await where("?view=benchmark-guide#datasetUrls");
    assert.equal(await page.locator("#datasetUrls[open] [data-source]").count(), 8);
    await page.setViewportSize({ width: 390, height: 860 });
    await checkWidth();
    await where("?view=method-guide&atlas=files&algo=TrackB");
    await checkWidth();
    await page.selectOption("#chooseFile", "W2");
    assert.match(await page.innerText(".fileDetail h2"), /W2/);
    await checkWidth();
    await Promise.all([page.waitForURL(home + "?view=main"), page.locator(".brand").click()]);
    await page.locator("#mainTable tr.measured").first().waitFor();
    assert.equal(await page.locator("#mainTable tr.measured").count(), 23);
    await checkWidth();
    assert.deepEqual(issues, []);
    console.log(
      "Offline Chrome passed: 4 panels, 52 profiles, 8 sources, 11 downloads, desktop and mobile",
    );
  } finally {
    await browser.close();
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
