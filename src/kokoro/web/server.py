"""Local web frontend and background service for a single KoKoRo Space."""

import errno
import fcntl
import hashlib
import json
import os
import re
import secrets
import signal
import socket
import stat
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kokoro.codex.native_pty import REPLAY_LIMIT, terminal_server
from kokoro.core.history import history_page, search_history
from kokoro.core.space import Space
from kokoro.errors import Conflict, RequestError, SessionMissing
from kokoro.infra.app_server import AppServerRpcError
from kokoro.runtime import BUNDLED, DATA, LOCAL_CODE, MODULES, PROJECT, WEB_VERSION, machine_dir
from kokoro.web.build import WebBuild, digest
from kokoro.web.system_stats import SystemStats

HERE = Path(__file__).resolve().parent / "static"
ASSETS = HERE / "vendor"


WEB_FILES = {
    "/": HERE / "index.html",
    **{"/" + name: HERE / name for name in (
        "app.js", "api.js", "sessions.js", "collaboration.js", "network.js",
        "alignment.js", "compare.js", "terminal.js", "history-search.js", "style.css",
    )},
    **{"/" + name: ASSETS / name for name in ("xterm.css", "xterm.js", "addon-fit.js")},
}

BOARD_POLICY = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


def board_file(space):
    # Publish only the dedicated standalone page, never the whole workspace.
    path = space.archive.root / "workspace" / "绘心" / "index.html"
    try:
        if path.is_file() and path.resolve() == path and path.stat().st_nlink == 1:
            return path
    except (OSError, RuntimeError):
        return None


def state_response(instance, request, state, system):
    """Compare the complete view after the Space lock, including non-SQL state."""
    # The next read will have different cursors. Don't hash a one-off history or inbox.
    if ("state_version" not in request or "items" in state.get("replies", {})
            or (state["history_version"] and state["messages"] is not None)):
        state["system"] = system
        return state

    # Encode once, outside the lock. The large agent index is mostly ASCII,
    # while messages, rules and other free text stay in UTF-8.
    agents = json.dumps(state.pop("agents"), separators=(",", ":")).encode()
    details = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
    params = request.copy()
    previous = params.pop("state_version")
    stamp = hashlib.sha256(json.dumps([instance, params], sort_keys=True).encode())
    stamp.update(agents)
    stamp.update(details)
    version = stamp.hexdigest()
    if previous == version:
        return dict(unchanged=True, system=system)

    # Join the two nonempty objects and the array without re-encoding the snapshot.
    extra = json.dumps(dict(state_version=version, system=system), ensure_ascii=False).encode()
    return b"".join((memoryview(details)[:-1], b',"agents":', agents, b",", extra[1:]))


def approval_turns(space):
    # The Codex client answers by request id. Ambiguous routes must fail closed.
    requests = space.approvals.values()
    if any(len({r[field] for r in requests}) != len(requests) for field in ("id", "token")):
        raise Conflict("审批请求标识冲突，请重新核实")
    return {r["turn"]: r for r in space.rows(
        "SELECT id,name,target_sid,turn FROM messages WHERE state='running'")}


def approval_task(agent, approval, running):
    """The request, active turn and stable session must agree at read AND write time."""
    details = approval["details"]
    turn = details.get("turnId")
    task = running.get(turn)
    if (not agent or agent["closed_at"] or not agent["thread"] or not turn or not task or task["name"] != agent["name"]
            or task["target_sid"] not in (None, agent["sid"]) or details.get("threadId") != agent["thread"]):
        raise Conflict("审批与原任务的会话不一致，请重新核实")
    return task


def check_attention_write(space, request):
    """Called under the same Space lock as action(), including close/reopen and rename."""
    sid = request.get("sid")
    agent = space.by_sid(sid) if sid else space.agent(request.get("name"))
    if request["action"] == "approval":
        approval = space.approvals.get(agent["name"])
        if approval:
            approval_task(agent, approval, approval_turns(space))
        return  # action() still checks the exact request token.
    row = space.one("SELECT target_sid FROM messages WHERE name=? AND id=? AND state='unknown'",
                    agent["name"], request.get("id"))
    # Retain the legacy no-op for a missing record. New confirmations also bind
    # the displayed identity and whether releasing this queue would take effect now.
    if not row:
        return
    if row["target_sid"] not in (None, agent["sid"]):
        raise Conflict("待核对记录与会话不一致，请重新核实")
    if "expected_closed_at" in request and (not sid or request.get("name") != agent["name"]
                                            or request["expected_closed_at"] != agent["closed_at"]):
        raise Conflict("会话名称或开闭状态已变化，请重新核实后再确认")


def attention_items(space, state, request):
    """Under the snapshot lock, collect actionable records, including older and closed ones."""
    # Indexed by state. Only an open list needs a snippet, never an entire conversation.
    blocked = space.rows("""
        SELECT name,target_sid,id,ts,CASE WHEN ? THEN substr(body,1,65) END AS preview
        FROM messages WHERE state='unknown' ORDER BY rowid
    """, request.get("panel") == "attention")
    if not blocked and not space.approvals:
        return []
    agents = {a["name"]: a for a in state["agents"]}
    items = []
    messages = state["messages"]

    def add(sid, key, approval=None):
        kind = "approval" if approval else "review"
        mid = approval["message_id"] if approval else key
        item = dict(sid=sid, kind=kind, id=key)
        detail = request.get("attention_item") == item
        if approval:
            item["method"] = approval["kind"]
        focus = request.get("approval_key" if approval else "review_id")
        earlier = (key == focus and sid == request.get("sid") and not request.get("reply")
                   and messages is not None and not any(m.get("id") == mid and not m.get("inherited") for m in messages))
        if detail or earlier:
            # Both paths use the verified primary key. Ordinary history stays at 100.
            record = dict(space.one("""SELECT id,name,sender,body,ts,state,timer_id,reply_to,depth,turn,
                                       CASE WHEN state='unknown' THEN output END AS output
                                       FROM messages WHERE id=?""", mid))
            if earlier:
                messages.insert(0, dict(record, earlier=True))
            if detail:
                item["detail"] = dict(record=record)
                if approval:
                    item["detail"]["approval"] = approval
        items.append(item)
        return item

    if space.approvals:
        running = approval_turns(space)
        state["approval"] = None
        for name, approval in space.approvals.items():
            agent = agents.get(name)
            if agent and agent["closed_at"]:
                continue
            task = approval_task(agent, approval, running)
            # Track replacement even within the same turn, without sharing the action token.
            key = digest(approval["token"].encode())[:24]
            req = dict(approval, key=key, message_id=task["id"])
            add(agent["sid"], key, req)
            if state["selected"] == name:
                state["approval"] = req
    for row in blocked:
        agent = agents.get(row["name"])
        # Native turns have no target_sid. A conflicting stored identity is not an empty list.
        if not agent or row["target_sid"] not in (None, agent["sid"]):
            raise Conflict("待核对记录与会话不一致，请重新核实")
        item = add(agent["sid"], row["id"])
        item["ts"] = row["ts"]
        if row["preview"] is not None:
            item["preview"] = row["preview"]
    return items


def preference_notes(space):
    """Read only per-Agent notes, on demand and outside the Space lock."""
    notes = []
    skipped = 0
    try:
        base = DATA if space.skills.parent == BUNDLED else space.skills.parent
        preferences = base / "preferences"
        if LOCAL_CODE:
            preferences = Path(os.getenv("KOKORO_PREFERENCES", preferences))
        root = os.open(preferences, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return dict(notes=[], skipped=0)
    try:
        for filename in sorted(os.listdir(root)):
            match = re.fullmatch(r"(\w[\w.-]{0,31})--([a-f0-9]{32})\.md", filename)
            if not match:
                continue
            try:
                fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
                with os.fdopen(fd, "rb") as file:
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        skipped += 1
                        continue
                    text = file.read(1024 * 1024 + 1)
                    if len(text) > 1024 * 1024:
                        skipped += 1
                        continue
                    lines = [line for line in text.decode().splitlines() if line.strip()]
                    if lines:
                        notes.append(dict(name=match[1], sid=match[2], lines=lines))
            except (OSError, UnicodeError):
                skipped += 1
    finally:
        os.close(root)
    return dict(notes=notes, skipped=skipped)


class WebServer(ThreadingHTTPServer):
    """Share one loopback port. Leave the entire upgrade request for websockets."""

    def __init__(self, address, handler):
        super().__init__(address, handler)
        self.build = WebBuild()
        self.terminal = terminal_server(self)
        self.board_url = "/board/" + secrets.token_urlsafe(24)
        self.access = secrets.token_urlsafe(32) if sys.platform.startswith("linux") else ""

    def finish_request(self, request, client_address):
        prefix = b"GET /terminal "
        if request.recv(len(prefix), socket.MSG_PEEK | socket.MSG_WAITALL) == prefix:
            self.terminal.handler(request, client_address)
        else:
            super().finish_request(request, client_address)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, data, status=200, mime="application/json", policy=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Content-Security-Policy",
            policy
            or f"default-src 'self'; connect-src 'self' {self.server.bridge['url']}; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
        )
        if self.path in WEB_FILES and status == 200:
            # Resource Timing captures the bytes actually served, even during an update.
            self.send_header("Server-Timing", f'kokoro;desc="{digest(data)}"')
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def valid(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return (
            self.headers.get("Host") == host
            and self.headers.get("Origin", "http://" + host) == "http://" + host
        )

    def do_GET(self):
        if not self.valid():
            return self.respond({}, 403)
        if self.path == "/favicon.ico":
            return self.respond(b"", 204)
        if self.path == self.server.board_url:
            path = board_file(self.server.space)
            if path:
                try:
                    return self.respond(path.read_bytes(), mime="text/html", policy=BOARD_POLICY)
                except OSError:
                    pass
            return self.respond({"error": "看板尚未发布，请稍后刷新"}, 404)
        file = WEB_FILES.get(self.path)
        if not file:
            return self.respond({}, 404)
        mime = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
        self.respond(file.read_bytes(), mime=mime[file.suffix])

    def do_POST(self):
        if (
            not self.valid()
            or self.headers.get("X-KoKoRo") != "1"
            or self.headers.get_content_type() != "application/json"
        ):
            return self.respond({}, 403)
        if self.path == "/control" and secrets.compare_digest(self.headers.get("X-Key", ""), self.server.key):
            space = self.server.space
            client = space.client
            self.respond(
                {
                    "ok": True,
                    "access": self.server.access,
                    "pid": os.getpid(),
                    "code": str(PROJECT if MODULES.name == "src" else MODULES / "kokoro"),
                    "runner": self.server.worker.is_alive(),
                    "app": client.process.pid if client and client.connected else None,
                    "terminals": sum(t.process.poll() is None for t in space.terminals.copy().values()),
                }
            )
            if self.headers.get("X-Stop") == "yes":
                self.server.stopping.set()
            return
        if (
            self.path == "/api"
            and self.server.access
            and not secrets.compare_digest(self.headers.get("X-Space-Key", ""), self.server.access)
        ):
            return self.respond({"error": "请用 kokoro web status 显示的完整地址重新打开"}, 403)
        if self.path not in ("/api", "/peer"):
            return self.respond({}, 404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 500000:
                raise ValueError("请求长度不正确")
            data = json.loads(self.rfile.read(n))
            if not isinstance(data, dict):
                raise ValueError("请求格式不正确")
        except ValueError as exc:
            return self.respond({"error": str(exc), "code": "invalid_request"}, 400)
        try:
            space = self.server.space
            if data.get("cwd", str(space.cwd)) != str(space.cwd):
                raise Conflict("端口已切换到其他工作目录，请重新打开对应 Space")
            if self.path == "/api" and data.get("action") == "web-version":
                return self.respond(dict(version=WEB_VERSION, **self.server.build.check(WEB_FILES)))
            if self.path == "/api" and data.get("action") == "preferences":
                return self.respond(preference_notes(space))
            if self.path == "/api" and data.get("action") == "history_search":
                return self.respond(search_history(space, data.get("sid"), data.get("query"), data.get("start")))
            if self.path == "/api" and data.get("action") == "state":
                reply = data.get("reply")
                if reply is not None and (type(reply) is not int or not 0 < reply < 2**53 or not data.get("sid")):
                    raise RequestError("请从最新回复打开对应会话")
                with space.state_view(
                    data.get("name"), sid=data.get("sid"), panel=data.get("panel"),
                    history_version=data.get("history_version"), reply=reply,
                ) as result:
                    try:
                        if data.get("attention") is True:
                            result["attention"] = attention_items(space, result, data)
                        elif result["approval"]:
                            approval_task(space.agent(result["selected"]), result["approval"], approval_turns(space))
                    except Conflict as exc:
                        result.update(approval=None, attention=None, attention_error=str(exc))
                    if "reply_version" in data:
                        result["replies"] = space.replies.summary(data["reply_version"])
                    if data.get("panel") == "terminals":
                        result["replay_limit"] = REPLAY_LIMIT
                        for agent in result["agents"]:
                            tty = space.terminals.get(agent["name"])
                            if tty:
                                agent.update(replay_bytes=tty.length, clipped=tty.clipped)
                    if data.get("panel") == "network":
                        # Keep outstanding work visible even after it leaves the recent window.
                        result["network"] = True
                        agents = result["agents"]
                        expanded = next((a for a in agents if not a["closed_at"]
                                         and a["sid"] == data.get("subagents")), None)
                        if expanded:
                            result["subagents"] = space.native_stars.view(space, expanded, agents)
                        # The recent peer index orders the first 40. Search pending states
                        # separately to avoid scanning the entire peer history again.
                        result["flow"] = space.rows("""
                            WITH recent AS (
                              SELECT rowid FROM messages WHERE sender!='user' AND timer_id IS NULL
                              ORDER BY rowid DESC LIMIT 40
                            )
                            SELECT id,name,sender,sender_sid,target_sid,ts,state,reply_to,return_result,
                              substr(body,1,90) AS preview,
                              EXISTS(SELECT 1 FROM messages r WHERE r.reply_to=m.id) AS answered
                            FROM messages m WHERE m.rowid IN (
                              SELECT rowid FROM recent UNION
                              SELECT rowid FROM messages INDEXED BY by_state
                              WHERE state IN ('queued','sending','running','unknown')
                                AND sender!='user' AND timer_id IS NULL
                            ) ORDER BY m.rowid DESC
                        """)
                    elif data.get("flow"):
                        result["flow"] = (
                            space.rows("""SELECT id,name,sender,ts,state,timer_id,reply_to,return_result,substr(body,1,90) AS preview
                            FROM messages ORDER BY rowid DESC LIMIT 20""")
                        )
                result["supports_web_version"] = True
                result["terminal"] = self.server.bridge
                result["board"] = self.server.board_url if board_file(space) else None
                return self.respond(state_response(space.instance, data, result, self.server.stats.latest))
            with space.lock:
                if self.path == "/peer":
                    result = space.peer(self.headers.get("X-Codex-Thread"), data)
                elif data.get("action") == "alignment":
                    result = space.alignment.handle(data)
                elif data.get("action") == "history":
                    result = history_page(space, data.get("sid"), data.get("before"), data.get("limit", 100),
                                          around=data.get("around"), after=data.get("after"))
                else:
                    key = data.get("request_id")
                    if key and (not isinstance(key, str) or len(key) > 100):
                        raise RequestError("请求 ID 无效")
                    if data.get("action") in ("review", "approval"):
                        check_attention_write(space, data)
                    result = space.action(data, key=key)
            self.respond(result)
        except RequestError as exc:
            if isinstance(exc, SessionMissing):
                status, code = 404, "session_missing"
            elif isinstance(exc, Conflict):
                status, code = 409, "conflict"
            else:
                status, code = 400, "invalid_request"
            self.respond({"error": str(exc), "code": code}, status)
        except AppServerRpcError as exc:
            traceback.print_exc()
            self.respond({"error": f"Codex 拒绝了 {exc.method} 请求（{exc.code}），详见 web.log", "code": "codex_rpc"}, 502)
        except Exception:
            traceback.print_exc()
            self.respond({"error": "后台内部错误，请查看本机 web.log", "code": "internal_error"}, 500)


def listen(port):
    try:
        return WebServer(("127.0.0.1", port if port is not None else 8770), Handler)
    except OSError as exc:
        if port is not None or exc.errno != errno.EADDRINUSE:
            raise
        return WebServer(("127.0.0.1", 0), Handler)


def serve(cwd, port, root, capture=False):
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        http = listen(port)
        with http:
            http.space = Space(cwd, http.server_port, capture=capture)
            http.stats = SystemStats(cwd)
            http.key = secrets.token_hex(32)
            http.stopping = threading.Event()
            http.timeout = 0.2
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_: http.stopping.set())

            def run():
                while not http.stopping.wait(0.12):
                    try:
                        http.space.tick()
                        try:
                            http.stats.sample()
                        except (OSError, RuntimeError):
                            http.stats.latest = None
                    except Exception as exc:
                        traceback.print_exc()
                        http.space.warning = str(exc)
                        http.stopping.wait(1)

            http.worker = worker = threading.Thread(target=run, daemon=True)
            worker.start()
            record = machine_dir(root) / "service.json"
            tmp = record.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(port=http.server_port, key=http.key)))
            tmp.replace(record)
            print(browser_url(f"http://127.0.0.1:{http.server_port}", http.access), flush=True)
            try:
                while not http.stopping.is_set():
                    http.handle_request()
            finally:
                record.unlink(missing_ok=True)
                http.stopping.set()
                http.terminal.shutdown()
                worker.join()
                http.space.close()


def browser_url(url, access):
    return url + ("/#key=" + access if access else "")
