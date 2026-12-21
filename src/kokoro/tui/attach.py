"""Join the Web terminal from a real TTY, without a second Codex process."""

import json
import os
import select
import signal
import sys
import termios
import threading
import tty
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

# Ctrl+Q in legacy terminals, Kitty/CSI-u and xterm modifyOtherKeys.
DETACH_KEYS = (b"\x11", b"\x1b[113;5u", b"\x1b[113;5:1u", b"\x1b[27;5;113~")


def dimensions():
    cols, rows = os.get_terminal_size(0)
    return {"cols": cols, "rows": rows}


def read_input(fd):
    data = os.read(fd, 65536)
    # A terminal or SSH may split an escape sequence across reads. Don't hold
    # an ordinary Escape key indefinitely while waiting for a possible suffix.
    start = data.rfind(b"\x1b")
    while start >= 0:
        tail = data[start:]
        if not any(k.startswith(tail) and k != tail for k in DETACH_KEYS):
            break
        if not select.select([fd], [], [], 0.03)[0] or not (part := os.read(fd, 65536)):
            break
        data += part
    for key in DETACH_KEYS:
        before, match, after = data.partition(key)
        if match:
            # A separate Kitty key-up (CSI 113;5:3u) can crash Textual's parser.
            # Stop release reports and let any already in flight reach the TTY.
            if key.endswith(b"u"):
                sys.stdout.write("\x1b[=0u")
                sys.stdout.flush()
                if not after:
                    select.select([fd], [], [], 0.04)
            return before, True
    return data, not data


def relay(ws, sid, token):
    stopped = threading.Event()
    resized = threading.Event()
    errors = []

    def output():
        try:
            for frame in ws:
                if isinstance(frame, bytes):
                    sys.stdout.buffer.write(frame)
                    sys.stdout.buffer.flush()
                else:
                    msg = json.loads(frame)
                    if msg.get("error"):
                        errors.append(msg["error"])
                    if msg.get("ready"):
                        resized.set()
        except ConnectionClosed:
            if ws.close_code == 4002:
                errors.append("终端已在另一个窗口接入")
            elif ws.close_code != 4001:
                errors.append("终端连接已断开")
        finally:
            stopped.set()

    original = termios.tcgetattr(0)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    signal.signal(signal.SIGWINCH, lambda *_: resized.set())
    print("按 Ctrl+Q 断开，Agent 继续在后台运行。", file=sys.stderr, flush=True)
    reader = threading.Thread(target=output, daemon=True)
    try:
        tty.setraw(0)
        ws.send(json.dumps(dict(sid=sid, token=token, **dimensions())))
        reader.start()
        while not stopped.is_set():
            if resized.is_set():
                resized.clear()
                ws.send(json.dumps(dimensions()))
            if select.select([0], [], [], 0.1)[0]:
                data, detach = read_input(0)
                if data:
                    ws.send(data)
                if detach:
                    break
    except ConnectionClosed:
        pass
    finally:
        ws.close()
        if reader.ident:
            reader.join(timeout=1)
        termios.tcsetattr(0, termios.TCSAFLUSH, original)
        # Restore the shell when detaching mid-screen from a still-running CLI.
        sys.stdout.write("\033[?2004l\033[?1000l\033[?1006l\033[?1049l\033[?25h\033[0m")
        sys.stdout.flush()
    if errors:
        raise ValueError(errors[0])


class ApiError(ValueError):
    def __init__(self, response):
        super().__init__(response["error"])
        self.code = response.get("code")


def api_client(address, cwd):
    url, _, key = address.partition("/#key=")
    opener = build_opener(ProxyHandler({}))

    def api(action, **fields):
        request = Request(
            url + "/api",
            json.dumps(dict(action=action, cwd=str(cwd), **fields)).encode(),
            {"Content-Type": "application/json", "X-KoKoRo": "1", "X-Space-Key": key},
        )
        try:
            with opener.open(request, timeout=10) as response:
                return json.load(response)
        except HTTPError as exc:
            if exc.code in (400, 404, 409, 500, 502):
                body = json.load(exc)
                if "error" in body:
                    exc.close()
                    raise ApiError(body) from exc
            raise

    return api


def join(address, api, sid):
    endpoint = api("state")["terminal"]
    url = address.partition("/#")[0]
    with connect(endpoint["url"], origin=url, proxy=None, close_timeout=1, max_size=4 * 1024 * 1024) as ws:
        # The TUI also owns signal handlers. Restore them when control returns to it.
        saved = {
            sig: signal.getsignal(sig)
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGWINCH)
        }
        try:
            relay(ws, sid, endpoint["token"])
        finally:
            for sig, handler in saved.items():
                signal.signal(sig, handler)


def run(address, cwd, name):
    api = api_client(address, cwd)
    if not name:
        agents = api("list")["agents"]
        for agent in agents:
            print(f"{agent['name']}\t{agent['state']}\t{agent['terminal']}")
        if not agents:
            print("暂无 Agent。用 kokoro web attach 名称 创建并接入。")
        return

    agent = api("create", name=name)  # Idempotent lookup by name.
    if agent["closed_at"]:
        raise SystemExit("会话已关闭，请先在 Web 中重新打开")
    join(address, api, agent["sid"])
