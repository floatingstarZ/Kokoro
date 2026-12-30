"""Isolated loopback tests. No device, saved credentials, real passwords, or existing Space."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from http.server import HTTPServer
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

from kokoro.web.phone_admin import start_admin


class FakeManager:
    def __init__(self):
        self.state = dict(name="测试手机", status="unpaired", last_seen=None, write=False, username=None, can_login=True)
        self.actions = []
        self.reads = 0
        self.error = None

    def create_account(self):
        self.actions.append("account")
        self.state["username"] = "demo" + str(len(self.actions))
        return {"username": self.state["username"], "password": "test-password-" + str(len(self.actions))}

    def snapshot(self):
        self.reads += 1
        return self.state.copy()

    def action(self, name):
        self.actions.append(name)
        if self.error:
            raise self.error
        if name in ("write", "readonly"):
            self.state["write"] = name == "write"
        elif name in ("pause", "resume", "revoke"):
            self.state["status"] = {"pause": "paused", "resume": "active", "revoke": "revoked"}[name]
        else:
            raise AssertionError("unexpected command")


class PhoneAdmin(unittest.TestCase):
    def setUp(self):
        self.console = self.enterContext(redirect_stdout(io.StringIO()))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))
        self.manager = FakeManager()
        self.server, self.key = self.start()
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.origin = "http://" + self.host
        self.auth = [("Host", self.host), ("Origin", self.origin), ("X-Phone-Admin", self.key)]

    def start(self):
        server = start_admin(self.manager)
        self.addCleanup(self.stop, server)
        self.assertIsInstance(server, HTTPServer)
        self.assertEqual(server.socket.getsockname(), ("127.0.0.1", server.server_port))
        self.assertTrue(server.thread.daemon and server.thread.is_alive())
        pattern = rf"[^\n]*http://127\.0\.0\.1:{server.server_port}/#key=([a-zA-Z0-9_-]{{43}})\n"
        match = re.fullmatch(pattern, self.console.getvalue())
        self.assertTrue(bool(match), "expected one fragment-only management link")
        self.console.seek(0)
        self.console.truncate()
        return server, match[1]

    def stop(self, server):
        server.shutdown()
        server.server_close()
        server.thread.join(1)
        self.assertFalse(server.thread.is_alive())
        self.assertEqual(server.fileno(), -1)
        self.assertFalse(bool(self.console.getvalue() or self.errors.getvalue()), "unexpected server output")

    def request(self, method, path, headers=None, body=None):
        if headers is None:
            headers = self.auth[:1] if method == "GET" else self.auth
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in headers:
                conn.putheader(name, value)
            conn.endheaders(body)
            response = conn.getresponse()
            data = response.read()
        finally:
            conn.close()
        self.assertFalse(self.key.encode() in data or self.key in str(response.headers))
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        self.assertEqual(response.getheader("X-Frame-Options"), "DENY")
        self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.getheader("Cross-Origin-Opener-Policy"), "same-origin")
        self.assertEqual(response.getheader("Cross-Origin-Resource-Policy"), "same-origin")
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        self.assertIsNone(response.getheader("Set-Cookie"))
        policy = response.getheader("Content-Security-Policy")
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertIn("default-src 'none'", policy)
        if path != "/api/account" or response.status != 200:
            self.assertFalse(b"data:image/png;base64," in data)
        return response.status, data, policy

    def call(self, name="snapshot", expected=200):
        status, data, _ = self.request("POST", "/api/" + name)
        self.assertEqual(status, expected)
        result = json.loads(data)
        if name != "account" or status != 200:
            self.assertFalse("password" in result)
        if name != "qr" or status != 200:
            self.assertNotIn("qr_rows", result)
        return result

    def untouched(self):
        self.assertEqual(self.manager.reads, 0)
        self.assertEqual(self.manager.actions, [])

    def test_public_shell_is_inert_and_nonce_protected(self):
        status, page, policy = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertFalse(self.manager.state["name"].encode() in page)
        self.assertNotIn("unsafe-inline", policy)
        nonce = re.search(r"script-src 'nonce-([\w-]+)'", policy)[1]
        self.assertEqual(page.count(f'nonce="{nonce}"'.encode()), 2)
        self.assertIn("connect-src 'self'", policy)
        self.assertNotIn("img-src data:", policy)
        self.assertNotEqual(policy, self.request("GET", "/")[2])
        self.untouched()

    def test_only_exact_host_and_local_navigation(self):
        for host in ("localhost:" + str(self.server.server_port), "127.0.0.1", self.host + ".example",
                     "127.0.0.1:1", "[::1]"):
            for method in ("GET", "POST"):
                headers = [("Host", host)] + self.auth[1:]
                self.assertEqual(self.request(method, "/", headers)[0], 403)
        for headers in ([], self.auth[1:], self.auth + self.auth[:1],
                        self.auth + [("Origin", self.origin)], self.auth + [("Sec-Fetch-Site", "cross-site")],
                        self.auth + [("Referer", "https://elsewhere.invalid/")]):
            self.assertEqual(self.request("GET", "/", headers)[0], 403)
        self.assertEqual(self.request("GET", "/", [self.auth[0], ("Sec-Fetch-Site", "none")])[0], 200)
        self.untouched()

    def test_no_management_by_get_or_other_verbs(self):
        for path in ("/api/snapshot", "/api/account", "/api/qr", "/api/qr-cancel", "/api/write", "/api/revoke",
                     "/?key=invalid", "/admin.html", "/mobile/admin.html", "/../phone_admin.py"):
            self.assertEqual(self.request("GET", path, self.auth)[0], 404)
        for method in ("HEAD", "PUT", "DELETE", "OPTIONS", "PATCH", "TRACE"):
            self.assertGreaterEqual(self.request(method, "/api/account")[0], 400)
        self.untouched()

    def test_all_routes_require_a_single_key_and_explicit_same_origin(self):
        host, origin, key = self.auth
        invalid = [
            [], [origin, key], [host, key], [host, origin], [host, host, origin, key],
            [host, origin, origin, key], [host, origin, key, key],
            [host, origin, ("X-Phone-Admin", "wrong")], [host, origin, ("X-Phone-Admin", b"\xfe")],
            [host, origin, ("Cookie", "key=invalid")], [host, origin, ("Authorization", "Bearer invalid")],
            self.auth + [("Sec-Fetch-Site", "same-site")], self.auth + [("Sec-Fetch-Site", "cross-site")],
            self.auth + [("Referer", self.origin + ".invalid/")],
        ]
        for value in ("null", self.origin + "/", self.origin + ".invalid", "https://" + self.host,
                      "http://localhost:" + str(self.server.server_port), "http://127.0.0.1:1"):
            invalid.append([host, ("Origin", value), key])
        for name in ("snapshot", "account", "qr", "qr-cancel", "write", "readonly", "pause", "resume", "revoke"):
            for index, headers in enumerate(invalid):
                with self.subTest(name=name, case=index):
                    self.assertEqual(self.request("POST", "/api/" + name, headers)[0], 403)
        self.untouched()

    def test_random_keys_not_reusable_between_servers(self):
        other, other_key = self.start()
        self.assertNotEqual(other.server_port, self.server.server_port)
        self.assertFalse(self.key == other_key)
        wrong = self.auth[:2] + [("X-Phone-Admin", other_key)]
        self.assertEqual(self.request("POST", "/api/snapshot", wrong)[0], 403)
        self.untouched()

    def test_bodyless_exact_routes_only(self):
        for path in ("/", "/api/", "/api/send", "/api/account/", "/api/account?x=1", "/api/%61ccount",
                     "/api/ACCOUNT", "//api/account", self.origin + "/api/account"):
            self.assertGreaterEqual(self.request("POST", path)[0], 400)
        for extra in ([("Content-Length", "1")], [("Content-Length", "-1")], [("Content-Length", "00")],
                      [("Content-Length", "0")] * 2, [("Content-Length", "99999999999")],
                      [("Transfer-Encoding", "chunked")], [("Expect", "100-continue")]):
            self.assertEqual(self.request("POST", "/api/account", self.auth + extra)[0], 403)
        headers = self.auth + [("Content-Length", "2"), ("Content-Type", "application/json")]
        self.assertEqual(self.request("POST", "/api/account", headers, b"{}")[0], 403)
        self.untouched()

    def test_idle_browser_preconnection_does_not_block_requests(self):
        with socket.create_connection(self.server.server_address, timeout=2):
            headers = self.auth + [("Content-Length", "0"), ("Sec-Fetch-Site", "same-origin")]
            self.assertEqual(self.request("POST", "/api/snapshot", headers)[0], 200)
        self.assertEqual(self.manager.reads, 1)

    def test_shutdown_drains_in_flight_action_and_stops_thread(self):
        entered, release = threading.Event(), threading.Event()
        original = self.manager.action

        def blocked(name):
            entered.set()
            if not release.wait(3):
                raise RuntimeError("test timed out")
            original(name)

        self.manager.action = blocked
        with ThreadPoolExecutor(max_workers=2) as pool:
            request = pool.submit(self.call, "write")
            try:
                self.assertTrue(entered.wait(2))
                self.server.shutdown()
                self.server.thread.join(1)
                self.assertFalse(self.server.thread.is_alive())
                closing = pool.submit(self.server.server_close)
                with self.assertRaises(TimeoutError):
                    closing.result(timeout=0.1)
            finally:
                release.set()
            self.assertTrue(request.result(timeout=2)["write"])
            closing.result(timeout=2)
            self.assertEqual(self.server.fileno(), -1)

    def test_snapshot_only_exposes_display_fields(self):
        self.manager.state.update(name="<img onerror=fail()>", internal="private")
        for status, seen in (("unpaired", None), ("active", 0), ("paused", 42.5), ("revoked", None)):
            self.manager.state.update(status=status, last_seen=seen)
            result = self.call()
            self.assertEqual(set(result), {"name", "status", "write", "last_seen", "username", "can_login"})
            self.assertEqual(result["status"], status)
            self.assertEqual(result["last_seen"], seen)
            self.assertEqual(result["name"], self.manager.state["name"])
            self.assertIsNone(result["username"])
        self.assertEqual(self.manager.actions, [])

    def test_password_only_returned_on_explicit_creation(self):
        account = self.call("account")
        self.assertEqual(account["password"], "test-password-1")
        for _ in range(3):
            self.assertEqual(self.call()["username"], account["username"])
        self.assertEqual(self.manager.actions, ["account"])
        replacement = self.call("account")
        self.assertNotEqual(replacement["username"], account["username"])
        self.assertNotEqual(replacement["password"], account["password"])

    def test_old_pair_endpoint_removed(self):
        self.assertEqual(self.request("POST", "/api/pair")[0], 404)
        self.untouched()

    def test_access_controls(self):
        self.manager.state.update(status="active", last_seen=123)
        self.assertTrue(self.call("write")["write"])
        self.assertFalse(self.call("readonly")["write"])
        self.assertEqual(self.call("pause")["status"], "paused")
        self.assertEqual(self.call("resume")["status"], "active")
        self.assertEqual(self.call("revoke")["status"], "revoked")
        self.assertEqual(self.manager.actions, ["write", "readonly", "pause", "resume", "revoke"])

    def test_secret_not_shown_when_paused(self):
        self.manager.state.update(status="paused")
        self.assertNotIn("password", self.call("account"))

    def test_manager_error_visible_unexpected_error_private_and_recovery(self):
        self.manager.error = ValueError("设备忙 <b>稍后重试</b>")
        self.assertEqual(self.call("resume", 400)["error"], str(self.manager.error))
        self.manager.error = RuntimeError("private details")
        self.assertNotIn("private", self.call("write", 500)["error"])
        self.manager.error = None
        self.assertTrue(self.call("write")["write"])
        self.assertEqual(self.manager.reads, 1)

    def test_failed_snapshot_does_not_replay_action(self):
        original = self.manager.snapshot
        self.manager.snapshot = lambda: {}  # malformed response after a successful action
        self.assertTrue(bool(self.call("pause", 500).get("error")))
        self.manager.snapshot = original
        self.assertEqual(self.call()["status"], "paused")
        self.assertEqual(self.manager.actions, ["pause"])

    def test_browser(self):
        manager = self.manager
        original_snapshot, original_action = manager.snapshot, manager.action

        def snapshot():
            state = original_snapshot()
            if manager.reads == 1:
                raise RuntimeError("private failure")
            if manager.actions == ["account", "account"]:
                # Simulate a login between the second account response and the next poll.
                manager.state.update(status="active", last_seen=0, name="<b>测试手机</b>" * 8)
            return state

        def action(name):
            fail = name == "write" and name not in manager.actions
            manager.error = ValueError("请重试 <i>未更改</i>") if fail else None
            original_action(name)

        manager.snapshot, manager.action = snapshot, action
        self.run_browser()
        self.assertEqual(manager.actions, ["account", "account", "write", "write", "pause", "resume", "readonly", "revoke"])

    def check_browser_rotation(self, status):
        self.manager.state["status"] = status
        original = self.manager.snapshot

        def rotate_after_issue():
            state = original()
            if self.manager.actions == ["account"]:
                self.manager.state["username"] = "replacement"
            return state

        self.manager.snapshot = rotate_after_issue
        self.run_browser(status)
        self.assertEqual(self.manager.actions, ["account", "account"])

    def test_browser_unpaired_rotation_on_refresh(self):
        self.check_browser_rotation("unpaired")

    def test_browser_revoked_rotation_on_poll(self):
        self.check_browser_rotation("revoked")

    def test_browser_qr(self):
        # Exercise the UI without the optional Android dependencies. The real
        # code, credential lifecycle and QUIC exchange are in tests/iroh_link.py.
        class PairingManager(FakeManager):
            def __init__(self):
                super().__init__()
                self.state.update(can_qr=True, qr_id=None, qr_seconds=0)

            def create_qr(self):
                self.actions.append("qr")
                self.state.update(qr_id=str(len(self.actions)), qr_seconds=120)
                rows = ["10" * 30 + "1" if i % 2 else "01" * 30 + "0" for i in range(61)]
                return dict(qr_id=self.state["qr_id"], qr_rows=rows)

            def action(self, name):
                if name == "qr-cancel":
                    self.state.update(qr_id=None, qr_seconds=0)
                else:
                    super().action(name)

            def create_account(self):
                self.action("qr-cancel")
                return super().create_account()

            def snapshot(self):
                state = super().snapshot()
                if state["username"] and state["qr_id"]:
                    self.state.update(status="active", write=True, can_qr=False, qr_id=None, qr_seconds=0)
                return state

        self.server.manager = PairingManager()
        self.run_browser("qr")
        self.assertEqual([a for a in self.server.manager.actions if a in ("write", "readonly")], ["readonly"])
        self.assertEqual(self.call()["status"], "active")
        self.assertFalse(self.call()["write"])

    def run_browser(self, rotation=None):
        env = {key: os.environ[key] for key in ("PATH", "NODE_PATH", "PLAYWRIGHT_BROWSERS_PATH")
               if key in os.environ}
        cache = "Library/Caches" if sys.platform == "darwin" else ".cache"
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / cache / "ms-playwright"))
        with tempfile.TemporaryDirectory() as tmp:
            env.update(HOME=tmp, TMPDIR=tmp)
            result = subprocess.run(["node", "-e", BROWSER], env=env, capture_output=True, timeout=45,
                                    input=json.dumps([self.origin, self.key, rotation]).encode())
        self.assertEqual(result.returncode, 0, "browser check failed at the numbered stage")


# A disposable marker exercises the fragment flow. Only the in-memory test
# transport knows the server key. No real key in browser history, argv or logs.
BROWSER = r"""
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const [origin, key, rotation] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const marker = require("node:crypto").randomBytes(32).toString("base64url");
const invalid = require("node:crypto").randomBytes(32).toString("base64url");
let stage = 10, browser, unexpected = 0, reads = 0, beforeQR;
(async () => {
  browser = await chromium.launch();
  const context = await browser.newContext({serviceWorkers:"block", locale:"zh-CN"});
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  page.on("pageerror", () => unexpected++);
  await context.route("**/*", async route => {
    const req = route.request(), headers = req.headers();
    if (req.url() === origin + "/" && req.method() === "GET") return route.continue();
    if (req.url() === origin + "/api/snapshot" && headers["x-phone-admin"] === invalid)
      return route.continue();
    if (req.url().startsWith(origin + "/api/") && req.method() === "POST" &&
        headers.origin === origin && !req.postData() && headers["x-phone-admin"] === marker) {
      if (req.url().endsWith("/snapshot")) reads++;
      if (req.url().endsWith("/qr") && beforeQR) await beforeQR();
      const response = await route.fetch({headers:{...headers, "x-phone-admin":key}, maxRedirects:0});
      return route.fulfill({response});
    }
    unexpected++;
    return route.abort();
  });
  const enter = async () => {
    await page.goto(origin + "/#key=" + marker);
    await page.waitForSelector("#details");
    assert(await page.evaluate(() => !location.hash && !sessionStorage.length && !localStorage.length));
  };
  const noCode = async () => assert(await page.evaluate(() =>
    document.querySelector("#code").hidden && !document.querySelector("#password").textContent));
  const issue = async () => {
    page.once("dialog", d => d.accept());
    await page.click("#account");
    page.removeAllListeners("dialog");
    await page.waitForFunction(() => document.querySelector("#password").textContent.startsWith("test-password"));
    assert(await page.isVisible("#code"));
  };
  if (rotation === "qr") {
    stage = 30;
    await page.clock.install();
    await enter();
    assert(await page.isHidden("#cancel"));
    assert.equal(await page.textContent("#generate"), "生成配对码");
    assert((await page.textContent("#qr")).includes("扫码连接电脑"));
    const cleared = async () => assert(await page.locator("#matrix").evaluate(c => c.hidden && !c.width && !c.height));
    await cleared();
    const generate = async tab => {
      const result = tab.waitForResponse(origin + "/api/qr");
      await tab.click("#generate");
      const data = await (await result).json();
      assert(data.qr_id && data.qr_seconds > 0 && data.qr_seconds <= 120 && !data.password);
      await tab.waitForSelector("#matrix");
      return data;
    };
    stage = 31;
    await page.setViewportSize({width:320, height:640});
    await page.emulateMedia({colorScheme:"dark"});
    const first = await generate(page);
    assert(await page.locator("#matrix").evaluate((canvas, rows) => {
      const side = canvas.width, scale = side / (rows.length + 8);
      if (document.documentElement.scrollWidth > innerWidth || side !== canvas.height ||
          !Number.isInteger(scale) || scale < 1) return false;
      const pixels = canvas.getContext("2d").getImageData(0, 0, side, side).data;
      for (let y = 0; y < side; y++) for (let x = 0; x < side; x++) {
        const value = rows[Math.floor(y / scale) - 4]?.[Math.floor(x / scale) - 4] === "1" ? 0 : 255;
        const p = (y * side + x) * 4;
        if (pixels[p] !== value || pixels[p+1] !== value || pixels[p+2] !== value || pixels[p+3] !== 255) return false;
      }
      return true;
    }, first.qr_rows));
    const refresh = async () => {
      const result = page.waitForResponse(origin + "/api/snapshot");
      await page.click("#refresh");
      const data = await (await result).json();
      assert(!("qr_rows" in data));
      await page.waitForSelector("#refresh:enabled");
      return data;
    };
    assert.equal((await refresh()).qr_id, first.qr_id);
    assert(await page.isVisible("#matrix"));
    stage = 32;
    const other = await context.newPage();
    await other.goto(origin + "/#key=" + marker);
    await other.waitForSelector("#cancel");
    assert(await other.isHidden("#matrix"));
    const second = await generate(other);
    assert.notEqual(first.qr_id, second.qr_id);
    await other.close();
    assert.equal((await refresh()).qr_id, second.qr_id);
    await cleared();
    await page.click("#cancel");
    await page.waitForSelector("#cancel", {state:"hidden"});
    assert.equal((await refresh()).qr_id, null);
    stage = 33;
    const switchTabs = () => page.evaluate(() => {
      Object.defineProperty(document, "hidden", {value:true, configurable:true});
      document.dispatchEvent(new Event("visibilitychange"));
      delete document.hidden;
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await generate(page);
    await switchTabs();
    await page.waitForSelector("#countdown:text('已隐藏')");
    await cleared();
    await page.route("**/api/qr-cancel", route => route.abort(), {times:1});
    await page.click("#cancel");
    await page.waitForSelector("#error");
    assert((await refresh()).qr_id);
    await page.click("#cancel");
    await page.waitForSelector("#cancel", {state:"hidden"});
    // A response arriving after a tab switch must not reveal the matrix either.
    beforeQR = switchTabs;
    await page.click("#generate");
    await page.waitForSelector("#countdown:text('已隐藏')");
    beforeQR = null;
    await cleared();
    stage = 34;
    await generate(page);
    const before = await page.textContent("#countdown");
    await page.clock.fastForward(1100);
    assert.notEqual(await page.textContent("#countdown"), before);
    await page.clock.fastForward(121000);
    await cleared();
    assert(await page.isHidden("#cancel"));
    assert.equal(await page.textContent("#generate"), "重新生成配对码");
    stage = 35;
    await generate(page);
    page.once("dialog", dialog => dialog.accept());
    await page.click("#account");
    await page.waitForSelector("#code");
    await cleared();
    await page.click("#hide");
    assert.equal((await refresh()).qr_id, null);
    stage = 36;
    await generate(page);
    await page.waitForSelector('#status[data-state="active"]');
    await cleared();
    assert(await page.isHidden("#qr"));
    assert(await page.isEnabled("#write"));
    assert.equal(await page.getAttribute("#write", "aria-checked"), "true");
    stage = 37;
    await page.click("#write");
    await page.waitForSelector('#write[aria-checked="false"]');
    assert.equal((await refresh()).write, false);
    assert.equal(await page.getAttribute("#write", "aria-checked"), "false");
    assert.equal(unexpected, 0);
    return;
  }
  if (rotation) {
    stage = 20;
    await enter();
    await noCode();
    await issue();
    const first = await page.textContent("#password");
    stage = 21;
    const updated = page.waitForResponse(origin + "/api/snapshot");
    if (rotation === "unpaired") await page.click("#refresh");
    const response = await updated;
    assert(response.ok());
    const state = await response.json();
    assert(state.status === rotation && !("password" in state) && state.username === "replacement");
    await page.waitForSelector("#account:visible", {timeout:1500});
    await noCode();
    assert.equal(await page.getAttribute("#status", "data-state"), rotation);
    stage = 22;
    await issue();
    assert((await page.textContent("#password")) !== first);
    await page.click("#refresh");
    await page.waitForSelector("#refresh:enabled");
    assert(await page.isVisible("#code"));
    assert.equal(unexpected, 0);
    assert.equal(reads, 3);
    return;
  }
  stage = 11;
  await page.goto(origin + "/");
  await page.waitForSelector("#hint");
  assert.equal(reads, 0);
  stage = 12;
  await page.goto("about:blank");
  await page.goto(origin + "/#key=" + marker);
  await page.waitForSelector("#error");
  assert(!(await page.textContent("#error")).includes("private"));
  assert(await page.isHidden("#details"));
  await page.click("#refresh");
  await page.waitForSelector("#details");
  await noCode();
  assert(await page.isHidden("#qr"));
  assert(await page.isDisabled("#write"));
  assert.equal(await page.textContent("#seen"), "暂无记录");
  stage = 13;
  await issue();
  await page.click("#hide");
  await noCode();
  await page.click("#refresh");
  await page.waitForSelector("#refresh:enabled");
  await noCode();
  stage = 14;
  await page.reload();
  await page.waitForSelector("#hint");
  await noCode();
  await enter();
  await noCode();
  stage = 15;
  await issue();
  await page.waitForSelector('#status[data-state="active"]');
  await noCode();
  assert((await page.textContent("#name")).startsWith("<b>测试手机</b>"));
  assert.equal(await page.locator("#name *").count(), 0);
  assert.notEqual(await page.textContent("#seen"), "暂无记录");
  stage = 16;
  await page.setViewportSize({width:320, height:640});
  await page.emulateMedia({colorScheme:"dark"});
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.click("#write");
  await page.waitForSelector("#error");
  assert((await page.textContent("#error")).includes("<i>未更改</i>"));
  assert.equal(await page.locator("#error *").count(), 0);
  assert.equal(await page.getAttribute("#write", "aria-checked"), "false");
  stage = 17;
  await page.click("#write");
  await page.waitForSelector('#write[aria-checked="true"]');
  assert(await page.isHidden("#error"));
  await page.click("#toggle");
  await page.waitForSelector('#status[data-state="paused"]');
  await page.click("#toggle");
  await page.waitForSelector('#status[data-state="active"]');
  await page.click("#write");
  await page.waitForSelector('#write[aria-checked="false"]');
  stage = 18;
  page.once("dialog", d => d.dismiss());
  await page.click("#revoke");
  assert.equal(await page.getAttribute("#status", "data-state"), "active");
  page.once("dialog", d => d.accept());
  await page.click("#revoke");
  await page.waitForSelector('#status[data-state="revoked"]');
  await noCode();
  assert(await page.isVisible("#account"));
  stage = 19;
  await page.goto(origin + "/#key=" + invalid);
  await page.waitForSelector("#error");
  assert(await page.isVisible("#hint"));
  assert(await page.isHidden("#details"));
  assert.equal(await page.textContent("#name"), "");
  assert.equal(page.url(), origin + "/");
  await noCode();
  assert.equal(unexpected, 0);
  assert(reads >= 4);
})().catch(() => { process.exitCode = stage; }).finally(async () => { if (browser) await browser.close(); });
"""


if __name__ == "__main__":
    unittest.main()
