"""Isolated loopback tests. No device, saved credentials, real QR, or existing Space."""

import base64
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
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zlib

from kokoro.web.phone_admin import start_admin


def pixel(value=255):
    """Make a one-pixel PNG entirely in memory."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes([0, value]))) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


class FakeManager:
    def __init__(self):
        self.state = dict(name="测试手机", status="unpaired", last_seen=None, write=False, qr=pixel())
        self.actions = []
        self.reads = 0
        self.error = None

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
        elif name != "pair":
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
        if path != "/api/pair" or response.status != 200:
            self.assertFalse(b"data:image/png;base64," in data)
        return response.status, data, policy

    def call(self, name="snapshot", expected=200):
        status, data, _ = self.request("POST", "/api/" + name)
        self.assertEqual(status, expected)
        result = json.loads(data)
        if name != "pair" or status != 200:
            self.assertFalse("qr" in result)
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
        self.assertIn("img-src data:", policy)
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
        for path in ("/api/snapshot", "/api/pair", "/api/write", "/api/revoke", "/?key=invalid",
                     "/admin.html", "/mobile/admin.html", "/../phone_admin.py"):
            self.assertEqual(self.request("GET", path, self.auth)[0], 404)
        for method in ("HEAD", "PUT", "DELETE", "OPTIONS", "PATCH", "TRACE"):
            self.assertGreaterEqual(self.request(method, "/api/pair")[0], 400)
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
        for name in ("snapshot", "pair", "write", "readonly", "pause", "resume", "revoke"):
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
        for path in ("/", "/api/", "/api/send", "/api/pair/", "/api/pair?x=1", "/api/%70air",
                     "/api/PAIR", "//api/pair", self.origin + "/api/pair"):
            self.assertGreaterEqual(self.request("POST", path)[0], 400)
        for extra in ([("Content-Length", "1")], [("Content-Length", "-1")], [("Content-Length", "00")],
                      [("Content-Length", "0")] * 2, [("Content-Length", "99999999999")],
                      [("Transfer-Encoding", "chunked")], [("Expect", "100-continue")]):
            self.assertEqual(self.request("POST", "/api/pair", self.auth + extra)[0], 403)
        headers = self.auth + [("Content-Length", "2"), ("Content-Type", "application/json")]
        self.assertEqual(self.request("POST", "/api/pair", headers, b"{}")[0], 403)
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
            self.assertEqual(set(result), {"name", "status", "write", "last_seen", "pairing"})
            self.assertEqual(result["status"], status)
            self.assertEqual(result["last_seen"], seen)
            self.assertEqual(result["name"], self.manager.state["name"])
            self.assertFalse(result["pairing"])
        self.assertEqual(self.manager.actions, [])

    def test_actions_use_manager_result_and_never_repeat_pair(self):
        paired = self.call("pair")
        self.assertTrue(paired.get("qr") == self.manager.state["qr"])
        self.assertEqual(self.call()["pairing"], paired["pairing"])
        self.manager.state.update(status="active", last_seen=123)
        self.assertIsNone(self.call()["pairing"])
        self.assertTrue(self.call("write")["write"])
        self.assertFalse(self.call("readonly")["write"])
        self.assertEqual(self.call("pause")["status"], "paused")
        self.assertEqual(self.call("resume")["status"], "active")
        self.assertEqual(self.call("revoke")["status"], "revoked")
        self.assertEqual(self.manager.actions, ["pair", "write", "readonly", "pause", "resume", "revoke"])
        self.assertEqual(self.manager.reads, 8)

    def test_superseded_expired_and_completed_pairing(self):
        first = self.call("pair")["pairing"]
        second = self.call("pair")["pairing"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.call()["pairing"], second)
        self.manager.state["qr"] = ""
        self.assertIsNone(self.call()["pairing"])
        for status in ("active", "paused"):
            self.manager.state.update(status=status, qr=pixel())
            self.assertFalse("qr" in self.call("pair"))

    def check_rotation(self, status):
        first, replacement = pixel(), pixel(0)
        self.manager.state.update(status=status, qr=first)
        offered = self.call("pair")
        self.assertTrue(offered.get("qr") == first)
        self.assertEqual(self.call()["pairing"], offered["pairing"])
        # A changed snapshot invalidates the displayed code permanently, even
        # if the manager later reports the first image again.
        for image in (replacement, replacement, first, replacement):
            self.manager.state["qr"] = image
            state = self.call()
            self.assertEqual(state["status"], status)
            self.assertIsNone(state["pairing"])
            self.assertEqual(self.manager.actions, ["pair"])
        renewed = self.call("pair")
        self.assertTrue(renewed.get("qr") == replacement)
        self.assertNotEqual(offered["pairing"], renewed["pairing"])
        self.assertEqual(self.call()["pairing"], renewed["pairing"])
        self.assertEqual(self.manager.actions, ["pair", "pair"])

    def test_unpaired_code_rotation(self):
        self.check_rotation("unpaired")

    def test_revoked_code_rotation(self):
        self.check_rotation("revoked")

    def test_reject_non_png_and_malformed_data_without_echo(self):
        image = pixel()
        for invalid in (None, "", "https://example.invalid/", "data:image/svg+xml;base64,PHN2Zy8+",
                        image.replace("png", "jpeg"), image.replace(";base64", ";charset=UTF-8;base64"),
                        image[:25], image + "\n", image + "==", image + "#", image[:22] + "AAAA",
                        image[:22] + "A" * 1_000_000):
            self.manager.state["qr"] = invalid
            self.assertTrue(bool(self.call("pair", 400).get("error")))
        self.manager.state["qr"] = image
        self.assertTrue(self.call("pair").get("qr") == image)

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
            if manager.actions == ["pair", "pair"]:
                # Simulate a scan between the second pairing response and the next poll.
                manager.state.update(status="active", last_seen=0, name="<b>测试手机</b>" * 8)
            return state

        def action(name):
            fail = name == "write" and name not in manager.actions
            manager.error = ValueError("请重试 <i>未更改</i>") if fail else None
            original_action(name)

        manager.snapshot, manager.action = snapshot, action
        self.run_browser()
        self.assertEqual(manager.actions, ["pair", "pair", "write", "write", "pause", "resume", "readonly", "revoke"])

    def check_browser_rotation(self, status):
        self.manager.state["status"] = status
        original = self.manager.snapshot

        def rotate_after_pair():
            state = original()
            if self.manager.actions == ["pair"]:
                self.manager.state["qr"] = pixel(0)
            return state

        self.manager.snapshot = rotate_after_pair
        self.run_browser(status)
        self.assertEqual(self.manager.actions, ["pair", "pair"])

    def test_browser_unpaired_rotation_on_refresh(self):
        self.check_browser_rotation("unpaired")

    def test_browser_revoked_rotation_on_poll(self):
        self.check_browser_rotation("revoked")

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
let stage = 10, browser, unexpected = 0, reads = 0;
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
    document.querySelector("#code").hidden && !document.querySelector("#qr").hasAttribute("src")));
  const pair = async () => {
    await page.click("#pair");
    await page.waitForFunction(() => document.querySelector("#qr").naturalWidth === 1);
    assert(await page.isVisible("#code"));
  };
  if (rotation) {
    stage = 20;
    await enter();
    await noCode();
    await pair();
    const first = await page.getAttribute("#qr", "src");
    stage = 21;
    const updated = page.waitForResponse(origin + "/api/snapshot");
    if (rotation === "unpaired") await page.click("#refresh");
    const response = await updated;
    assert(response.ok());
    const state = await response.json();
    assert(state.status === rotation && !("qr" in state) && state.pairing === null);
    await page.waitForSelector("#pair:visible", {timeout:1500});
    await noCode();
    assert.equal(await page.getAttribute("#status", "data-state"), rotation);
    stage = 22;
    await pair();
    assert((await page.getAttribute("#qr", "src")) !== first);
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
  assert(await page.isDisabled("#write"));
  assert.equal(await page.textContent("#seen"), "暂无记录");
  stage = 13;
  await pair();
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
  await pair();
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
  assert(await page.isVisible("#pair"));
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
