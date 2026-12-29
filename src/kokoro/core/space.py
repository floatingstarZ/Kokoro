"""One durable queue, a shared daily Codex process and optional isolated trials."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from pathlib import Path

from kokoro.codex.capture import Capture
from kokoro.codex.client import Codex
from kokoro.core import (
    agent_tools,
    attention,
    chat,
    chat_activity,
    decision,
    delivery,
    experiment,
    heartbeat,
    long_memory,
    patrol,
    profiles,
    rework,
    team_scope,
)
from kokoro.core.alignment import Alignment
from kokoro.core.archive import Archive
from kokoro.core.history import apply_live, inherited_prefix
from kokoro.core.replies import Replies
from kokoro.core.sessions import Sessions
from kokoro.core.subagents import NativeStars
from kokoro.core.triggers import Triggers
from kokoro.errors import Conflict, RequestError, SessionMissing
from kokoro.runtime import (
    LOCAL_CODE,
    SHARED,
    WEB_VERSION,
    machine_dir,
    prepare_workspace,
    public_dir,
    uid,
)


def _goal_summary(goal):
    # Other sessions only receive this summary. Validate the stored entries
    # without requiring historical tasks to be in the recent message window.
    if not isinstance(goal, dict):
        goal = {}
    count, items = goal.get("count"), goal.get("accepted")
    if type(count) is not int or not 1 <= count <= 100:
        count = None
    paused = goal.get("paused") is True
    if count is None or not isinstance(items, list) or len(items) > count:
        return dict(count=count, done=0, paused=paused, incomplete=True)
    valid = [item for item in items if isinstance(item, dict) and all(
        isinstance(item.get(k), str) and 0 < len(item[k]) <= 500 and item[k].strip()
        for k in ("id", "title", "evidence")
    )]
    ids = Counter(item["id"] for item in valid)
    titles = Counter(item["title"] for item in valid)
    done = sum(ids[item["id"]] == titles[item["title"]] == 1 for item in valid)
    return dict(count=count, done=done, paused=paused, incomplete=done != len(items))


class Space:
    agent_limit = 20

    def __init__(self, cwd, port=0, capture=False):
        self.port = port
        self.skills = SHARED / "skills"
        self.cwd = Path(cwd).resolve(strict=True)
        root = prepare_workspace(self.cwd)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.home = machine_dir(root) / "codex"
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.project_local = self.home.parent != root
        if self.project_local:
            # Keep the native files on the same filesystem as their archive hard links.
            sessions = root / "sessions"
            if sessions.is_symlink():
                raise ValueError(f"会话目录不能是符号链接：{sessions}")
            sessions.mkdir(exist_ok=True, mode=0o700)
            index = self.home / "sessions"
            if not index.is_symlink() and not index.exists():
                index.symlink_to(sessions, target_is_directory=True)
            elif not index.is_symlink() or index.readlink() != sessions:
                raise ValueError(f"会话目录冲突：{index}")
        source = Path(os.getenv("KOKORO_NATIVE_HOME") or os.getenv("CODEX_HOME") or "~/.codex").expanduser()
        for name in ("config.toml", "auth.json", "AGENTS.md", "rules", "skills"):
            src, dst = source / name, self.home / name
            if src.exists() and not dst.exists() and not dst.is_symlink():
                if name in ("config.toml", "AGENTS.md"):
                    shutil.copyfile(src, dst)
                else:
                    dst.symlink_to(src.resolve())
        self.lock = threading.RLock()
        self.turn_finished = threading.Condition(self.lock)
        self.instance = uid()
        self._agent_cache = (None, None)
        self.database = root / "space.sqlite"
        self.db = sqlite3.connect(self.database, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS definitions(
            id TEXT PRIMARY KEY,file TEXT UNIQUE,enabled INTEGER,body TEXT);
            CREATE TABLE IF NOT EXISTS agents(name TEXT PRIMARY KEY, sid TEXT UNIQUE, thread TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS profiles(name TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS team_scope(lead TEXT PRIMARY KEY, observer TEXT);
            CREATE TABLE IF NOT EXISTS peer_keys(
                sid TEXT, request_id TEXT, signature TEXT, receipt TEXT, PRIMARY KEY(sid,request_id));
            CREATE TABLE IF NOT EXISTS reworks(
                id TEXT PRIMARY KEY, origin TEXT UNIQUE, sponsor TEXT, token TEXT, lead TEXT, team TEXT,
                quota INTEGER, used INTEGER DEFAULT 0, stopped INTEGER DEFAULT 0, UNIQUE(sponsor,token));
            CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, name TEXT, sender TEXT, body TEXT, ts REAL,
                state TEXT, turn TEXT UNIQUE, output TEXT DEFAULT '', timer_id TEXT, depth INTEGER);
            CREATE TABLE IF NOT EXISTS native_inputs(
                id TEXT PRIMARY KEY,message_id TEXT NOT NULL,item_id TEXT NOT NULL,body TEXT NOT NULL,ts REAL,
                primary_input INTEGER NOT NULL DEFAULT 0,UNIQUE(message_id,item_id));
            CREATE INDEX IF NOT EXISTS native_inputs_by_message ON native_inputs(message_id);
            CREATE INDEX IF NOT EXISTS by_agent ON messages(name,ts);
            CREATE INDEX IF NOT EXISTS by_name ON messages(name);
            CREATE INDEX IF NOT EXISTS by_state ON messages(state);
            CREATE INDEX IF NOT EXISTS by_queued ON messages(name) WHERE state='queued';
            CREATE INDEX IF NOT EXISTS by_peer_recent ON messages(timer_id)
                WHERE timer_id IS NULL AND sender!='user';
            CREATE TABLE IF NOT EXISTS timers(id TEXT PRIMARY KEY,name TEXT,sender TEXT,body TEXT,
                seconds INTEGER,remaining INTEGER,due REAL);
            CREATE TABLE IF NOT EXISTS subscriptions(
                id TEXT PRIMARY KEY,sid TEXT,kind TEXT,target TEXT,event TEXT,baseline TEXT,
                UNIQUE(sid,kind,target,event));
            CREATE INDEX IF NOT EXISTS subscriptions_by_target ON subscriptions(kind,target);
            CREATE TABLE IF NOT EXISTS heartbeats(
                sid TEXT PRIMARY KEY,id TEXT UNIQUE,seconds INTEGER,body TEXT,due REAL);
            CREATE INDEX IF NOT EXISTS heartbeat_clock ON heartbeats(due);
            CREATE INDEX IF NOT EXISTS by_active_timer ON timers(name) WHERE remaining>0;
        """)
        # Additive migration for existing Spaces. Preserve SIDs, turns and timer receipts.
        migrations = {
            "agents": dict(parent_sid="TEXT", observer_sid="TEXT", owner_sid="TEXT", decision_sid="TEXT", goal="TEXT",
                           patrol_sid="TEXT", patrol_due="REAL", naming_id="TEXT", closed_at="REAL",
                           pinned="INTEGER DEFAULT 0", worker_paused="INTEGER NOT NULL DEFAULT 0",
                           worker_model="TEXT", worker_effort="TEXT", memory="TEXT", profile="TEXT"),
            "messages": dict(retire="INTEGER", rework="TEXT", decision="TEXT", started="REAL", sender_sid="TEXT",
                             target_sid="TEXT", reply_to="TEXT", return_result="INTEGER DEFAULT 0"),
            "heartbeats": dict(expires_at="REAL"),
            "definitions": dict(baseline="TEXT", last_run="TEXT"),
        }
        for table, columns in migrations.items():
            existing = {c["name"] for c in self.db.execute(f"PRAGMA table_info({table})")}
            for column, kind in columns.items():
                if column not in existing:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self.db.executescript("""
            CREATE INDEX IF NOT EXISTS by_reply ON messages(reply_to) WHERE reply_to IS NOT NULL;
            CREATE INDEX IF NOT EXISTS by_rework ON messages(rework) WHERE rework IS NOT NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS by_decision ON messages(decision) WHERE decision IS NOT NULL;
            CREATE INDEX IF NOT EXISTS by_route ON messages(sender_sid,target_sid) WHERE sender_sid IS NOT NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS one_patrol ON agents(patrol_sid) WHERE patrol_sid IS NOT NULL;
            CREATE INDEX IF NOT EXISTS patrol_clock ON agents(patrol_due) WHERE patrol_due IS NOT NULL;
        """)
        self.scope = self.one("SELECT lead,observer FROM team_scope")
        chat.init(self.db)
        self.chat_signals = {}
        self.client = None
        self.loaded = set()
        self.experiments = {}
        self.approvals = {}
        self.terminals = {}
        self.live = {}
        self.native_stars = NativeStars()
        self.warning = ""
        self.lost()
        self.sessions = Sessions(self)
        self.alignment = Alignment(self)
        self.archive = Archive(self, public_dir(self.cwd))
        self.replies = Replies(self, root)
        self.archive.emit("space.started")
        self.triggers = Triggers(self)
        self.archive.next_sync = 0
        self.capture = Capture(self) if capture else None

    def rows(self, query, *args):
        return [dict(row) for row in self.db.execute(query, args)]

    def one(self, query, *args):
        return self.db.execute(query, args).fetchone()

    def connection(self, row, *, start=False):
        """Only daily sessions share Codex configuration and native terminals."""
        if not row["profile"]:
            if start:
                self.connect()
            return self.client
        sid = row["sid"]
        if start and sid not in self.experiments:
            self.experiments[sid] = experiment.start(self, row)
        return self.experiments.get(sid)

    def stop_experiment(self, row):
        client = self.experiments.pop(row["sid"], None)
        if client:
            self.loaded.discard(row["thread"])
            self.approvals.pop(row["name"], None)
            client.disconnect()

    def lost(self):
        for terminal in self.terminals.values():
            terminal.close()
        self.terminals.clear()
        if self.experiments:
            for row in self.rows("SELECT name,thread FROM agents WHERE profile IS NULL"):
                self.loaded.discard(row["thread"])
                self.approvals.pop(row["name"], None)
        else:
            self.loaded.clear()
            self.approvals.clear()
            self.live.clear()
        with self.db:
            self.db.execute("""UPDATE messages SET state='unknown' WHERE state IN ('sending','running')
                AND (? OR name IN (SELECT name FROM agents WHERE profile IS NULL))""", (not self.experiments,))

    def connect(self):
        if self.client and self.client.connected:
            return
        if self.client:
            self.client.disconnect()
            self.lost()
        self.client = Codex(self.cwd, self.home, self.port)
        if self.capture:
            self.client.flags = self.capture.flags
        try:
            self.client.connect()
            self.client.request("skills/extraRoots/set", {"extraRoots": [str(self.skills)]})
        except Exception:
            self.client.disconnect()
            self.client = None
            raise
        self.warning = ""

    def agent(self, name):
        row = self.one("SELECT * FROM agents WHERE name=?", name)
        if not row:
            raise RequestError("此 Space 中没有该 Agent")
        return row

    @staticmethod
    def validate_name(name):
        if not isinstance(name, str) or not re.fullmatch(r"[\w][\w.-]{0,31}", name) or name == "user":
            raise RequestError("名称用 1–32 个字母、数字、中文或 _ . -，不能是 user，首字符不能为 . 或 -")

    def by_sid(self, sid):
        row = self.one("SELECT * FROM agents WHERE sid=?", sid)
        if not row:
            raise SessionMissing("此 Space 中没有该会话")
        return row

    def thread_options(self, name, agent=None):
        row = agent if agent is not None else self.one("SELECT * FROM agents WHERE name=?", name)
        role = decision.ROLE if row and row["decision_sid"] else None
        config = {"agents.enabled": False}
        if self.scope and row and row["owner_sid"]:
            role = "你是被动实验 Worker。按负责人委托执行，只在最终答复汇报，系统会自动回传。不要设置心跳、主动联络或查阅其他会话。"
        if row and row["patrol_sid"]:
            role = patrol.ROLE
            _, goal = patrol.binding(self, row)
            config["web_search"] = "live" if goal and goal["patrol"]["search"] else "disabled"
        opts = dict(
            cwd=str(self.cwd),
            sandbox="danger-full-access",
            approvalPolicy="never",
            developerInstructions=(
                f"Your initial KoKoRo agent name is {name}.\n"
                f"Shared Space: {self.archive.root}\n"
                + (f"Project-local KoKoRo source: {LOCAL_CODE} ($KOKORO_CODE).\n" if LOCAL_CODE else "")
                + (role or (SHARED / "AGENTS.md").read_text())
                + chat.GUIDANCE
            ),
            **({"config": config} if role else {}),
        )

        if row and row["worker_model"]:
            opts["model"] = row["worker_model"]
            opts.setdefault("config", {})["model_reasoning_effort"] = row["worker_effort"]
        if row and row["memory"]:
            long_memory.configure(self, row, opts)
        return opts

    def load(self, name):
        row = self.agent(name)
        if name in self.archive.errors:
            raise RequestError(self.archive.errors[name])
        if row["closed_at"]:
            raise Conflict("会话已关闭，请先重新打开")
        client = self.connection(row, start=True)
        tid = None if profiles.transient(row) else row["thread"]
        if tid in self.loaded:
            return tid
        args = experiment.options(self, row, client) if row["profile"] else self.thread_options(name)
        if tid:
            # Keep history off the shared control socket. Each CLI reads its own
            # turns over a separate connection when attached.
            result = client.request("thread/resume", dict(threadId=tid, excludeTurns=True, **args))
            if result["thread"]["id"] != tid:
                raise RequestError("恢复的线程 ID 不匹配")
            if not result["thread"].get("name"):
                # Imported threads may lack a native name and get auto-titled on first input.
                client.request("thread/name/set", dict(threadId=tid, name=name))
        else:
            result = client.request("thread/start", args)
            tid = result["thread"]["id"]
            if not args.get("ephemeral"):
                client.request("thread/name/set", dict(threadId=tid, name=name))
            self.loaded.discard(row["thread"])
            with self.db:
                self.db.execute("UPDATE agents SET thread=? WHERE name=?", (tid, name))
        self.archive.bind(self.agent(name))
        if row["profile"]:
            client.experiment_manifest = experiment.manifest(row, args, result, client)
            experiment.replay(self, row, client)
        self.archive.emit("agent.resumed" if row["thread"] else "agent.started", name, thread_id=tid)
        self.loaded.add(tid)
        self.archive.next_sync = 0
        return tid

    def index_native(self, thread, turn):
        self.db.execute(
            """INSERT OR IGNORE INTO messages(id,name,sender,body,ts,state,turn,depth,target_sid)
            SELECT ?,name,'user','',?,'running',?,0,sid FROM agents WHERE thread=?""",
            (uid(), time.time(), turn, thread),
        )

    @staticmethod
    def native_input_owner(row):
        if (row["timer_id"] is not None or row["reply_to"] is not None or row["return_result"]
                or row["rework"] or row["decision"]):
            return False
        if row["sender"] == "user" and row["depth"] == 0 and row["sender_sid"] is None:
            # Older native_start rows have neither route SID; thread + turn + client ID
            # still prove the local terminal source for this exact UserMessage.
            return row["target_sid"] is None or row["target_sid"] == row["sid"]
        # Chat turns carry a serialized envelope. Only a later typed UserMessage with
        # an explicit client ID may be treated as a local addition to these turns.
        return row["depth"] == 1 and (row["body"] or "").startswith(("【群聊", "【私聊", "【回信", "【聊天回信"))

    def capture_native_input(self, thread, turn, item, ts=None):
        if item.get("type") != "userMessage":
            return
        body = "\n".join(i.get("text") or "[" + i.get("type", "item") + "]"
                         for i in item.get("content", []))
        with (nullcontext() if self.db.in_transaction else self.db):
            row = self.one("SELECT m.*,a.sid FROM messages m JOIN agents a ON a.name=m.name "
                           "WHERE a.thread=? AND m.turn=?", thread, turn)
            if not row:
                return
            if not row["body"]:
                self.db.execute("UPDATE messages SET body=? WHERE id=? AND body=''", (body, row["id"]))
                row = self.one("SELECT m.*,a.sid FROM messages m JOIN agents a ON a.name=m.name WHERE m.id=?", row["id"])
            item_id = item.get("id")
            client_id = item.get("client_id") or item.get("clientId")
            if (not isinstance(item_id, str) or not item_id or not isinstance(client_id, str) or not client_id
                    or not long_memory.private_input(body) or not self.native_input_owner(row)):
                return
            primary = int(body == row["body"] and not self.one(
                "SELECT 1 FROM native_inputs WHERE message_id=? AND primary_input=1", row["id"]
            ))
            self.db.execute(
                "INSERT OR IGNORE INTO native_inputs(id,message_id,item_id,body,ts,primary_input) VALUES(?,?,?,?,?,?)",
                (uid(), row["id"], item_id, body, ts or time.time(), primary),
            )

    def native_start(self, client, params):
        with self.lock:
            self.drain()
            if client is not self.client or not client.connected:
                raise RequestError("终端已断开，请重新连接")
            if not self.one("SELECT 1 FROM agents WHERE thread=? AND closed_at IS NULL AND profile IS NULL", params["threadId"]):
                raise Conflict("会话已关闭或已删除")
            if self.one("""SELECT 1 FROM agents a JOIN messages m ON m.target_sid=a.sid
                            WHERE a.thread=? AND m.timer_id='native-compact' AND m.state='sending'""", params["threadId"]):
                raise Conflict("正在启动上下文压缩，请稍后重试")
            if self.running_count() >= self.agent_limit:
                raise RequestError(f"已有 {self.agent_limit} 个 Agent 运行中。本次未发送，请稍后重试或在记录页排队。")
            result = client.request("turn/start", params)
            # Reserve the slot before the next tick receives turn/started.
            with self.db:
                self.index_native(params["threadId"], result["turn"]["id"])
            return result

    def terminal(self, sid, cols, rows):
        from kokoro.codex.native_pty import NativePTY, terminal_socket

        with self.lock:
            row = self.by_sid(sid)
            if row["profile"]:
                raise RequestError("隔离实验仅支持记录模式")
            name = row["name"]
            tid = self.load(name)
            if not self.client.terminal_server:
                self.client.terminal_server, self.client.terminal_url = terminal_socket(self.client, self.native_start)
            tty = self.terminals.get(name)
            if not tty or tty.process.poll() is not None:
                tty = self.terminals[name] = NativePTY(self.client, tid, cols, rows)
            return tty

    def running_count(self):
        # An open session or attached terminal doesn't consume a turn.
        return self.one("""SELECT count(DISTINCT name) FROM messages
            WHERE state IN ('running','sending')""")[0]

    def _agent_rows(self):
        return self.rows("""SELECT a.*,
            CASE WHEN a.memory IS NOT NULL THEN (SELECT seconds FROM heartbeats WHERE sid=a.sid) END heartbeat_seconds,
            EXISTS(SELECT 1 FROM messages WHERE id=a.naming_id AND state IN ('queued','sending','running')) naming,
            (SELECT count(*) FROM messages WHERE name=a.name AND state='queued') queued,
            (SELECT state FROM messages WHERE name=a.name ORDER BY rowid DESC LIMIT 1) last,
            (SELECT max(ts) FROM messages WHERE name=a.name) updated,
            EXISTS(SELECT 1 FROM heartbeats h WHERE h.sid=a.sid) +
            (SELECT count(*) FROM timers t JOIN definitions d ON t.id=d.id WHERE t.name=a.name AND t.remaining>0 AND d.enabled=1) timer_count
            FROM agents a ORDER BY a.pinned DESC,a.rowid""")

    def _pending(self, preview=False):
        # One indexed pass for busy agents, running slots, approvals and uncertain deliveries.
        # Read body snippets only for the open attention panel, keeping reviews in rowid order.
        return self.db.execute("""
            SELECT name,state,id,turn,target_sid,ts,coalesce(started,ts) started,
                   CASE WHEN ? AND state='unknown' THEN substr(body,1,65) END AS preview
            FROM messages INDEXED BY by_state WHERE state IN ('running','sending','unknown')
            ORDER BY state,rowid
        """, (preview,)).fetchall()

    def agents(self):
        return self._agent_status(self._agent_rows(), self._pending())

    def _agent_status(self, rows, pending):
        busy = {m["name"]: m for m in pending}
        names = {a["sid"]: a["name"] for a in rows}
        for row in rows:
            row["parent_name"] = names.get(row["parent_sid"])
            row["owner_name"] = names.get(row["owner_sid"])
            row["decision_name"] = names.get(row["decision_sid"])
            row["patrol_name"] = names.get(row["patrol_sid"])
            seconds = row.pop("heartbeat_seconds", None)
            if row.get("profile"):
                row["profile"] = json.loads(row["profile"])
            if row.get("memory"):
                profile = json.loads(row["memory"])
                row["memory"] = {k: profile[k] for k in ("count", "source", "effort")}
                row["memory"]["heartbeat"] = seconds or 0
            if row["goal"]:
                row["goal"] = _goal_summary(json.loads(row["goal"]))
            name = row["name"]
            tty = self.terminals.get(name)
            if not tty:
                row["terminal"] = "none"
            elif tty.process.poll() is not None:
                row["terminal"] = "exited"
            else:
                row["terminal"] = "attached" if tty.viewer else "background"
            active = busy.get(name)
            row["active_id"] = active["id"] if active and active["state"] == "running" else None
            row["started"] = active["started"] if row["active_id"] else None
            if row["closed_at"]:
                state = "closed"
            elif name in self.approvals:
                state = "waiting"
            elif active:
                state = active["state"]
            elif row["queued"]:
                state = "queued"
            elif row["last"] in ("failed", "interrupted"):
                state = row["last"]
            else:
                state = "idle"
            row["state"] = state
        return rows

    def schedules(self):
        return self.rows("""SELECT t.*, a.closed_at IS NOT NULL AS paused FROM timers t
                      JOIN agents a ON t.name=a.name WHERE t.remaining>0 AND t.id IN (SELECT id FROM definitions WHERE enabled=1)
                      UNION ALL SELECT h.id,a.name,a.name,h.body,h.seconds,NULL,h.due,a.closed_at IS NOT NULL
                      FROM heartbeats h JOIN agents a ON a.sid=h.sid ORDER BY paused,due""")

    def history(self, name, limit=100):
        return self._history(self.agent(name), limit)

    def _history(self, agent, limit, *, include_inputs=True):
        name = agent["name"]
        # A final can quote a private addition even when the original was public.
        # Peers only need the flag, never the text of the local addition.
        fields = "*" if include_inputs else """*, EXISTS(
            SELECT 1 FROM native_inputs WHERE message_id=messages.id AND primary_input=0
        ) OR EXISTS(SELECT 1 FROM chat_mixed WHERE message=messages.id) AS native_split"""
        rows = self.rows(f"SELECT {fields} FROM messages WHERE name=? ORDER BY rowid DESC LIMIT ?", name, limit)
        missing = max(0, limit - len(rows))
        rows.reverse()
        if self.live:
            for row in rows:
                apply_live(row, self.live)
        if include_inputs:
            rows = self.expand_native_inputs(rows)
        if missing and (base := inherited_prefix(self, agent)):
            return [dict(m, name=name) for m in base[-missing:]] + rows
        return rows

    def expand_native_inputs(self, rows):
        """Expand safely captured native user additions without duplicating a turn final."""
        ids = [row["id"] for row in rows if row.get("id") and not row.get("inherited")]
        if not ids:
            return rows
        additions = {}
        marks = ",".join("?" for _ in ids)
        for item in self.rows(f"""SELECT message_id,id,body,ts FROM native_inputs
                                  WHERE message_id IN ({marks}) AND primary_input=0 ORDER BY rowid""", *ids):
            additions.setdefault(item.pop("message_id"), []).append(item)
        expanded = []
        for raw in rows:
            row = dict(raw)
            if row.get("inherited") or not row.get("id"):
                expanded.append(row)
                continue
            inputs = additions.get(row["id"])
            if not inputs:
                expanded.append(row)
                continue
            final_output = row.get("output") or ""
            final_answer = row.get("answer")
            row["output"] = ""
            row["native_split"] = True
            row["answer"] = None
            expanded.append(row)
            for i, input_row in enumerate(inputs):
                item = dict(row)
                item.update(
                    id="native-input-" + input_row["id"],
                    body=input_row["body"],
                    ts=input_row["ts"] or row["ts"],
                    native_input=True,
                    native_final=i == len(inputs) - 1,
                    parent_message_id=row["id"],
                    record=f"input:{row['id']}:{input_row['id']}",
                    sender="user",
                    sender_sid=None,
                    depth=0,
                    timer_id=None,
                    reply_to=None,
                    return_result=0,
                    output=final_output if i == len(inputs) - 1 else "",
                    answer=final_answer if i == len(inputs) - 1 else None,
                )
                expanded.append(item)
        return expanded

    def snapshot(self, name, *, panel=None, history_version=None, reply=None):
        with self.state_view(name, panel=panel, history_version=history_version, reply=reply) as result:
            return result

    @contextmanager
    def state_view(self, name, *, sid=None, panel=None, history_version=None, reply=None, attention_request=None):
        """Keep selection, history and optional Web panels on one SQLite read snapshot."""
        with self.lock:
            # Never cache uncommitted rows or end a caller's transaction.
            own = not self.db.in_transaction
            if own:
                self.db.execute("BEGIN")
            try:
                # total_changes sees our writes, data_version sees other connections' commits.
                revision = (self.db.total_changes, self.one("PRAGMA data_version")[0]) if own else None
                if sid:
                    selected = self.by_sid(sid)
                    name = selected["name"]
                else:
                    selected = self.agent(name) if name else None
                pending = self._pending(panel == "attention")
                state = self._snapshot(name, selected, revision, panel, history_version, reply, pending)
                if attention_request is not None:
                    attention.annotate(self, state, selected, pending, attention_request)
                yield state
            finally:
                if own:
                    self.db.rollback()

    def _overview(self, pending, revision=None):
        if revision is None:
            rows = self._agent_rows()
        else:
            # Only reuse raw SQLite scalars. Each response gets its own dictionaries
            # and fresh live state, including approvals, terminals and turn deltas.
            cached, rows = self._agent_cache
            if cached != revision:
                if cached and cached[1] != revision[1]:
                    # External commits bypass Replies.add/remove.
                    self.replies.version = uid()
                rows = self._agent_rows()
                self._agent_cache = revision, rows
            rows = [row.copy() for row in rows]
        running = {m["name"] for m in pending if m["name"] is not None and m["state"] in ("running", "sending")}
        return dict(
            agents=self._agent_status(rows, pending),
            timers=self.schedules(),
            agent_limit=self.agent_limit,
            running_count=len(running),
            shared=str(self.archive.root),
            supports_workers=True,
            supports_heartbeat=True,
            supports_team_scope=True,
            supports_decisions=True,
            supports_memory=True,
            supports_profiles=not self.scope,
            supports_patrol=True,
        )

    def _snapshot(self, name, selected, revision, panel, history_version, reply, pending):
        overview = self._overview(pending, revision)
        if not self.scope:
            overview["profiles"] = profiles.catalog(self)
            overview["profile_schema"] = profiles.schema(self)
        agents = overview["agents"]
        # Native prefixes can outlive an intermediate agent and its parent SID link.
        for agent in agents:
            base = self.archive.inherited.get(agent["thread"])
            agent["fork_root"] = base[0]["source_thread"] if base else agent["thread"]
        # Running turns also receive in-memory deltas between SQLite writes.
        version = None
        messages = []
        if name:
            if revision and not any(m["name"] == name and m["state"] == "running" for m in pending):
                version = f"{self.instance}:{revision[0]}:{revision[1]}:{name}:{reply}"
            messages = None if version and version == history_version else self._history(selected, 100)
            if reply and messages is not None:
                self.replies.locate(name, reply, messages)
        return dict(
            cwd=str(self.cwd),
            **overview,
            selected=name,
            goal=json.loads(selected["goal"] or "null") if selected else None,
            history_version=version,
            messages=messages,
            approval=self.approvals.get(name),
            session_actions=True,
            web_version=WEB_VERSION,
            supports_compare=True,
            alignment=True,
            rule_editor=True,
            triggers=self.triggers.last,
            capture=bool(self.capture),
            activity={
                name: {k: state.get(k) for k in ("model", "usage", "statistics", "usage_groups")}
                for name, state in self.archive.last.items()
            } if panel in (None, "members") else {},
            events=list(reversed(self.archive.recent)) if panel in (None, "events") else [],
            warning=self.warning or " · ".join(f"{k} {v}" for k, v in self.archive.errors.items()),
        )

    def brief(self, row, agent=None):
        # Do not relay partial output or intermediate tool commentary to another agent.
        turn_id = row["turn"]
        log = self.archive.rollouts.get((agent or self.agent(row["name"]))["thread"])
        turn = log.conversation.turns.get(turn_id) if log else None
        if (row.get("native_split") and not row.get("native_input")) or (
            row.get("native_input") and not row.get("native_final")
        ):
            row["output"] = ""
        elif row["state"] == "running":
            row["output"] = ""
        elif turn and turn["status"] == "completed":
            row["output"] = turn["final"] or turn["legacy_final"] or ""
        row.pop("activity", None)
        return row

    def team(self, sid, selected, detail):
        # Include the whole reply chain even when just one end is recent or active.
        # UNION (not ALL) also bounds cycles in imported data.
        members = self.rows("""
            WITH RECURSIVE team(sid) AS (
                SELECT sid FROM agents WHERE sid=? AND closed_at IS NULL
                UNION SELECT a.sid FROM agents a JOIN team t ON a.owner_sid=t.sid OR a.patrol_sid=t.sid
                    WHERE a.closed_at IS NULL
            )
            SELECT sid,name,owner_sid,patrol_sid FROM agents WHERE sid IN team ORDER BY rowid
        """, sid)
        if not members:
            return dict(members=[], messages=[])
        ids = json.dumps([a["sid"] for a in members])
        messages = self.rows("""
            WITH RECURSIVE team AS (SELECT value FROM json_each(?)),
            recent AS (
                SELECT id FROM messages WHERE sender_sid IS NOT NULL AND sender_sid IN team AND target_sid IN team
                ORDER BY rowid DESC LIMIT 40
            ),
            family(id) AS (
                SELECT id FROM recent
                UNION SELECT id FROM messages WHERE state IN ('queued','sending','running','unknown')
                    AND sender_sid IN team AND target_sid IN team
                UNION SELECT id FROM messages WHERE id=? AND sender_sid IN team AND target_sid IN team
                UNION SELECT m.reply_to FROM messages m JOIN family f ON m.id=f.id
                    WHERE m.reply_to IS NOT NULL
                UNION SELECT m.id FROM messages m JOIN family f ON m.reply_to=f.id
            )
            SELECT id,sender_sid,target_sid,state,return_result,reply_to,turn IS NOT NULL AS started,
                substr(body,1,90) AS preview
            FROM messages WHERE id IN family AND sender_sid IN team AND target_sid IN team
            ORDER BY rowid DESC
        """, ids, selected)
        result = dict(members=members, messages=messages)
        if detail and any(m["id"] == selected for m in messages):
            row = self.brief(dict(self.one("SELECT * FROM messages WHERE id=?", selected)))
            result["detail"] = dict(id=selected, body=row["body"], output=row["output"])
        return result

    def action(self, data, sender="user", depth=0, key=None, reply_to=None):
        op, name = data.get("action"), data.get("name")
        if isinstance(op, str) and op.startswith("chat-"):
            return chat.handle(self, data, sender)
        if op == "list":
            overview = self._overview(self._pending())
            if sender != "user":
                for entry in overview["agents"]:
                    if entry["profile"]:
                        entry["profile"] = {"name": entry["profile"]["name"]}
            return dict(overview, self=sender, supports_return_result=True, supports_team=True)
        if op == "tutorial" and sender == "user":
            # The Web handler holds the Space lock through both the check and creation.
            if self.scope or self.one("SELECT 1 FROM agents LIMIT 1"):
                return {"tutorial": "skipped"}
            self.sessions.create(profiles.TUTORIAL["name"], profile=profiles.TUTORIAL)
            return {"tutorial": "created"}
        if op == "team-scope" and sender == "user":
            return team_scope.enable(self, data)
        if op == "team" and sender == "user":
            return self.team(data.get("sid"), data.get("selected"), data.get("detail"))
        if op in ("goal-pause", "goal-resume") and sender == "user":
            return decision.toggle(self, self.by_sid(data.get("sid")), op == "goal-pause")
        if op == "goal-check" and sender == "user":
            lead = self.by_sid(data.get("sid"))
            watcher = self.one("SELECT * FROM agents WHERE patrol_sid=?", lead["sid"])
            if not watcher:
                raise Conflict("未找到对应的巡检 Agent")
            return patrol.check(self, watcher, time.time(), manual=True)
        if op == "decision":
            source = self.by_sid(data.get("sid")) if sender == "user" else self.agent(sender)
            if source["profile"]:
                raise RequestError("实验配置不支持决策分身，请新建实验")
            if source["closed_at"]:
                raise RequestError("请先重新打开主 Agent")
            if name is not None and not isinstance(name, str):
                raise RequestError("分身名称应为文本")
            if sender != "user" and not name:
                raise RequestError("请为决策分身命名")
            if key:
                prior = self.one("SELECT target_sid FROM messages WHERE id=?", key)
                if prior:
                    child = self.by_sid(prior["target_sid"])
                    if child["decision_sid"] != source["sid"] or name and child["name"] != name:
                        raise Conflict("请求 ID 已被使用")
                    return dict(child)
            return self.sessions.create(
                name or decision.available_name(self, source["name"]), source=source,
                auto_name=not name, request_id=key, goal=decision.goal_spec(data.get("goal")),
            )
        if op == "worker":
            if data.get("memory") is not None:
                raise RequestError("Worker 不支持独立长期记忆")
            owner = self.by_sid(data.get("owner_sid")) if sender == "user" else self.agent(sender)
            if owner["closed_at"]:
                raise RequestError("请先重新打开负责该 Worker 的会话")
            profile = profiles.resolve(self, data, sender)
            return self.sessions.create(name, owner_sid=owner["sid"], profile=profile,
                                        save_profile=data.get("save_profile", False))
        if op == "release":
            worker = self.by_sid(data.get("sid")) if sender == "user" else self.agent(name)
            if worker["name"] != name or not worker["owner_sid"]:
                raise Conflict("Worker 已变化，请重新选择")
            if sender != "user" and worker["owner_sid"] != self.agent(sender)["sid"]:
                raise RequestError("只能解除自己的 Worker")
            with self.db:
                rework.revoke(self, worker["sid"])
                self.sessions.reset_worker(worker["sid"])
                self.db.execute("UPDATE agents SET owner_sid=NULL, observer_sid=NULL WHERE sid=?", (worker["sid"],))
                released = self.agent(name)
                self.archive.bind(released)
            self.archive.emit("worker.released", name)
            return dict(released)
        if sender == "user" and op in ("pin", "close", "reopen"):
            return self.sessions.manage(data)
        if sender == "user" and op == "compare_forks":
            return self.archive.compare(self.by_sid(data["sid"]), self.by_sid(data["other_sid"]))
        if sender == "user" and op in ("fork_points", "fork", "delete"):
            source = self.by_sid(data["sid"])
            if op == "fork_points":
                return self.sessions.fork_points(source["name"])
            if source["name"] != name:
                raise Conflict("会话名称已变化，请重新选择")
            if op == "fork":
                return self.sessions.fork(source, data.get("new_name"), data.get("last_turn_id"))
            return self.sessions.delete(source, direct=data.get("direct") is True, active_id=data.get("id"))
        if op == "incarnate":
            if sender != "user" or self.scope:
                raise RequestError("仅主人可创建记忆分身")
            source = self.by_sid(data.get("sid"))
            if source["name"] != name:
                raise Conflict("会话名称已变化，请重新选择")
            return self.sessions.incarnate(source, data.get("new_name"))
        if op == "rename" and sender == "user":
            row = self.by_sid(data.get("sid"))
            if row["name"] != name:
                raise Conflict("名称已更新，请重新打开重命名窗口")
            return self.sessions.rename(row["sid"], data.get("new_name"))
        target = self.by_sid(data["sid"]) if sender == "user" and data.get("sid") else None
        if target:
            name = target["name"]
        if op == "read":
            target = target or self.agent(name)
            # Local additions have independent IDs, so filtering chat-* after
            # expansion would expose them in a peer's view of a private turn.
            rows = self._history(target, max(1, min(100, int(data.get("limit", 5)))), include_inputs=sender == "user")
            # Peer transcript access must not expose another member's private inbox.
            return [self.brief(row, target) for row in rows
                    if sender == "user" or not str(row.get("id")).startswith("chat-")]
        if op == "status" and sender == "user" and data.get("final_only") is True:
            if target is None:
                raise RequestError("请指定会话 SID")
            if data.get("id") is None:
                agent = next(a for a in self.agents() if a["sid"] == target["sid"])
                return dict(target_sid=agent["sid"], state=agent["state"], queued=agent["queued"])
            # The transcript may contain commentary, deltas or errors. Only a
            # matching entry in the final-answer index authorizes using output.
            msg = self.one("""
                SELECT m.id,m.target_sid,m.state,
                    CASE WHEN m.state='completed' AND r.seq IS NOT NULL
                         THEN coalesce(r.answer,m.output) END AS answer
                FROM messages m LEFT JOIN replies r ON r.message=m.id
                WHERE m.id=? AND m.target_sid=? AND m.name=? AND m.sender='user'
                  AND m.depth=0 AND m.timer_id IS NULL
            """, data["id"], target["sid"], target["name"])
            if not msg:
                raise RequestError("未找到该会话的用户任务")
            return dict(msg)
        if op == "status":
            msg = self.one("SELECT * FROM messages WHERE id=?", data.get("id"))
            if not msg or (sender != "user" and msg["id"].startswith("chat-")):
                raise RequestError("找不到消息，请核对当前 Space 和消息 ID")
            if sender != "user" and self.one(
                "SELECT 1 FROM native_inputs WHERE message_id=? AND primary_input=0 UNION ALL SELECT 1 FROM chat_mixed WHERE message=?", msg["id"], msg["id"]
            ):
                msg = dict(msg, native_split=True)
            row = self.brief(dict(msg))
            row["replies"] = [
                r["id"]
                for r in self.rows("SELECT id FROM messages WHERE reply_to=? ORDER BY rowid", msg["id"])
            ]
            return row
        if sender == "user" and op in ("rule", "toggle"):
            return self.triggers.change(data)
        if op == "create":
            memory = None
            if data.get("memory") is not None:
                if sender != "user" or self.scope:
                    raise RequestError("仅主人可创建有记忆的独立 Agent")
                memory = long_memory.settings(self, data["memory"])
            profile = profiles.resolve(self, data, sender, memory)
            return self.sessions.create(name, memory=memory, profile=profile, save_profile=data.get("save_profile", False))
        if op == "cancel":
            tid = data.get("timer_id")
            if isinstance(tid, str) and tid.startswith("heartbeat-"):
                row = self.one("SELECT sid FROM heartbeats WHERE id=?", tid)
                if not row or sender != "user":
                    raise RequestError("心跳已变更，或请使用 heartbeat --off 停止自己的心跳")
                with self.db:
                    heartbeat.stop(self, row["sid"])
                return dict(cancelled=tid)
            if not self.one("SELECT 1 FROM timers WHERE id=?", tid):
                raise RequestError("找不到定时器")
            with self.db:
                self.triggers.cancel(tid)
                self.db.execute("UPDATE timers SET remaining=0 WHERE id=?", (tid,))
                self.db.execute(
                    "UPDATE messages SET state='cancelled' WHERE state='queued' AND timer_id=?", (tid,)
                )
            self.archive.emit("trigger.cancelled", sender, trigger=tid)
            self.triggers.status()
            return dict(cancelled=tid)
        target = target or self.agent(name)
        if op == "send" and data.get("worker") and target["owner_sid"] != self.agent(sender)["sid"]:
            raise RequestError("该会话不是你的 Worker，请用 workers 核对")
        if op in ("send", "timer"):
            text = data.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 50000:
                raise RequestError("请输入 1–50000 个字符")
            if sender != "user" and op == "send" and name == sender:
                raise RequestError("不允许直接给自己投递消息")
            auto = data.get("return_result", False)
            if type(auto) is not bool or (auto and (sender == "user" or op != "send" or reply_to)):
                raise RequestError("仅普通 Agent 委托可请求回传结果")
            key = key or uid()
            token = data.get("request_id") if sender != "user" else None
            with self.db:
                if token is not None:
                    if not isinstance(token, str) or not token.strip() or len(token) > 100:
                        raise RequestError("重试标识应为 1–100 个字符")
                    sid = self.agent(sender)["sid"]
                    args = [op, target["sid"], text, reply_to]
                    if auto:
                        args.append("return_result")
                    if op == "timer":
                        args.extend((data.get("seconds"), data.get("count")))
                    signature = hashlib.sha256(json.dumps(args).encode()).hexdigest()
                    prior = self.one("SELECT * FROM peer_keys WHERE sid=? AND request_id=?", sid, token)
                    if prior:
                        if prior["signature"] != signature:
                            raise Conflict("同一重试标识对应的请求已变化")
                        receipt = prior["receipt"]
                        if op == "timer":
                            return dict(timer_id=receipt)
                        return dict(
                            id=receipt,
                            state=self.one("SELECT state FROM messages WHERE id=?", receipt)["state"],
                        )
                    self.db.execute("INSERT INTO peer_keys VALUES(?,?,?,?)", (sid, token, signature, key))
                if target["closed_at"]:
                    raise Conflict("目标会话已关闭，请先重新打开")
                if op == "timer":
                    seconds, count = data.get("seconds"), data.get("count")
                    if (
                        type(seconds) is not int
                        or type(count) is not int
                        or not (1 <= seconds <= 31536000 and 1 <= count <= 1000)
                    ):
                        raise RequestError("间隔至少 1 秒，次数为 1–1000 的整数")
                    created = self.db.execute(
                        "INSERT OR IGNORE INTO timers VALUES(?,?,?,?,?,?,?)",
                        (key, name, sender, text, seconds, count, time.time() + seconds),
                    )
                    if created.rowcount:
                        self.triggers.publish(key, name, text, seconds, count)
                else:
                    self.enqueue(key, name, sender, text, None, depth, reply_to, auto)
            if op == "timer":
                self.triggers.status()
                return dict(timer_id=key)
            return dict(id=key, state=self.one("SELECT state FROM messages WHERE id=?", key)["state"])
        if sender != "user":
            raise RequestError("未知的 Agent 操作")
        if op == "approval":
            approval = self.approvals.get(name)
            if not approval or approval["token"] != data.get("token"):
                raise Conflict("审批已失效")
            attention.approval_task(target, approval, attention.approval_turns(self))
            self.connection(target).answer(
                approval["id"], {"decision": "accept" if data.get("allow") is True else "decline"}
            )
            self.approvals.pop(name)
        elif op == "interrupt":
            msg = self.one("SELECT turn FROM messages WHERE name=? AND id=? AND state='running'", name, data["id"])
            if not msg:
                raise Conflict("任务已结束")
            self.connection(target).request("turn/interrupt", dict(threadId=target["thread"], turnId=msg["turn"]))
        elif op == "drop":
            with self.db:
                self.db.execute(
                    "UPDATE messages SET state='cancelled' WHERE name=? AND id=? AND state='queued'",
                    (name, data["id"]),
                )
        elif op == "review":
            row = self.one("SELECT target_sid FROM messages WHERE name=? AND id=? AND state='unknown'",
                           name, data["id"])
            if not row:
                return {}  # Already resolved, including retries from older clients.
            attention.check_review(target, row)
            if "expected_closed_at" in data and (not data.get("sid") or data.get("name") != name
                                                  or data["expected_closed_at"] != target["closed_at"]):
                raise Conflict("会话名称或开闭状态已变化，请重新核实后再确认")
            with self.db:
                self.db.execute(
                    "UPDATE messages SET state='unconfirmed' WHERE name=? AND id=? AND state='unknown'",
                    (name, data["id"]),
                )
        else:
            raise RequestError("未知操作")
        return {}

    def enqueue(
        self, key, name, sender, text, timer, depth, reply_to=None, auto=False, *, rework=None, decision=None
    ):
        inserted = self.db.execute(
            """INSERT INTO messages(id,name,sender,body,ts,state,timer_id,depth,reply_to,
                return_result,rework,decision,sender_sid,target_sid)
            VALUES(?,?,?,?,?,'queued',?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
            (
                key, name, sender, text, time.time(), timer, depth, reply_to, auto, rework, decision,
                self.agent(sender)["sid"] if timer is None and sender != "user" else None,
                self.agent(name)["sid"],
            ),
        )
        if inserted.rowcount:
            self.archive.emit(
                "message.queued", name, sender=sender, message_id=key, trigger=timer, reply_to=reply_to
            )
        old = self.one("SELECT name,sender,body FROM messages WHERE id=?", key)
        if tuple(old) != (name, sender, text):
            raise Conflict("请求 ID 已被使用")

    def peer(self, thread_id, data):
        # Resolve identity at delivery time, even after a rename or a native CLI turn.
        self.drain()
        active = self.one(
            """SELECT m.name,m.depth,m.sender,m.id,m.timer_id,m.rework,m.reply_to,a.sid
               FROM messages m JOIN agents a ON m.name=a.name
               WHERE a.thread=? AND a.closed_at IS NULL AND m.state='running'""",
            thread_id,
        )
        if not active:
            raise RequestError("当前 Space 中没有对应的运行中会话")
        if active["id"].startswith(chat_activity.PREFIX):
            return chat_activity.listener(self, active, data)
        reply_to = None
        op = data.get("action")
        if op == "timer" and (active["sender"] != "user" or active["timer_id"]):
            raise RequestError("转发或定时任务不能创建定时器")
        twin = self.agent(active["name"])
        if (str(op).startswith("chat-") or op == "group-manage") and not profiles.enabled(twin, "chat"):
            raise RequestError("该实验未启用聊天")
        if self.scope:
            result = team_scope.peer(self, twin, data)
            if result is not None:
                return result
        if twin["patrol_sid"] and op not in ("list", "read", "status"):
            raise RequestError("巡检报告由后台转交，派工和验收由决策分身负责")
        if op in agent_tools.ACTIONS:
            if active["rework"] or twin["decision_sid"] and op not in agent_tools.TEAM:
                raise RequestError("此操作超出当前角色的范围")
            if data.get("room") == "@here":
                data = dict(data, room=chat.current_room(self, active))
            return agent_tools.handle(self, twin, data)
        if op in ("heartbeat", "retire"):
            if active["rework"] or twin["goal"]:
                raise RequestError("返工或 Goal 请使用原有调度")
            return heartbeat.configure(self, active, data)
        if op in ("chat-create", "chat-inbox", "chat-dm", "chat-send", "chat-reply",
                  "chat-focus", "chat-topic", "chat-caught", "chat-done"):
            if active["rework"]:
                raise RequestError("返工期间请使用原委托通道")
            if data.get("room") == "@here":
                data = dict(data, room=chat.current_room(self, active))
            return self.action(data, sender=active["name"])
        if twin["decision_sid"]:
            if twin["goal"] and op == "rework-send":
                raise RequestError("Goal 派工请使用 send")
            if op == "goal-accept":
                return decision.accept(self, twin, active, data)
            if op == "send":
                data = dict(data, worker=True)
                if twin["goal"]:
                    goal = json.loads(twin["goal"])
                    if goal["paused"] or len(goal["accepted"]) >= goal["count"]:
                        raise RequestError("Goal 已暂停或已达成")
                    if not (active["sender"] == "user" and not active["timer_id"]
                            or decision.worker_result(self, active) or patrol.verified(self, active)):
                        raise RequestError("仅用户目标、直属 Worker 完成回信或本目标巡检报告可推进 Goal")
                    data["return_result"] = True
            elif op not in ("list", "worker", "release", "status", "rework-send", "rework-status", "rework-stop"):
                raise RequestError("决策分身只通过自己的 Worker 执行任务")
        if op in ("rework-start", "rework-send", "rework-status", "rework-stop"):
            return rework.handle(self, active, data)
        if active["rework"] and op in ("send", "reply", "timer"):
            raise RequestError("返工轮次只允许负责人用 rework-send 派工，Worker 由 Runner 自动回传")
        if op == "reply":
            if active["sender"] == "user" or active["timer_id"]:
                raise RequestError("只有收到 Agent 直接消息的当前轮可以回信")
            reply_to = active["id"]
            data = dict(data, action="send", name=active["sender"])
        elif op in ("read", "timer", "send") and data.get("name") == "@me":
            data = dict(data, name=active["name"])
        return self.action(data, sender=active["name"], depth=active["depth"] + 1, reply_to=reply_to)

    def drain(self):
        for sid, client in list(self.experiments.items()):
            client.drain()
            while not client.events.empty():
                delivery.handle_event(self, client.events.get_nowait(), client)
            if not self.one("SELECT 1 FROM messages WHERE target_sid=? AND state IN ('running','sending')", sid):
                self.stop_experiment(self.by_sid(sid))
            elif not client.connected:
                row = self.by_sid(sid)
                self.stop_experiment(row)
                with self.db:
                    self.db.execute(
                        "UPDATE messages SET state='unknown' WHERE target_sid=? AND state IN ('running','sending')",
                        (sid,),
                    )
                self.archive.emit("agent.crashed", row["name"])
        if self.client:
            self.client.drain()
            while not self.client.events.empty():
                delivery.handle_event(self, self.client.events.get_nowait())
            if not self.client.connected:
                self.client.disconnect()
                self.client = None
                affected = [a for a in self.agents() if not a["profile"] and not a["closed_at"] and a["thread"] in self.loaded]
                self.lost()
                for agent in affected:
                    self.triggers.pending.append(("agent.crashed", agent["name"], None))
                    self.archive.emit("agent.crashed", agent["name"])
                self.archive.emit("app_server.disconnected")
                self.warning = "App Server 已断开。下次投递会重启，未确认的任务不会重发。"

    def tick(self):
        with self.lock:
            self.drain()
            # A missing start event must not permanently reserve a running slot.
            if self.one("SELECT 1 FROM messages WHERE state='sending'"):
                with self.db:
                    self.db.execute("""UPDATE messages SET state='unknown', output='未收到压缩开始事件，请核对'
                                       WHERE state='sending' AND timer_id='native-compact' AND started<?""",
                                    (time.time() - 30,))
            self.triggers.poll()
            self.triggers.fire()
            delivery.timers(self)
            chat_activity.push(self)
            slots = max(0, self.agent_limit - self.running_count())
            for m in self.rows("""SELECT * FROM messages m WHERE state='queued'
                  AND EXISTS (SELECT 1 FROM agents a WHERE a.name=m.name AND a.closed_at IS NULL AND NOT a.worker_paused)
                  AND NOT EXISTS (SELECT 1 FROM messages b WHERE b.name=m.name AND b.state IN ('running','unknown','sending'))
                  AND rowid=(SELECT min(rowid) FROM messages q WHERE q.name=m.name AND q.state='queued')
                  ORDER BY m.rowid LIMIT ?""", slots):
                delivery.dispatch(self, m)
            for m in chat_activity.ready(self):
                delivery.dispatch(self, m)
            self.archive.sync()

    def close(self):
        with self.lock:
            for sid in list(self.experiments):
                self.stop_experiment(self.by_sid(sid))
            self.lost()
            if self.client:
                self.client.disconnect()
            self.archive.sync(force=True)
            self.triggers.status()
            self.archive.emit("space.stopped")
            self.alignment.closed = True
            self.db.close()
        if self.capture:
            self.capture.close()
