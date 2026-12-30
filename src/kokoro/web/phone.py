"""Temporary Android companion. USB pairs the browser. The shared relay receives ciphertext only."""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import subprocess
import ssl
import threading
import time
from urllib.parse import urlsplit
import zlib

from kokoro.runtime import space_dir
from kokoro.tui.attach import ApiError, api_client
from kokoro.web.launcher import control

STATIC = Path(__file__).with_name("mobile")
FILES = {"index.html", "style.css", "panels.css", "panels.js", "app.js", "wire.js", "sw.js"}
AGENT = "sid name state closed_at pinned updated queued goal parent_sid owner_sid decision_sid patrol_sid".split()
MESSAGE = "record id ts sender body output activity steps timer_id reply_to state".split()
HISTORY_PAGE = 30


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def pick(row, fields):
    return {k: row[k] for k in fields if k in row}


def visible_agents(result):
    return [pick(a, AGENT) for a in result["agents"] if not a["closed_at"]]


def transcript(sid, rows, has_more=False, *, limit=HISTORY_PAGE):
    # Match the desktop reader's suffix-based fork IDs. An input cursor skips
    # its entire turn, so never cut between a message and its later inputs.
    start = max(0, len(rows) - limit)
    while start and rows[start].get("record", "").startswith("input:"):
        start -= 1
    page = [pick(row, MESSAGE) for row in rows[start:]]
    distance = 0
    for row, item in zip(reversed(rows), reversed(page)):
        if "record" not in item:
            if row.get("inherited"):
                distance += 1
                item["record"] = f"base:{sid}:{distance}"
            else:
                item["record"] = "msg:" + item["id"]
    return dict(history_sync=1, messages=page, has_more=bool(start or has_more))


class SendRejected(ValueError):
    """The request was rejected before it could enter the desktop queue."""


def mobile(api, request):
    action, sid = request.get("action"), request.get("sid")
    if action == "list":
        return dict(agents=visible_agents(api("list")), history_sync=1)
    if not isinstance(sid, str) or not sid or len(sid) > 128:
        raise ValueError("请重新选择会话")
    if action in ("goal-pause", "goal-resume"):
        api(action, sid=sid)
        return {"ok": True}
    if action == "send":
        text, key = request.get("text"), request.get("request_id")
        if not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise SendRejected("消息应为 1–10000 个字符")
        if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key.replace("-", "")):
            raise SendRejected("缺少消息标识")
        # The desktop queue deduplicates user messages by their exact request ID.
        message_id = "phone-" + key.replace("-", "")
        api("send", sid=sid, text=text, request_id=message_id)
        return {"ok": True, "id": message_id}
    if action == "history" and (before := request.get("before")) is not None:
        if not isinstance(before, str) or len(before) > 512 or not before.startswith(("msg:", "input:", f"base:{sid}:")):
            raise ValueError("记录位置无效")
        if not any(a["sid"] == sid for a in visible_agents(api("list"))):
            raise ValueError("请重新选择会话")
        page = api("history", sid=sid, before=before, limit=HISTORY_PAGE)
        return transcript(sid, page["messages"], page["has_more"])
    if action not in ("state", "history"):
        raise ValueError("手机端未开放此操作")
    args = pick(request, ["state_version", "history_version", "watch"]) if action == "state" else {}
    args["panel"] = "network" if action == "state" and request.get("panel") == "network" else ""
    result = api("state", sid=sid, **args)
    if result.get("unchanged"):
        return {"unchanged": True}
    agents = visible_agents(result)
    if not any(a["sid"] == sid and a["name"] == result.get("selected", a["name"]) for a in agents):
        raise ValueError("请重新选择会话")
    messages = None if action == "state" and request.get("panel_only") is True else result.get("messages")
    data = transcript(sid, messages) if messages is not None else dict(history_sync=1, messages=None)
    if action == "history":
        return data
    out = pick(result, ["selected", "goal", "history_version", "state_version", "watch", "flow"])
    return dict(out, agents=agents, **data)


class Link:
    def __init__(self, api, keys=None):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.api = api
        self.keys = keys or [AESGCM.generate_key(bit_length=256) for _ in range(2)]
        self.rx, self.tx = map(AESGCM, self.keys)
        self.seen = set()
        self.channel = "kokoro/" + secrets.token_hex(24)
        self.lock = threading.Lock()

    def handle(self, request, nonce):
        with self.lock:
            if nonce in self.seen:
                return None
            self.seen.add(nonce)
        return mobile(self.api, request)

    def exchange(self, blob):
        from cryptography.exceptions import InvalidTag
        nonce = blob[:12]
        try:
            if len(blob) < 28:
                return None
            request = json.loads(self.rx.decrypt(nonce, blob[12:], None))
        except (ValueError, InvalidTag):
            return None
        if not isinstance(request, dict) or type(request.get("sent")) is not int or abs(time.time()-request["sent"]) > 120:
            return None
        try:
            body = self.handle(request, nonce)
            if body is None:
                return None
        except ApiError as exc:
            body = {"error": str(exc)}
            if request.get("action") == "send" and exc.code in ("session_missing", "invalid_request", "conflict"):
                body["rejected"] = True
        except SendRejected as exc:
            body = {"error": str(exc), "rejected": True}
        except ValueError as exc:
            body = {"error": str(exc)}
        except Exception:
            body = {"error": "电脑端暂时无法连接，请稍后重试"}
        # Each request nonce is used at most once for a reply, under a separate key.
        return self.tx.encrypt(nonce, zlib.compress(encode(body), 3), None)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", mime)
        self.send_header("Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'none'; connect-src 'self' " + self.server.endpoint)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        name = "index.html" if self.path == "/" else self.path[1:]
        if self.headers.get("Host") != self.server.origin[7:] or name not in FILES | {"mqtt.min.js"}:
            return self.reply(404)
        path = self.server.bundle if name == "mqtt.min.js" else STATIC / name
        self.reply(200, path.read_bytes(), mimetypes.guess_type(name)[0] + "; charset=utf-8")

    def do_POST(self):
        srv = self.server
        if (self.path != "/pair" or self.headers.get("Host") != srv.origin[7:]
                or self.headers.get("Origin") != srv.origin or self.headers.get("Content-Length") != "43"):
            return self.reply(403)
        self.connection.settimeout(5)
        payload = self.rfile.read(43)
        with srv.link.lock:
            if not srv.ticket or time.monotonic() > srv.until or not secrets.compare_digest(payload, srv.ticket):
                return self.reply(403)
            srv.ticket = b""
        print("USB paired", flush=True)
        self.reply(200, encode(dict(endpoint=srv.endpoint, channel=srv.link.channel,
            keys=[base64.b64encode(k).decode() for k in srv.link.keys])), "application/json")
        srv.paired.set()


def connect(link, endpoint, user=None, password=None, loopback_port=None, *, topic=None, wait=True):
    import paho.mqtt.client as mqtt
    import certifi

    uri = urlsplit(endpoint)
    topic = topic or link.channel
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, transport="websockets")
    if user:
        client.username_pw_set(user, password)
    client.ws_set_options(path=uri.path)
    if not wait:
        client.reconnect_delay_set(min_delay=1, max_delay=10)
    if not loopback_port:
        client.tls_set_context(ssl.create_default_context(cafile=certifi.where()))
    proxy = urlsplit(os.getenv("https_proxy") or os.getenv("HTTPS_PROXY", ""))
    if not loopback_port and proxy.scheme == "http":
        import socks
        client.proxy_set(proxy_type=socks.HTTP, proxy_addr=proxy.hostname, proxy_port=proxy.port or 80)

    ready = threading.Event()
    def connected(c, userdata, flags, code, properties):
        if not code.is_failure:
            c.subscribe(topic + "/in")

    def subscribed(c, userdata, mid, codes, properties):
        if not any(code.is_failure for code in codes):
            ready.set()

    def receive(c, userdata, message):
        if message.retain or len(message.payload) > 100000:
            return
        answer = link.exchange(message.payload)
        if answer is not None:
            c.publish(topic + "/out", message.payload[:12] + answer)

    client.on_connect, client.on_subscribe, client.on_message = connected, subscribed, receive
    keepalive = 30 if wait else 12
    if loopback_port:
        client.connect_async("127.0.0.1", loopback_port, keepalive)
    else:
        client.connect_async(uri.hostname, uri.port or 443, keepalive)
    client.loop_start()
    if not wait:
        return client
    if not ready.wait(25):
        client.disconnect()
        raise SystemExit("无法连接中继，请检查网络和 HTTPS 代理")
    print("Relay ready", flush=True)
    return client


def pair(link, endpoint, bundle, agent):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as local:
        local.link, local.bundle, local.endpoint = link, bundle, endpoint
        local.origin = f"http://127.0.0.1:{local.server_port}"
        local.ticket = secrets.token_urlsafe(32).encode()
        local.until = time.monotonic() + 120
        local.paired = threading.Event()
        socket = f"tcp:{local.server_port}"
        adb = ["adb", "-d"]
        subprocess.run(adb + ["reverse", "--no-rebind", socket, socket], check=True)
        threading.Thread(target=local.serve_forever, daemon=True).start()
        try:
            url = local.origin + "/#key=" + local.ticket.decode()
            if agent:
                url += "&agent=" + agent
            print("Pairing on", local.origin, flush=True)
            subprocess.run(adb + ["shell"], input=(
                "am start -a android.intent.action.VIEW -d '" + url + "' com.android.chrome\n"
            ).encode(), check=True, stdout=subprocess.DEVNULL, timeout=15)
            if not local.paired.wait(120):
                raise SystemExit("未收到配对请求，请检查手机浏览器")
        finally:
            subprocess.run(adb + ["reverse", "--remove", socket], timeout=10, check=False)
            local.shutdown()
    print("USB mapping removed", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--endpoint", default="wss://broker.emqx.io:8084/mqtt")
    p.add_argument("--bundle", required=True, type=Path, help="Path to mqtt.js browser bundle mqtt.min.js")
    p.add_argument("--hours", type=int, choices=range(1, 9), default=8)
    p.add_argument("-C", type=Path, default=Path.cwd())
    p.add_argument("--agent", default="")
    args = p.parse_args()
    if not re.fullmatch(r"wss://[a-zA-Z0-9.-]+(:[0-9]+)?/mqtt", args.endpoint) or not re.fullmatch("[a-f0-9]*", args.agent):
        p.error("需要 WSS 地址和合法的会话 ID")
    if not args.bundle.is_file():
        p.error("缺少 mqtt.min.js")
    cwd = args.C.resolve()
    address, state = control(space_dir(cwd))
    if not address or not state.get("runner"):
        p.error("请先启动项目 Web")
    link = Link(api_client(address, cwd))
    client = connect(link, args.endpoint)
    try:
        pair(link, args.endpoint, args.bundle, args.agent)
        time.sleep(args.hours * 3600)
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
