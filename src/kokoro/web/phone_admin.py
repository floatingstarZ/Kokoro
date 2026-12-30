"""Loopback-only desktop controls for the Android companion."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading


PAGE = Path(__file__).with_name("mobile") / "admin.html"
ROUTES = {"/api/" + name: name for name in (
    "snapshot", "account", "qr", "qr-cancel", "pause", "resume", "revoke", "readonly", "write",
)}


class _Admin(ThreadingHTTPServer):
    # server_close() waits for any in-flight manager calls.
    daemon_threads = False

    def __init__(self, manager):
        self.page = PAGE.read_bytes()
        self.manager = manager
        self.lock = threading.Lock()
        self.key = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", 0), _Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    def run(self, action):
        # Keep an action and its resulting snapshot together, even with multiple tabs.
        with self.lock:
            login = qr = None
            if action == "account":
                login = self.manager.create_account()
            elif action == "qr":
                qr = self.manager.create_qr()
            elif action != "snapshot":
                self.manager.action(action)
            state = self.manager.snapshot()
            result = {key: state[key] for key in ("name", "status", "last_seen", "write", "username", "can_login")}
            if "can_qr" in state:
                result.update({key: state[key] for key in ("can_qr", "qr_id", "qr_seconds")})
            if qr and qr["qr_id"] == state["qr_id"]:
                result["qr_rows"] = qr["qr_rows"]
            if login and state["username"] == login["username"] and state["status"] != "paused":
                result["password"] = login["password"]
            return result


class _Handler(BaseHTTPRequestHandler):
    timeout = 5

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            pass  # The tab closed or navigated away.

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        # Also suppress request text in the standard library's parser errors.
        self.reply(code)

    def reply(self, code, body=b"", nonce=None):
        policy = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        if nonce:
            policy += (f"; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                       "connect-src 'self'")
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", policy)
        self.send_header("Content-Type", "text/html; charset=utf-8" if nonce else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        if self.request_version not in ("HTTP/1.0", "HTTP/1.1"):
            return False
        # BaseHTTPRequestHandler normalizes initial double slashes. Only exact,
        # bodyless requests to the routes below are part of this protocol.
        return (
            self.requestline.split()[1] == self.path
            and self.headers.get_all("Host") == [self.server.host]
            and self.headers.get_all("Content-Length") in (None, ["0"])
            and "Transfer-Encoding" not in self.headers
            and "Expect" not in self.headers
            and self.headers.get_all("Referer") in (None, [self.server.origin + "/"])
        )

    def do_GET(self):
        if (not self.local() or self.headers.get_all("Origin") not in (None, [self.server.origin])
                or self.headers.get_all("Sec-Fetch-Site") not in (None, ["none"], ["same-origin"])):
            return self.reply(403)
        if self.path != "/":
            return self.reply(404)
        nonce = secrets.token_urlsafe(18)
        self.reply(200, self.server.page.replace(b"{{nonce}}", nonce.encode()), nonce)

    def do_POST(self):
        if (not self.local() or self.headers.get_all("Origin") != [self.server.origin]
                or self.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"])):
            return self.reply(403)
        keys = self.headers.get_all("X-Phone-Admin", [])
        if len(keys) != 1 or not keys[0].isascii() or not secrets.compare_digest(keys[0], self.server.key):
            return self.reply(403)
        action = ROUTES.get(self.path)
        if not action:
            return self.reply(404)
        try:
            data = json.dumps(self.server.run(action), allow_nan=False).encode()
        except ValueError as exc:
            return self.reply(400, json.dumps({"error": str(exc)[:240] or "操作失败，请重试。"}).encode())
        except Exception:
            return self.reply(500, json.dumps({"error": "暂时无法读取手机状态，请稍后重试。"}).encode())
        self.reply(200, data)


def start_admin(manager):
    """Start a private desktop server. Call shutdown(), then server_close() to stop."""
    server = _Admin(manager)
    server.thread = threading.Thread(target=server.serve_forever, args=(0.05,),
                                     name="kokoro-phone-admin", daemon=True)
    try:
        server.thread.start()
        print("手机管理", f"{server.origin}/#key={server.key}", flush=True)
    except BaseException:
        if server.thread.is_alive():
            server.shutdown()
        server.server_close()
        raise
    return server
