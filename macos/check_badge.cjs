const vm = require("node:vm"),
  fs = require("node:fs"),
  assert = require("node:assert/strict");
const src = fs.readFileSync(require("node:path").join(__dirname, "DockBadge.js"), "utf8");
const origin = "http://127.0.0.1:41414",
  project = "/mock";
const storage = {};
for (const [k, v] of Object.entries({
  getItem: (key) => storage[key] ?? null,
  setItem: (key, v) => (storage[key] = String(v)),
  removeItem: (k) => delete storage[k],
}))
  Object.defineProperty(storage, k, { value: v });
const log = [];
const c = {
  __PROJECT__: project,
  __ORIGIN__: origin,
  location: { origin },
  localStorage: storage,
  data: { cwd: project },
  selected: "a",
  inCLI: true,
  cli: {
    ready: true,
    agent: { sid: "a" },
    term: { buffer: { active: { baseY: 9, viewportY: 9 } } },
  },
  inbox: { scope: "test", items: [{ sid: "a", seq: 120 }] },
  document: {
    hidden: false,
    hasFocus: () => true,
    querySelector: () => null,
    getElementById: () => ({ hidden: true }),
  },
  renderInbox: () => {},
  webkit: { messageHandlers: { desktop: { postMessage: (m) => log.push(m.value) } } },
};
c.window = c.top = c;
vm.runInNewContext(src, c);
async function test(active, n) {
  await c.desktopDockTick(active);
  assert.equal(log.at(-1), String(n));
}
(async () => {
  await test(true, 0);
  c.inbox.items.unshift({ sid: "a", seq: 121 });
  await test(false, 1);
  c.cli.ready = false;
  await test(true, 1);
  c.cli.ready = true;
  c.cli.term.buffer.active.viewportY = 2;
  await test(true, 1);
  c.cli.term.buffer.active.viewportY = 9;
  await test(true, 0);
  c.inbox.items.unshift({ sid: "b", seq: 122 });
  await test(true, 1);
  c.document.hidden = true;
  c.api = async () => {
    throw Error("offline");
  };
  await test(false, 1);
  c.api = async () => ({ cwd: "/wrong", replies: { scope: "test", items: [] } });
  await test(false, 1);
  // A slow background read must neither overlap nor replace a newer foreground view.
  let finish;
  let requests = 0;
  c.api = () => {
    requests++;
    return new Promise((resolve) => {
      finish = resolve;
    });
  };
  const poll = c.desktopDockTick(false);
  await test(false, 1);
  assert.equal(requests, 1);
  c.document.hidden = false;
  c.inbox.items.unshift({ sid: "b", seq: 123 });
  await test(true, 2);
  finish({ cwd: project, replies: { scope: "test", items: [] } });
  await poll;
  assert.equal(log.at(-1), "2");
  storage.setItem("kokoro:replies:test", 123);
  await test(true, 0);
  for (let seq = 124; seq < 190; seq++) {
    c.inbox.items.unshift({ sid: "a", seq });
    c.inbox.items.length = Math.min(50, c.inbox.items.length);
    await test(true, 0);
  }
  assert.equal(Object.keys(storage).filter((k) => k.includes(":a:")).length, 50);
  console.log(
    "PASS terminal focus, not ready, scrollback, other agent, disconnect, project, delayed poll, read all, bounded marks",
  );
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
