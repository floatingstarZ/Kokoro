const { chromium } = require("playwright"),
  assert = require("node:assert/strict"),
  fs = require("fs");
(async () => {
  const browser = await chromium.launch({ headless: true, channel: "chrome" });
  try {
    const page = await browser.newPage({
      viewport: { width: 1280, height: 960 },
      locale: "zh-CN",
    });
    page.setDefaultTimeout(3500);
    const issues = [];
    page.on("pageerror", (e) => issues.push(e.message));
    page.on("response", (r) => {
      if (r.status() >= 400) issues.push(r.url());
    });
    const local = require("node:url").pathToFileURL(
      require("node:path").join(__dirname, "leaderboard/index.html"),
    ).href;
    const url = process.argv[2] || local;
    await page.goto(url);
    async function openTab(key, selector = "nav [data-page=" + key + "]") {
      // Each tab navigates to a separate document. A count() on the previous
      // document can otherwise return zero before Chrome commits the new one.
      const tab = page.locator(selector);
      const target = await tab.evaluate((link) => link.href);
      await Promise.all([
        page.waitForURL(target, { waitUntil: "load" }),
        tab.click(),
      ]);
      await page.locator("nav [data-page=" + key + "][aria-current=page]").waitFor();
    }
    const count = (s) => page.locator(s).count(),
      txt = (s) => page.locator(s).first().innerText();

    assert.equal(await txt("#mainBoard h1"), "Memory Leaderboard");
    assert.deepEqual(await page.evaluate(()=>CITATIONS.mini900),JSON.parse(fs.readFileSync(
      require("node:path").join(__dirname,"expansion/mini900.lock.json"),"utf8")));
    assert.match(await txt("#mainBoard .title"),/Mini900/);
    assert.match(await txt("#mainTable thead"),/MEME · n=144/);
    assert.match(await txt("#mainTable thead"),/MemoryAgentBench · n=56/);
    await page.click("#sample900 summary");
    assert.match(await txt("#sampleDetails"),/未作答或判分/);
    await page.click("#sample900 summary");
    assert.equal(await count("#mainTable tbody tr"), 32);
    assert.equal(await count("#mainTable thead th"), 12);
    assert.equal(await count("#mainTable tbody .mainValue"), 64);
    assert.match(await txt("#mainSetup"), /Hindsight AMB/);
    assert.equal(await count("#mainTable .measured"), 23);
    assert.equal(await count("#mainTable .measured td.mainValue"), 46);
    assert.equal(await count("#miniEvidence article"), 4);
    assert.equal(await count("#mainTable .partial"), 0);
    assert.equal(await count("#extensionPanel .qaCompare tbody tr"), 5);
    assert.equal(await count("#pairFive tbody tr"),5);
    assert.match(await txt("#pairFive tbody tr"), /101 \/ 79.*\+2\.02.*-1\.00, 4\.87/s);
    assert.equal(await count("#memoryFive tbody tr"),6);
    assert.equal(await count("#rerankScores tbody tr"),5);
    assert.match(await txt("#rerankScores tfoot"), /65[.]80.*74[.]27.*[+]8[.]47.*5[.]80, 11[.]19.*106 \/ 45/s);
    assert.match(await txt("#rerankScores tbody tr:nth-child(3)"), /-5[.]71/);
    for (const method of ["mem0", "rawrag"]) {
      const row = "#mainTable [data-entry=" + method + "]";
      assert.equal(
        await txt(row + " td:nth-child(6)"),
        await page.evaluate(
          (k) => CITATIONS.locomo140.methods[k].accuracy.toFixed(2),
          method,
        ),
      );
      const expected=await page.evaluate(k=>Object.values(CITATIONS.complete700.methods[k].cells).map(x=>x.toFixed(2)),method);
      for(const col of [5,6,7,8,9])assert.equal(await txt(row+" td:nth-child("+col+")"),expected[col-5]);
      await page.click(row + " [data-formal]");
      assert.match(await txt("dialog"), /complete check/);
      await page.keyboard.press("Escape");
    }
    assert.ok(
      await page.evaluate(() =>
        Object.entries(CITATIONS.complete700.methods).every(([id, m]) => {
          const values = Array.from(
            document.querySelectorAll(
              '#mainTable tr[data-entry="' + id + '"] td.mainValue',
            ),
            (el) => parseFloat(el.innerText),
          );
          return (
            values.length === 2 &&
            Math.abs(values[0] - m.index) < 0.00501 &&
            Math.abs(values[1] - m.gain) < 0.00501
          );
        }),
      ),
    );
    await page.click("[data-formal=workspace]");
    assert.match(await txt("dialog"), /mini700 verify/);
    await page.keyboard.press("Escape");
    await page.click("#miniEvidence summary");
    assert.equal(await count("#miniEvidence tbody tr"), 5);
    await page.click("#miniEvidence summary");
    assert.deepEqual(
      await page.evaluate(() => {
        const row = { long: 100, locomo: 50, replay: 0, beam: 25, life: 75 };
        const base = { ...row, long: 0 };
        return [
          formalScores(row, base),
          formalScores({ ...row, life: null }, base),
          formalScores(base, {}),
          formalScores(base, row),
        ];
      }),
      [
        [50, 20],
        [null, null],
        [30, null],
        [30, -20],
      ],
    );
    assert.equal(await count("#mainTable td[data-extra]"),64);
    assert.equal(await count('#mainTable td[data-extra][aria-label="未评测"]'),30);
    const nativeCells=await page.locator("#mainTable [data-entry=hindsight] td").allTextContents();
    assert.deepEqual(nativeCells.slice(2,8),["51.27","61.43","32.86","43.57","47.08","71.43"]);
    assert.deepEqual(nativeCells.slice(-2),["29.96","15.12"]);
    assert.match(await txt("#native900 tbody tr:nth-child(2)"),/30 \/ 54/);
    await page.click("#native900 details:first-of-type summary");
    assert.match(await txt("#native900"),/Jasper.*23 \/ 119/s);
    await page.click("#native900 details:first-of-type summary");
    for (const id of ["memora","evermemos"]) {
      await page.click('[data-formal="'+id+'"]');
      assert.match(await txt("dialog"), /暂不计分/);
      await page.keyboard.press("Escape");
    }
    await page.click("#mainRules");
    assert.match(await txt("dialog"), /独立会话/);
    await page.keyboard.press("Escape");
    await page.click('[data-formal="hindsight"]');
    assert.match(await txt("dialog"), /原生写入/);
    await page.keyboard.press("Escape");
    const dl = page.waitForEvent("download");
    await page.click("#mainExport");
    const template = fs.readFileSync(await (await dl).path(), "utf8");
    assert.equal(template.split("\r\n").length, 33);
    assert.match(template, /MEME .*MemoryAgentBench/);
    assert.match(template, /Codex \+ KoKoRo/);
    assert.match(template, /原生 Recall.*29[.]960.*15[.]124/);
    await openTab("results");
    assert.equal(await count("tbody tr"), 15);
    assert.equal(await count("[data-score=sAll].best"), 2);
    assert.equal(await txt(".method strong"), "RAW-RAG");
    await page.click("[data-col=sAll]");
    assert.equal(await txt(".method strong"), "GrepMem · 单次");
    await page.click("[data-col=lAll]");
    assert.equal(await txt(".method strong"), "KoKoRo Workspace");
    await page.click("#format");
    assert.equal(await txt("[data-score=lAll]"), "22 / 60");
    await page.click("[data-score=sAll]");
    assert.match(await txt("dialog"), /87.27%/);
    await page.keyboard.press("Escape");
    await page.fill("#query", "Mem0");
    assert.equal(await count("tbody tr"), 1);
    await page.click("[data-method]");
    assert.match(await txt("dialog"), /LightMem/);
    await page.click(".close");
    await page.fill("#query", "");
    await page.selectOption("#filter", "组件");
    assert.equal(await count("tbody tr"), 7);
    await page.fill("#query", "NoMatch");
    await page.click("#reset");
    await page.click("#updates");
    assert.equal(await count("dialog article"), 7);
    await page.click("[data-goto=imprint]");
    assert.equal(await count("tbody tr"), 1);
    await page.click("#format");
    for (const [tab, n] of Object.entries({
      v2: 9,
      qa: 4,
      retain: 2,
      forget: 5,
      privacy: 3,
      public: 3,
      all: 41,
    })) {
      await page.click("[data-tab=" + tab + "]");
      assert.equal(await count("tbody tr"), n);
      if (tab === "v2") {
        assert.equal(
          await txt("[data-row=mc-Workspace] [data-score=v2mc]"),
          "30.00%",
        );
        assert.equal(
          await txt("[data-row=agentrunbook-r] [data-score=v2smallSec]"),
          "26.9 s",
        );
        assert.equal(await count("[data-score=v2small].best"), 0);
        await page.click("[data-row=mc-Workspace] [data-score=v2mc]");
        assert.match(await txt("dialog"), /改对 2 道/);
        await page.keyboard.press("Escape");
      }
      if (tab === "forget") assert.equal(await txt(".method strong"), "TEPA");
      if (tab === "public") assert.equal(await count(".best"), 0);
    }
    assert.equal(await count("[data-score]"), 187);
    assert.equal(await count("[data-col]"), 39);
    assert.equal(await count("[data-row=oracle] .best"), 0);
    assert.equal(await count("[data-row=constant] [data-score=L1]"), 1);
    assert.equal(await count("[data-row=constant] [data-score=sAll]"), 0);
    assert.equal(await count("tbody .cite time"), 41);
    assert.equal(await count("thead .cite time"), 21);
    const refIds = await page
      .locator(".cite")
      .evaluateAll((nodes) => [...new Set(nodes.map((el) => el.dataset.ref))]);
    assert.equal(refIds.length, 33);
    for (const id of refIds) {
      await page
        .locator('.cite[data-ref="' + id + '"]')
        .first()
        .evaluate((b) => b.click());
      assert((await txt("dialog .source")).includes("[" + id + "]"));
      assert.match(
        await page.locator("dialog .source a").first().getAttribute("href"),
        /^https:\/\//,
      );
      await page.keyboard.press("Escape");
    }
    await page.click("#sources");
    assert.equal(await count("dialog .source"), 42);
    await page.keyboard.press("Escape");
    await page.click("#versions");
    // The public package contains the version manifest. Historical workspaces stay local.
    assert.equal(await count("dialog .source"), await page.evaluate(() => HISTORY.length));
    assert.equal(await count("dialog .source a"), 0);
    assert.match(await txt("dialog"), /公开版 v039/);
    await page.keyboard.press("Escape");
    const down = page.waitForEvent("download");
    await page.click("#export");
    const file = await down;
    assert.equal(
      fs.readFileSync(await file.path(), "utf8").split("\r\n").length,
      42,
    );
    const csv = fs.readFileSync(await file.path(), "utf8");
    assert(
      csv.includes("2024-10-14 · [10]") &&
        csv.includes("https://arxiv.org/abs/2610.30755v1"),
    );
    await page.setViewportSize({ width: 390, height: 820 });
    await page.goto(local + "?view=retrieval");
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await page.evaluate(
      () => (document.querySelector(".scroll").scrollLeft = 800),
    );
    assert((await page.locator(".method").first().boundingBox()).x >= 0);
    await page.goto(local + "?view=retrieval");
    assert.equal(await count("tbody tr"), 15);
    await page.click("[data-score=sAll]");
    assert.match(await txt("dialog .receipt code"), /^[0-9a-f]{64}$/);
    await page.keyboard.press("Escape");
    for (const [id, n] of [
      ["workflow", 0],
      ["methods", 46],
      ["benchmarks", 17],
      ["records", 13],
    ]) {
      await openTab(id);
      await page.waitForSelector('[aria-current=page][data-page="' + id + '"]');
      assert(
        await page.evaluate(
          () => document.documentElement.scrollWidth === innerWidth,
        ),
      );
      if (id === "workflow") {
        assert.equal(await count("#workflow li"), 15);
        assert.equal(await count("#coverageSummary a"), 4);
      } else {
        assert.equal(await count("#records tbody tr"), n);
        if (id === "methods") {
          await page.selectOption("#regFilter", "仅文献");
          assert.equal(await count("#records tbody tr"), 3);
          await page.selectOption("#regFilter", "源码核对");
          assert.equal(await count("#records tbody tr"), 2);
        }
        if (id === "benchmarks") {
          await page.selectOption("#regFilter", "已校准");
          assert.equal(await count("#records tbody tr"), 2);
        }
        if (id === "records") {
          await page.fill("#regSearch", "mc1");
          await page.click('[data-record="v2"]');
          assert.match(await txt("dialog"), /rescore_v2/);
          await page.keyboard.press("Escape");
        }
      }
    }
    await page.goto(url + "?view=benchmark-guide#extensionGuide");
    assert(await page.locator("#extensionGuide").evaluate(el=>el.open));
    assert.match(await txt("#extensionGuide"), /1,168/);
    await page.goto(url + "?view=benchmark-guide");
    assert.equal(await count(".guideCard"), 17);
    // Every displayed score and context size in the walkthroughs comes from a public task ledger.
    const tourSize = page.viewportSize();
    assert.deepEqual(
      await page
        .locator(".btOverview tbody tr:last-child td")
        .allTextContents(),
      ["5,032", "700", "217", "", ""],
    );
    assert.equal(await count(".btChapter"), 6);
    assert.equal(await count("#benchTour [data-suite]"), 6);
    for (const [suite, n] of Object.entries({
      locomo: 5,
      long: 3,
      replay: 3,
      beam: 3,
      life: 3,
      sde: 3,
    })) {
      await page.click(`#benchTour [data-suite="${suite}"]`);
      const chapter = "#bt-" + suite;
      assert.equal(await count(chapter + " h3"), 6);
      const diagram = await txt(chapter + ' pre[aria-label="评测流程图"]');
      assert.match(diagram, /──►/);
      assert.match(diagram, suite === "sde" ? /Codex Agent/ : /Codex Reader/);
      if (suite === "life")
        assert.match(
          diagram,
          /短信.*日历.*备忘录.*通话[\s\S]*跨来源检索证据[\s\S]*LLM Judge/,
        );
      if (suite === "replay") assert.match(diagram, /核对选项字母/);
      if (suite === "beam")
        assert.match(diagram, /Rubric 1.*Rubric 2.*Rubric 3/);
      assert.equal(await count(chapter + " .btRuns tbody tr"), n);
      assert.equal(new URL(page.url()).hash, "#bt-" + suite);
      assert.doesNotMatch(await txt(chapter), /undefined|NaN/);
      const id = await txt(chapter + " .btId");
      const filename =
        suite === "locomo"
          ? "LoCoMo140"
          : suite === "sde"
            ? "SDE61"
            : "Mini700-v1";
      const ledger = require("node:path").join(
        __dirname,
        "../research/memory/Notes",
        filename + ".csv",
      );
      // A frontend-only checkout has no local experiment ledgers.
      if (fs.existsSync(ledger)) {
        const csv = fs.readFileSync(ledger, "utf8").trim().split(/\r?\n/);
        const fields = csv.shift().split(",");
        const allRows = csv.map((line) =>
          Object.fromEntries(line.split(",").map((x, i) => [fields[i], x])),
        );
        if (suite === "beam") {
          const groups = await page.evaluate(() =>
            Object.keys(CITATIONS.mini700.sample.beam.mini),
          );
          for (const [i, g] of groups.entries()) {
            const expected = ["none", "workspace", "upstream"].map((arm) => {
              const rows = allRows.filter(
                (r) => r.suite === "beam" && r.method === arm && r.group === g,
              );
              assert.equal(rows.length, 14);
              return (
                (rows.reduce((sum, r) => sum + Number(r.score), 0) * 100) /
                rows.length
              ).toFixed(2);
            });
            assert.deepEqual(
              (
                await page
                  .locator(chapter + " .btTypes tbody tr")
                  .nth(i)
                  .locator("td")
                  .allTextContents()
              ).slice(1),
              expected,
            );
          }
        }
        const sample = allRows.filter((r) =>
          suite === "sde"
            ? r.task === id && r.round === "1"
            : r.qid === id && r.suite === suite,
        );
        assert.equal(sample.length, n);
        for (const row of sample) {
          const names = {
            none: suite === "sde" ? "无额外记忆" : "No Memory",
            workspace: "KoKoRo 首包",
            mem0: "Mem0 OSS",
            rawrag: "RAW-RAG",
            upstream: "Hindsight 回放",
            hindsight: "Reflect 回放",
          };
          const cells = await page
            .locator(chapter + " .btRuns tbody tr")
            .filter({ hasText: names[row.method || row.arm] })
            .locator("td")
            .allTextContents();
          assert.equal(Number(cells[2]), Number(row.score ?? row.success));
          assert.equal(
            Number(cells[1].replaceAll(",", "")),
            Number(row.memory),
          );
        }
      } else {
        console.warn("Local ledger comparison skipped for", suite);
      }

      if (suite !== "sde") {
        const total = await page
          .locator(chapter + " .btTypes tbody tr td:first-of-type")
          .evaluateAll((nodes) =>
            nodes.reduce((a, n) => a + Number(n.textContent), 0),
          );
        assert.equal(total, 140);
      }
      if (suite === "beam") assert.equal(await count(".btRubric tbody tr"), 2);
      if (suite === "replay")
        assert.equal(await count(".btOptions tbody tr"), 4);
      await page.setViewportSize({ width: 375, height: 820 });
      assert(
        await page
          .locator(chapter + " .btFlow")
          .evaluateAll((els) =>
            els.every((el) => el.scrollWidth <= el.clientWidth + 1),
          ),
      );
      assert(
        await page.evaluate(
          () => document.documentElement.scrollWidth === innerWidth,
        ),
      );
      await page.setViewportSize(tourSize);
    }
    await page.reload();
    assert.equal(await txt("#bt-sde .btId"), "boltons-tagmerge-amended-001");
    await page.goto(url + "?view=benchmark-guide&suite=life");
    await page.waitForFunction(
      () =>
        Math.abs(
          document.querySelector("#bt-life").getBoundingClientRect().top,
        ) < 20,
    );
    await page.fill("#guideSearch", "Rubric");
    assert.equal(await count("#benchTour [data-suite]:visible"), 1);
    assert.match(await txt("#bt-beam"), /0.75/);
    await page.fill("#guideSearch", "");

    assert.deepEqual(
      await page
        .locator("#guideCards section:first-child h3")
        .allTextContents(),
      [
        "LongMemEval-S n = 48",
        "LoCoMo n = 60",
        "Kinmem n = 74",
        "DSH-Twin n = 37",
      ],
    );
    assert.equal(await count('.guideLinks a[href*="metric="]'), 13);
    await page.click('.guideCard [data-ref="12"]');
    assert.match(await txt("dialog"), /Kinmem/i);
    await page.keyboard.press("Escape");
    await page.fill("#guideSearch", "LongMemEval-V2");
    assert.equal(await count(".guideCard"), 1);
    await openTab("method-guide");
    await page.waitForSelector("[data-note-id]");
    assert.equal(await count(".guideCard"), 46);
    assert.equal(await count('.guideLinks a[href*="method="]'), 41);
    // The atlas belongs to the method guide. Test every archive card and main path.
    assert.equal(await count("#methodAtlas [data-pattern]"), 9);
    for (const key of [
      "pre",
      "ask",
      "stage",
      "event",
      "raw",
      "doc",
      "fact",
      "time",
      "trace",
    ]) {
      await page.click(`#methodAtlas [data-pattern=${key}]`);
      for (const change of ["all", "once"]) {
        await page.click(`#methodAtlas [data-change=${change}]`);
        assert.match(
          await txt(".maDiagram li:last-child"),
          change === "all" ? /热美式/ : /冰美式/,
        );
        assert((await count(".maRelated [data-compare]")) > 0);
      }
    }
    await page.click("[data-control=next]");
    assert.equal(await count(".maDiagram li:first-child.maActive"), 1);
    await page.click("[data-control=play]");
    await page.click("[data-control=play]");
    await page.click(".maTabs [data-view=catalog]");
    assert.equal(await count("#methodAtlas [data-path]"), 61);
    await page.selectOption("[data-filter=scope]", "主榜");
    assert.equal(await count("#methodAtlas [data-path]"), 15);
    await page.fill("#guideSearch", "Hindsight");
    await page.click("[data-side='0-main-upstream']");
    await page.click("[data-side='1-main-hindsight']");
    await page.click(".maSelection [data-view=pair]");
    await page.reload();
    assert.equal(await page.inputValue("[data-slot='0']"), "main-upstream");
    assert.equal(await page.inputValue("[data-slot='1']"), "main-hindsight");
    assert.match(await txt(".maPair article:first-child"), /归档记忆文本/);
    assert.match(await txt(".maPair article:last-child"), /可选 reflect/);
    assert(
      await page.evaluate(() => {
        const slot = () => document.querySelector("[data-slot='0']");
        const keys = [...slot().options].map((o) => o.value);
        if (new Set(keys).size !== 61) return false;
        for (const key of keys) {
          slot().value = key;
          slot().dispatchEvent(new Event("change", { bubbles: true }));
          const first = document.querySelector(".maPair article");
          if (
            slot().value !== key ||
            first.querySelectorAll(".maActors b[data-role] span").length !== 4 ||
            !first.innerText.includes("执行方式") ||
            (key === "main-upstream" && !first.querySelector('[data-role="memory"]').innerText.includes("归档回放")) ||
            (key === "main-mem0" && !first.querySelector('[data-role="agent"]').innerText.includes("Codex")) ||
            (key === "main-kokoro" && !first.innerText.includes("Luna")) ||
            (key === "raw-rerank" && first.querySelector('[data-role="agent"]')) ||
            first.querySelectorAll("li").length < 3 ||
            /undefined|NaN/.test(first.innerText)
          )
            return false;
        }
        return [
          ...document.querySelectorAll(".guideCard [data-diagram]"),
        ].every((b) => {
          b.click();
          return slot().value === b.dataset.diagram;
        });
      }),
    );
    await page.click(".maTabs [data-view=catalog]");
    await page.selectOption("[data-filter=store]", "time");
    assert(await count("[data-path=main-zep]"));
    await page.click("[data-reset]");
    assert.equal(await count("#methodAtlas [data-path]"), 61);
    await page.click(".maTabs [data-view=architecture]");
    assert.equal(await count(".mcGrid article"), 3);
    assert(await page.locator(".mcSketch").evaluateAll(nodes => nodes.length===3 &&
      nodes.every(el=>el.clientWidth>150 && el.clientHeight>60)));
    await page.click('[data-group=local]');
    assert.equal(await count("[data-design=workspace]"),1);
    assert.match(await txt("[data-design=mem0]"), /MiniLM/);
    assert.equal(await count(".guideLinks [data-architecture]"), 46);
    const badDesigns = await page.evaluate(() => {
      const slot = () => document.querySelector('[data-column="0"]');
      const keys = [...slot().options].map(o => o.value);
      if (new Set(keys).size !== 61) return ["missing options"];
      return keys.filter(key => {
        slot().value = key;
        slot().dispatchEvent(new Event("change", {bubbles:true}));
        const card = document.querySelector(".mcGrid article");
        return card.dataset.method !== key || card.querySelectorAll("section").length !== 4 ||
          !card.querySelector(".mcEvidence") || !card.querySelector(".mcReadout") ||
          new Set(Array.from(document.querySelectorAll(".mcGrid article"), c => c.dataset.method)).size !== 3 ||
          /undefined|NaN|\[object Object\]/.test(card.innerText);
      });
    });
    assert.deepEqual(badDesigns, []);
    await page.click('[data-group=live]');
    await page.selectOption('[data-column="2"]', "main-mem0");
    await page.reload();
    assert.equal(await page.inputValue('[data-column="2"]'), "main-mem0");
    await page.click('[data-sequence="pair"]');
    assert.equal(await page.inputValue('[data-slot="0"]'), "main-kokoro");
    assert.equal(await page.inputValue('[data-slot="1"]'), "main-hindsight");
    await page.click('[data-keep-pair]');
    assert.equal(await page.inputValue('[data-column="2"]'), "main-mem0");
    await page.click('[data-group=paper]');
    await page.click('[data-design=memora] [data-compare]');
    await page.click(".maTabs [data-view=build]");
    await page.reload();
    assert.equal(await page.inputValue('[data-slot="0"]'), "main-memora");
    assert.equal(await page.inputValue('[data-slot="1"]'), "main-evermemos");
    assert.match(await txt(".maPair"), /MemScene/);
    await page.click(".maTabs [data-view=pair]");
    assert.equal(await page.inputValue('[data-slot="0"]'), "main-memora");
    assert.match(await txt(".maPair"), /重查或扩展/);
    await page.click(".maTabs [data-view=cases]");
    await page.click(".hxChooser [data-native-case]");
    assert.equal(new URL(page.url()).searchParams.get("case"),"4dfccbf8");
    await page.reload();
    assert.match(await txt(".hxHero"), /Rachel/);
    assert.equal(await count(".caseDiagram .cdBranch > div"),4);
    assert.match(await txt(".caseDiagram"),/BGE/);
    assert.equal(await count(".hx [data-session] option"), 44);
    const stages = ["Retain", "Graph", "Recall", "RRF + BGE", "Reader + Judge"];
    const headings = await page.locator(".hxHead h3").allTextContents();
    assert.equal(headings.length, stages.length);
    for (const [i, stage] of stages.entries()) {
      assert(headings[i].startsWith(stage + " · ") && !/[？?]/.test(headings[i]));
      assert((await txt(`.hxHero [data-jump="${i + 1}"]`)).includes(stage));
    }
    assert.equal(await count("#hx-1 .hxObs"),178);
    assert.equal(await count("#hx-5 pre"),4);
    await page.click(".hx [data-clear]");
    assert.equal(await count(".hx [data-inspect]"), 121);
    await page.fill(".hx [data-find]", "F112");
    assert.equal(await count(".hx [data-inspect]"), 1);
    assert.match(await txt(".hxCard"), /ukulele lessons/);
    await page.click(".hxGraph [data-fact='10']");
    assert.match(await txt(".hxCard"), /data-analysis/);
    await page.click(".hx [data-back]");
    await page.click("#hx-2 summary");
    await page.selectOption("[data-edge]", "s");
    assert.match(await txt("[data-edges]"), /0.760238/);
    for(const [key,n] of Object.entries({semantic:118,bm25:12,temporal:71,graph:84})){
      await page.click(`[data-route="${key}"]`);
      assert.equal(await count(".hxHit"),n);
      assert.equal(await count('.hxHit[data-key="112"]'),Number(key!=="graph"));
    }
    await page.click(".hxExplain summary");
    assert.equal(await count(".hxExplain .hxObs"),84);
    assert.match(await txt(".hxExplain"), /1.78658/);
    for(const [key,n] of Object.entries({cut:105,rrf:121,final:16})){
      await page.selectOption(".hx [data-order]",key);
      assert.equal(await count(".hxRank tbody tr"),n);
    }
    assert.match(await txt(".hxRank tbody tr"), /F112/);
    assert.match(await txt("#hx-5"), /ukulele lessons/);
    await page.setViewportSize({width:390,height:844});
    assert(await page.locator(".hxHero nav").evaluate(nav => nav.scrollHeight <= nav.clientHeight + 1));
    assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
    await page.setViewportSize({width:1280,height:960});
    for(const [qid,c] of Object.entries(await page.evaluate(()=>CITATIONS.readerCases))) {
      await page.click('.maCase [data-question="'+qid+'"]');
      for(const [arm,r] of Object.entries(c.runs)) {
        await page.click('.maCase [data-arm="'+arm+'"]');
        assert.equal(await txt("[data-answer]"),r.answer);
        assert.equal(await count(".caseDiagram"),1);
        assert.equal(await count(".caseRead .hxHead h3"),5);
        assert.match(await txt(".caseDiagram"), /Agent · Codex/);
        assert.match(await txt(".caseDiagram"), /LLM · Judge/);
        assert.equal(await count(".caseDiagram .cd-store"),{none:0,mem0:2}[arm]??1);
        assert.equal(await count(".caseRead [data-mem-fact]"),r.facts?.length??0);
        assert.equal(await count(".caseRead [data-delivery]"),r.hits?.length??0);
        if (r.windows) {
          assert.equal(await count(".caseTable tbody tr"),r.windows.length);
          assert.equal(await count(".caseTable .cdHot"),15);
          assert.equal(await count(".caseDiagram .cd-search"),arm==="rawrag"?2:1);
        }
        assert.equal(new URL(page.url()).searchParams.get("arm"),arm);
        assert.equal(await count('[data-score-value="'+r.score+'"]'),1);
        assert.equal(await count(".mcQuote"),c.source.length+r.evidence.length);
      }
    }
    await page.reload();
    assert.match(await txt("[data-answer]"), /Oliver hid his bone/);
    const prevSize = page.viewportSize();
    await page.setViewportSize({ width: 390, height: 844 });
    for (const tab of ["catalog", "pair", "build", "architecture", "cases", "flow"]) {
      await page.click(`.maTabs [data-view=${tab}]`);
      assert(
        await page.evaluate(
          () => document.documentElement.scrollWidth === innerWidth,
        ),
      );
    }
    await page.setViewportSize(prevSize);
    for (const button of await page.locator("[data-note-id]").all()) {
      const id = await button.getAttribute("data-note-id");
      await button.click();
      const target = page.locator("dialog [download]");
      const md = fs.readFileSync(
        require("node:path").join(__dirname, "methods", id + ".md"),
        "utf8",
      );
      assert.equal(await target.getAttribute("download"), id + ".md");
      assert.equal(
        decodeURIComponent((await target.getAttribute("href")).split(",")[1]),
        md,
      );
      if (id === "imprint") {
        const download = page.waitForEvent("download");
        await target.click();
        const note = await download;
        assert.equal(note.suggestedFilename(), id + ".md");
        assert.equal(fs.readFileSync(await note.path(), "utf8"), md);
      }
      await page.keyboard.press("Escape");
    }
    await page.fill("#guideSearch", "IMPRINT");
    assert.equal(await count(".guideCard"), 1);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await page.goto(url + "?view=method-guide&item=imprint");
    assert.match(await txt("dialog"), /未取得官方实现/);
    await page.keyboard.press("Escape");
    await page.goto(url + "?view=method-guide&item=t-mem");
    assert.equal(await count("dialog .receipt"), 0);
    assert.match(await txt("dialog"), /仅文献/);
    await page.keyboard.press("Escape");
    await openTab("overview");
    await page.waitForSelector(".rankItem");
    assert.equal(await count(".rankItem"), 12);
    assert.equal(await count("#missing button"), 3);
    assert.equal(await count(".radar .series polygon"), 2);
    assert.equal(await count("#sourceCards article"), 2);
    assert.equal(await txt("[data-pick=Workspace] strong"), "43.11");
    assert.equal(await txt("[data-pick=Classic] span"), "7");
    assert.equal(await txt("[data-pick=mem0-local] span"), "8");
    assert.equal(await txt("[data-pick=memos-cos] span"), "8");
    await page.click("#wide");
    assert.equal(await txt("[data-pick=Classic] span"), "2");
    assert.equal(await txt("[data-pick=Workspace] strong"), "56.66");
    await page.click("[data-pick=imprint]");
    assert.equal(await count(".series0 polygon"), 0);
    assert.equal(await count(".series0 circle"), 2);
    await page.selectOption("#leftMethod", "mem0-local");
    assert.equal(
      await txt('[data-axis="kAll"][data-config="mem0-local"]'),
      "0.00",
    );
    await page.selectOption("#rightMethod", "Workspace");
    await page.click('[data-axis="sAll"][data-config="Workspace"]');
    assert.match(await txt("dialog"), /87.27%/);
    await page.keyboard.press("Escape");
    await page.click('[data-axis="any"][data-config="Workspace"]');
    assert.match(await txt("dialog"), /68.93/);
    await page.keyboard.press("Escape");
    await page.click("#core");
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await page.setViewportSize({ width: 1280, height: 960 });
    await page.goto(url + "?view=overview&a=BM25&b=Classic&scope=wide");
    assert.equal(await page.inputValue("#leftMethod"), "BM25");
    assert.equal(await page.inputValue("#rightMethod"), "Classic");
    assert.equal(await txt(".aggregate .series0"), "28.04 ↗");
    const indexFile = page.waitForEvent("download");
    await page.click("#indexCsv");
    const lines = fs
      .readFileSync(await (await indexFile).path(), "utf8")
      .split("\r\n");
    assert.equal(lines.length, 16);
    assert(
      lines.some(
        (row) => row.includes('"imprint"') && row.split(",")[4] === '""',
      ),
    );
    await openTab("codex");
    await page.waitForSelector("#agentTable tbody tr");
    assert.equal(await count("#agentTable tbody tr"), 6);
    assert.equal(await count("#ambTable tbody tr"), 9);
    assert.equal(await txt("tr[data-config-id=native] .accuracy b"), "50.0%");
    assert.equal(
      await txt("tr[data-config-id=workspace] .accuracy b"),
      "35.7%",
    );
    await page.click("tr[data-config-id=native]");
    assert.match(await txt("dialog"), /1.4.1/);
    assert.match(await txt("dialog .receipt code"), /^[0-9a-f]{64}$/);
    await page.keyboard.press("Escape");
    await page.click("[data-panel=replay]");
    assert.equal(await count("#agentTable tbody tr"), 5);
    assert.equal(
      await txt("tr[data-config-id=workspace] .accuracy b"),
      "55.0%",
    );
    assert.equal(
      await txt("tr[data-config-id=upstream4k] .accuracy b"),
      "60.0%",
    );
    assert.equal(await txt("tr[data-config-id=upstream] .accuracy b"), "70.0%");
    await page.click("[data-amb=personamem-hindsight]");
    assert.match(await txt("dialog"), /510 \/ 589/);
    await page.keyboard.press("Escape");
    const report = page.waitForEvent("download");
    await page.click("#agentCsv");
    const content = fs.readFileSync(await (await report).path(), "utf8");
    assert.equal(content.split("\r\n").length, 6);
    assert.match(content, /gpt-6-luna/);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(url + "?view=codex&panel=replay");
    assert.equal(await count("#agentTable tbody tr"), 5);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await page.click("#agentRules");
    assert.match(await txt("dialog"), /四选一|大写字母/);
    await page.keyboard.press("Escape");
    await openTab("matrix");
    await page.waitForSelector("#mxTable tbody tr");
    assert.equal(await count("#mxTable tbody tr"), 6);
    assert.equal(await count("#mxTable td [data-set]:not([data-set=''])"), 30);
    assert.equal(await count("#mxFlow tbody tr"), 5);
    assert.match(await txt("#mxSample"), /68 题/);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await page.setViewportSize({ width: 1280, height: 960 });
    await page.click('[data-mx="workspace"][data-set="replay"]');
    assert.match(await txt("dialog"), /55.00/);
    assert.match(await txt("dialog .receipt code"), /^[0-9a-f]{64}$/);
    await page.keyboard.press("Escape");
    await page.click("#mxTable [data-ref='6']");
    assert.match(await txt("dialog"), /Hindsight/);
    await page.keyboard.press("Escape");
    for (const mode of ["clean", "supplement", "score"]) {
      await page.click("#mxModes [data-mode=" + mode + "]");
      assert.equal(await count("#mxTable .extraBudget .best"), 0);
      assert.equal(await count("#mxTable tbody tr"), 6);
    }
    const matrixReport = page.waitForEvent("download");
    await page.click("#mxCsv");
    const matrixCsv = fs.readFileSync(
      await (await matrixReport).path(),
      "utf8",
    );
    assert.equal(matrixCsv.split("\r\n").length, 7);
    assert.match(matrixCsv, /KoKoRo Workspace/);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(url + "?view=main");
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await openTab("matrix", '#mainPilot a[href="?view=matrix"]');
    assert.equal(await count("#mxTable tbody tr"), 6);
    await openTab("efficiency");
    assert.equal(await count("#effFormal:visible"), 1);
    assert.match(await txt("#effFormal"), /Memory Tokens/);
    assert.match(await txt("#fiveCost"),/98,598,331/);
    assert.match(await txt("#rerankCost tfoot"), /7[.]90.*21[.]86.*9,088.*9,499/s);
    assert.equal(await count("#effFormal #memoryFive tbody tr"),6);
    assert.ok(
      await page.evaluate(
        () =>
          document.querySelector("#effFormal tbody tr:nth-child(2) td")
            .textContent ===
          CITATIONS.mini700.methods.workspace.index.toFixed(2),
      ),
    );
    await page.click("[data-eff=pilot]");
    assert.equal(await count("#effTable tbody tr"), 5);
    assert.equal(await count("#effPilot svg.pilotPlot g[data-pick]"), 10);
    await page.click('[data-time="p95"]');
    await page.locator('#costPlot g[data-pick="dense"]').focus();
    assert.match(await txt("#timeVal"), /14\.09 s/);
    assert.equal(await count("#effPilot [data-pick=dense].chosen"), 3);
    await page.check("#effFull");
    assert.equal(await count("#effTable tbody tr"), 6);
    await page.click("#rates");
    for (const [i, v] of ["2", "1", "3"].entries())
      await page.fill("#rate" + i, v);
    await page.click("#rateForm [type=submit]");
    const expected = ((552966 - 385152) * 2 + 385152 + 4048 * 3) / 1e6 / 66;
    assert.equal(
      await txt("#effTable tr[data-pick=dense] td:last-child"),
      "$" + expected.toPrecision(4),
    );
    assert.match(await txt("#costPlot"), /USD/);
    const effDownload = page.waitForEvent("download");
    await page.click("#rpCSV");
    const effCSV = fs.readFileSync(await (await effDownload).path(), "utf8");
    assert.match(effCSV, /reader_usd_estimate/);
    assert.equal(effCSV.split("\r\n").length, 7);
    await page.click("#rateForm [type=reset]");
    assert.equal(await count("#effTable thead th"), 7);
    await page.click("[data-eff=formal]");
    assert.equal(await count("#effFormal .panel:first-child tbody tr"), 15);
    assert.equal(await count("#effPilot:visible"), 0);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth === innerWidth,
      ),
    );
    await openTab("profile");
    assert.equal(await count("#opsPlot circle"), 8);
    assert.equal(await count(".opsChoices select:first-of-type option"), 40);
    assert.match(await txt("#opsScores"), /79\/84/);
    await page.selectOption(
      ".opsChoices label:first-child select",
      "gemma-4-26b-a4b",
    );
    assert.match(await txt("#opsScores"), /67\/84/);
    await page.click('[data-chart="pilot"]');
    assert.equal(await count("#profilePlot polyline"), 2);
    await page.click("[data-series=bm25]");
    assert.equal(await count("#profilePlot polyline"), 3);
    assert.equal(await count("#profilePlot circle"), 12);
    await page.click("[data-axis=Experience]");
    assert.match(await txt("dialog"), /经验/);
    await page.keyboard.press("Escape");
    await openTab("tasks");
    assert.equal(await count("#sdeLocal tbody tr"), 3);
    assert.equal(await count("#sdeAll tbody tr"), 3);
    assert.equal(await count("#sdeDelta tbody tr"), 3);
    for (const choice of ["rest", "fresh", "family", "all"]) {
      await page.click("[data-sde=" + choice + "]");
      const denom = choice === "rest" ? 147 : choice === "fresh" ? 99 : 183;
      assert.ok(
        await page.evaluate((n) => {
          const d =
            n === 147
              ? CITATIONS.sde61.remaining49
              : n === 99
                ? CITATIONS.sde61.remaining33
                : CITATIONS.sde61;
          return Object.values(d.arms).every(
            (x, i) =>
              document.querySelectorAll("#sdeAll tbody tr")[i].cells[4]
                .innerText ===
              x.good + " / " + n,
          );
        }, denom),
      );
    }
    const codingFile = page.waitForEvent("download");
    await page.click("#rpCSV");
    const codingCsv = fs.readFileSync(await (await codingFile).path(), "utf8");
    assert.equal(codingCsv.split("\r\n").length, 4);
    assert.match(codingCsv, /first_pass/);
    await page.click(".opsTemplate summary");
    await page.click('[data-taskmode="主动工具"]');
    assert.match(await txt("#taskNote"), /自主决定/);
    await openTab("protocol");
    assert.equal(await count(".rpProtocol tbody tr"), 10);
    assert.equal(await count("#costTable tbody tr"), 6);
    assert.match(await txt("#costCards"), /206.45 M/);
    await page.selectOption("#costScale", "80");
    assert.match(await txt("#costCards"), /15.72 M/);
    await page.selectOption("#costScale", "full");
    await page.check("#costNone");
    assert.match(await txt("#costCards"), /251.83 M/);
    await page.selectOption("#costMethods", "2");
    await page.selectOption("#costWorkers", "8");
    await page.selectOption("#costPad", "0.25");
    assert.match(await txt("#costCards"), /11\.89 h/);
    assert.match(await txt("#costCards"), /458\.29 M/);
    await page.click(".protocolDetail summary");
    assert.match(await txt(".protocolDetail"), /BEAM 100K/);
    assert.equal(await count("#alignTable tbody tr"), 6);
    assert.equal(await count("#reader02Table tbody tr"), 6);
    assert.equal(await count("#reader03Table tbody tr"), 4);
    assert.equal(await count("#alignment .alignSteps article"), 3);
    assert.match(await txt("#alignment"), /34\/36/);
    await page.click("#alignment summary");
    assert.match(await txt("#alignment details"), /verify_alignment.py/);
    await openTab("bad-cases");
    assert.equal(await count("#bcPick > [data-bad]"), 11);
    assert.equal(await count("#bcOld [data-bad]"), 5);
    assert.equal(await count("#bcDates tbody tr"), 10);
    assert.equal(await count("#bcAudit[open]"), 0);
    assert.match(await txt("#bcCase"), /Mod Podge/);
    assert.match(await txt("#bcPaths"), /114 \/ 132/);
    assert.match(await txt("#bcProbe"), /14 \/ 16/);
    await page.selectOption("#bcGroup","multi-session");
    assert.match(await txt("#bcPaths"), /10 \/ 33/);
    await page.click('[data-focus="aae3761f"]');
    assert.match(await txt("#bcCase"), /田纳西州/);
    const sourceDownload=page.waitForEvent("download");
    await page.click("#bcSourceCSV");
    const sources=fs.readFileSync(await (await sourceDownload).path(),"utf8");
    assert.equal(sources.split("\r\n").length, 133);
    await page.click("#bcAudit > summary");
    assert.match(await txt("#bcSensitivity"), /93[.]33.*71/s);
    await page.click("#bcOld > summary");
    await page.click('[data-bad="15_temporal_reasoning_0"]');
    assert.match(await txt(".bcRun"), /1 day passed[.].*0 \/ 1/s);
    await page.click('[data-run="1"]');
    assert.match(await txt(".bcRun"), /1 day[.].*0[.]5 \/ 1/s);
    await page.selectOption("#bcSuite", "long");
    assert.equal(await count("#bcTotals tbody tr"), 6);
    assert.match(await txt("#bcTotals"), /single-session-assistant/);
    const badDownload = page.waitForEvent("download");
    await page.click("#bcCSV");
    const auditCSV = fs.readFileSync(await (await badDownload).path(), "utf8");
    assert.equal(auditCSV.split("\r\n").length, 701);
    await page.goto(url + "?view=bad-cases&case=8aef76bc&arm=mem0");
    assert.match(await txt("#bcCase"), /193 条/);
    assert.match(await txt(".bcRun"), /Mem0 OSS/);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await openTab("discussion");
    assert.equal(await txt("#discussionTabs [aria-current]"), await txt("#discussionTabs a:last-child"));
    // The three public summaries are independent of the private discussion.
    const summaries = [
      [3, 5, "a37f36dc6df2cfc3008b83a83f672974adbdebc81be20645a643a93df520fc83"],
      [2, 6, "39ed69aa991d16f66a1caf13f1c7be4177938ea73c613c1f19814594ba50488b"],
      [1, 7, "6d497917941b9b98b1ddd2c4a87f0e27e047cc1dc95fa85022e3a5f3fa7d3aec"],
    ];
    for (const [n, headings, digest] of summaries) {
      await page.click('#discussionTabs [href$="=ver' + n + '"]');
      await page.waitForURL(new RegExp("view=discussion&version=ver" + n + "$"));
      assert.match(await txt("#discussionByline"), /公开研究摘要/);
      assert.equal(await count("#discussionBody h2"), headings);
      assert.equal(await count("#discussionBody table"), 1);
      assert.equal(await count("#discussionBody pre"), 1);
      assert.equal(await count("#discussionNote:visible"), Number(n === 1));
      const download = page.waitForEvent("download");
      await page.click("#discussionDownload");
      const bytes = fs.readFileSync(await (await download).path());
      assert.equal(require("node:crypto").createHash("sha256").update(bytes).digest("hex"), digest);
    }
    assert.equal(await txt("#discussionTabs [aria-current]"), "ver1_系统目标与创新方向");
    assert.equal(await count('#discussionBody math[display="block"]'), 1);
    for (const width of [390, 1280]) {
      await page.setViewportSize({width, height:844});
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert(await page.locator("#discussionBody pre").first().evaluate(el => getComputedStyle(el).whiteSpace === "pre"));
    }
    await page.locator("#discussion details").evaluate(el => el.open = true);
    await page.click('#discussionOutline a[href="#section-3"]');
    assert(await page.locator("#section-3").evaluate(el => {
      const top = el.getBoundingClientRect().top;
      return top >= -2 && (top < 60 || (top < innerHeight &&
        scrollY + innerHeight >= document.documentElement.scrollHeight - 3));
    }));
    assert.deepEqual(issues, []);
    console.log("Passed");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
