"""Single-device Android companion. Desktop authorization is checked on every call."""
import argparse
import base64
import fcntl
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sqlite3
import subprocess
import threading
import time
from urllib.parse import urlsplit

from kokoro.runtime import machine_dir, space_dir
from kokoro.tui.attach import api_client
from kokoro.web.launcher import control
from kokoro.web.phone import Link, connect, encode, mobile

TRIAL = "wss://broker.emqx.io:8084/mqtt"


class DeviceLink(Link):
    def handle(self, request, nonce):
        return self.api(self, request, nonce)


class Devices:
    def __init__(self, path, relay, api, dial=connect):
        self.relay, self.api, self.dial = relay, api, dial
        self.lock = threading.RLock()
        self.client = self.link = self.last_seen = None
        self.qr = ""
        self.deadline = 0
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS device (id INTEGER PRIMARY KEY, data TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS seen (nonce BLOB PRIMARY KEY, ts INTEGER)")
        row = self.db.execute("SELECT data FROM device WHERE id=1").fetchone()
        self.device = json.loads(row[0]) if row else {"status": "unpaired"}
        if config := self.device.get("config"):
            try:
                if config["endpoint"] != relay["endpoint"] or config.get("hostKey") != relay.get("hostKey"):
                    raise ValueError("中继已变更，请先用原配置解除配对")
                if relay.get("fallback") and config.get("fallback", {}).get("endpoint") != relay["fallback"]["endpoint"]:
                    raise ValueError("备用入口已变更，请先用原配置解除配对")
                self.start(config)
            except Exception:
                self.db.close()
                raise

    def start(self, config):
        link = DeviceLink(self.handle, [base64.b64decode(k) for k in config["keys"]])
        link.channel = config["channel"]
        self.link = link
        if config["endpoint"].endswith("/link"):
            # An unreachable broker must never block the LAN listener, pairing, or admin page.
            if self.relay.get("fallback"):
                self.client = self.dial(link, topic=config["fallback"]["channel"],
                                        wait=False, **self.relay["fallback"])
            return
        try:
            self.client = self.dial(link, **self.relay)
        except SystemExit as exc:
            self.link = None
            raise ValueError(str(exc)) from exc

    def save(self, device):
        with self.db:
            self.db.execute("REPLACE INTO device VALUES(1, ?)", (json.dumps(device),))
        self.device = device

    def snapshot(self):
        with self.lock:
            return dict(name=self.device.get("name", ""), status=self.device["status"],
                        last_seen=self.last_seen, write=self.device.get("write", False),
                        qr=self.qr if time.monotonic() < self.deadline else "")

    def current_link(self):
        with self.lock:
            if self.device["status"] == "unpaired" and time.monotonic() >= self.deadline:
                return None
            return self.link

    def action(self, action):
        with self.lock:
            state = self.device["status"]
            if action == "pair":
                if state in ("paused", "active"):
                    raise ValueError("请先解除原设备")
                import segno
                if self.link:
                    self.detach()
                link = Link(None)
                config = dict(endpoint=self.relay["endpoint"], channel=link.channel,
                              keys=[base64.b64encode(k).decode() for k in link.keys])
                if "hostKey" in self.relay:
                    config["hostKey"] = self.relay["hostKey"]
                if fallback := self.relay.get("fallback"):
                    # A broker sees its MQTT topic. Never use the SSH credential as that topic.
                    config["fallback"] = dict(endpoint=fallback["endpoint"], channel="kokoro/" + secrets.token_hex(24))
                self.start(config)
                self.pending = config
                self.qr = segno.make(self.payload(), micro=False).png_data_uri(scale=5)
                self.deadline = time.monotonic() + 120
                self.device = {"status": "unpaired"}
            elif action == "revoke":
                self.save({"status": "revoked"})
                self.detach()
            elif state in ("active", "paused") and action in ("readonly", "write"):
                self.save(dict(self.device, write=action == "write"))
            elif (state, action) in (("active", "pause"), ("paused", "resume")):
                self.save(dict(self.device, status="paused" if action == "pause" else "active"))
            else:
                raise ValueError("设备状态已改变，请刷新")

    def payload(self):
        def credentials(profile):
            return {k: profile[k] for k in ("user", "password") if k in profile}

        payload = {**self.pending, **credentials(self.relay)}
        if "fallback" in payload:
            payload["fallback"] = {**payload["fallback"], **credentials(self.relay["fallback"])}
        return encode(payload).decode()

    def detach(self):
        self.link = self.last_seen = self.pending = None
        self.deadline = 0
        self.qr = ""
        if self.client:
            self.client.disconnect()
            self.client = None

    def home(self):
        agents = mobile(self.api, {"action": "list"})["agents"]
        if not agents:
            return {"agents": []}
        sid = next((a["sid"] for a in agents if a["name"] == "手机试用"), agents[0]["sid"])
        state = mobile(self.api, {"action": "state", "sid": sid})
        return dict(state, initial_sid=sid, writable=self.device["write"])

    def handle(self, link, request, nonce):
        with self.lock:
            if self.link is not link:
                raise ValueError("设备已解除")
            # Remember recent deliveries across process restarts as well as reconnects.
            with self.db:
                self.db.execute("DELETE FROM seen WHERE ts < ?", (time.time() - 245,))
                added = self.db.execute("INSERT OR IGNORE INTO seen VALUES(?,?)", (nonce, time.time()))
                if not added.rowcount:
                    return None
            device = request.get("device")
            if not isinstance(device, str) or not re.fullmatch("[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}", device):
                raise ValueError("设备标识无效")
            action = request.get("action")
            if self.device["status"] == "unpaired":
                if action != "pair" or time.monotonic() >= self.deadline:
                    raise ValueError("请重新配对")
                self.save(dict(status="active", id=device, name=str(request.get("name") or "Android")[:64],
                               write=False, config=self.pending))
                self.deadline, self.qr, self.pending = 0, "", None
            if device != self.device.get("id"):
                raise ValueError("设备未获授权")
            if self.device["status"] != "active":
                raise ValueError("电脑已暂停该设备")
            self.last_seen = int(time.time())
            if action == "pair":
                return {"ok": True, "home": self.home()} if request.get("home") else {"ok": True}
            if action not in ("list", "state") and not self.device["write"]:
                raise ValueError("设备只读，请在电脑端授权")
            return dict(mobile(self.api, request), writable=self.device["write"])

    def close(self):
        with self.lock:
            self.detach()
            self.db.close()


def relay_config(path):
    if not path:
        return {"endpoint": TRIAL}
    if path.stat().st_mode & 0o077:
        raise ValueError("中继配置请设为仅本人可读写 (chmod 600)")
    cfg = json.loads(path.read_text())
    if not isinstance(cfg, dict):
        raise ValueError("中继配置必须为 JSON 对象")
    port = cfg.get("loopback_port", 1)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("本机中继端口无效")
    fields = {"endpoint", "user", "password"}
    if (set(cfg) - {"loopback_port"} != fields
            or not all(isinstance(cfg[k], str) and 0 < len(cfg[k]) <= 512 for k in fields)
            or not re.fullmatch(r"wss://[a-zA-Z0-9.-]+(:[0-9]+)?/mqtt", cfg["endpoint"])
            or cfg["endpoint"] == TRIAL):
        raise ValueError("需要私有 WSS 中继地址和专用账号")
    return cfg


def direct_config(endpoint):
    if not re.fullmatch(r"wss://[a-zA-Z0-9.-]{1,253}(?::[0-9]{1,5})?/link", endpoint):
        raise ValueError("手机直连地址须为 wss://域名/link")
    if urlsplit(endpoint).port == 0:
        raise ValueError("直连端口无效")
    return {"endpoint": endpoint}


def start_direct(manager, port):
    """Only encrypted phone frames reach this listener. TLS terminates at the proxy."""
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.server import serve

    def authorize(ws, request):
        link = manager.current_link()
        if request.path != "/link" or request.headers.get_all("Origin") or link is None:
            return ws.respond(404, "Not found")
        auth = request.headers.get_all("Authorization")
        if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), b"Bearer " + link.channel.encode()):
            return ws.respond(403, "Forbidden")
        ws.link = link

    def handle(ws):
        try:
            while True:
                packet = ws.recv(timeout=60)
                if not isinstance(packet, bytes):
                    return ws.close(1003)
                # Devices.handle checks link identity and permissions under its lock.
                answer = ws.link.exchange(packet)
                if answer is None or manager.current_link() is not ws.link:
                    return ws.close(1008)
                ws.send(packet[:12] + answer)
        except (ConnectionClosed, TimeoutError):
            pass

    server = serve(handle, "127.0.0.1", port, process_request=authorize, compression=None,
                   max_size=100_000, max_queue=4, open_timeout=5, close_timeout=2, server_header=None)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def project_api(cwd, root):
    """Refresh the destination before a request if Web published a new address. Never replay writes."""
    record = machine_dir(root) / "service.json"
    stamp = client = None

    def api(action, **kwargs):
        nonlocal stamp, client
        current = record.stat().st_mtime_ns
        if current != stamp:
            address, state = control(root)
            if not address or not state.get("runner"):
                raise ValueError("项目 Web 暂未就绪")
            client = api_client(address, cwd)
            stamp = current
        return client(action, **kwargs)

    return api


def main():
    from kokoro.web.phone_admin import start_admin
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--relay", type=Path, help="Private WSS MQTT profile")
    source.add_argument("--direct", metavar="WSS_URL", help="Public WSS URL ending in /link")
    source.add_argument("--ssh", metavar="HOST", help="Phone-reachable SSH hostname or IP")
    p.add_argument("--fallback", metavar="PROFILE", help="SSH backup via private MQTT profile or 'trial' (public test broker)")
    p.add_argument("--bind", help="SSH listen IP (default 127.0.0.1)")
    p.add_argument("--port", type=int, help="Listen port (direct 18781, SSH 18782)")
    source.add_argument("--trial", action="store_true", help="Temporary public broker, non-sensitive testing only")
    p.add_argument("-C", type=Path, default=Path.cwd())
    p.add_argument("--temporary", action="store_true", help="Forget device on exit and stop after eight hours")
    p.add_argument("--usb", action="store_true", help="Provision the debug APK on one trusted Android device")
    args = p.parse_args()
    if args.fallback is not None and not args.ssh:
        p.error("--fallback 仅用于 --ssh")
    if args.bind is not None and not args.ssh:
        p.error("--bind 仅用于 --ssh")
    if args.port is not None and (not (args.direct or args.ssh) or not 1 <= args.port <= 65535):
        p.error("--port 仅用于 --direct 或 --ssh，范围 1–65535")
    os.umask(0o077)
    cwd = args.C.resolve()
    root = space_dir(cwd)
    address, state = control(root)
    if not address or not state.get("runner"):
        p.error("请先启动项目 Web")
    directory = machine_dir(root) / "android"
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            p.error("设备管理已在运行")
        temporary = args.temporary or args.trial
        direct = None
        try:
            if args.ssh is not None:
                try:
                    from kokoro.web.phone_ssh import Tunnel, ssh_config
                except ImportError:
                    p.error("请先安装手机依赖 pip install '.[phone]'")
                relay, key = ssh_config(args.ssh, args.port or 18782, None if temporary else directory / "ssh.key")
                if args.fallback:
                    if args.fallback == "trial":
                        print("试用公共中继，订阅者可见密文和流量。请勿用于敏感项目。", flush=True)
                    relay["fallback"] = relay_config(None if args.fallback == "trial" else Path(args.fallback))
            else:
                relay = direct_config(args.direct) if args.direct is not None else relay_config(args.relay)
            manager = Devices(":memory:" if temporary else directory / "devices.sqlite",
                              relay, project_api(cwd, root))
            if args.ssh:
                direct = Tunnel(manager, key, args.bind or "127.0.0.1", args.port or 18782)
            elif args.direct:
                direct = start_direct(manager, args.port or 18781)
        except (ValueError, OSError) as exc:
            p.error(str(exc))
        server = start_admin(manager)
        done = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: done.set())
        try:
            if args.usb:
                manager.action("pair")
                adb = ["adb", "-d", "shell", "-T"]
                package = "io.kokoro.mobile"
                subprocess.run(adb + ["am force-stop " + package], check=True, timeout=10)
                subprocess.run(adb + ["run-as " + package + " sh -c 'umask 077; mkdir -p files; cat > files/pair.json'"],
                               input=manager.payload().encode(), check=True, timeout=10)
                subprocess.run(adb + ["am start -n " + package + "/.MainActivity"], check=True, timeout=10)
            done.wait(8 * 3600 if temporary else None)
        finally:
            if direct:
                direct.shutdown()
            server.shutdown()
            server.server_close()
            manager.close()


if __name__ == "__main__":
    main()
