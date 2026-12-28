"""A portable Agent is an ordinary folder. The native session index is local."""

import filecmp
import json
import os
import re
import tempfile
import time
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path

from kokoro.codex.session_export import Conversation
from kokoro.core import decision as twins
from kokoro.core import profiles
from kokoro.errors import RequestError


def stamp(seconds=None):
    return datetime.fromtimestamp(time.time() if seconds is None else seconds, timezone.utc).isoformat()


def write(path, text):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf8") as f:
        temp = Path(f.name)
        f.write(text)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def append(path, value):
    if path.is_symlink():
        raise RequestError(f"拒绝写入符号链接 {path.name}")
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps(value, ensure_ascii=False) + "\n")


def folder(path):
    if path.is_symlink():
        raise RequestError(f"目录不能是符号链接 {path.name}")
    path.mkdir(exist_ok=True, mode=0o700, parents=True)
    return path


class Rollout:
    """Only parse new bytes after a turn. Never put CLI output or reasoning into the short view."""

    def __init__(self):
        self.position = 0
        self.conversation = Conversation()
        self.meta = {}
        self.stats = {}
        self.requests = 0
        self.usage_groups = {}

    def record_usage(self, p, tid):
        # A fork can contain its parent's requests. Price only this thread's own work.
        if p.get("thread_id") and p["thread_id"] != tid:
            self.stats.setdefault("usage_groups", [])
            return
        usage = p.get("usage") or {}
        if not isinstance(usage, dict) or not all(k in usage for k in ("input_tokens", "output_tokens")):
            return
        keys = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens")
        if any(type(usage.get(k, 0)) is not int or usage.get(k, 0) < 0 for k in keys):
            return
        model = p.get("model") if isinstance(p.get("model"), str) else ""
        # Long pricing applies to the entire request, never the running session total.
        long = usage["input_tokens"] > 272_000
        group = self.usage_groups.setdefault((model, long), dict(model=model, long=long))
        for k in keys:
            group[k] = group.get(k, 0) + usage.get(k, 0)

    def read(self, path, tid, end=None):
        if path.stat().st_size < self.position:
            self.__init__()
        with path.open("rb") as f:
            f.seek(self.position)
            while (end is None or f.tell() < end) and (line := f.readline()):
                if not line.endswith(b"\n"):
                    break
                d = json.loads(line)
                p = d.get("payload") or {}
                if d["type"] == "session_meta":
                    if p.get("id") != tid:
                        raise RequestError("rollout 与 thread ID 不匹配")
                    self.meta = p
                elif d["type"] == "turn_context":
                    self.stats.update(
                        model=p.get("model"),
                        reasoning_effort=p.get("effort"),
                        permission=(p.get("sandbox_policy") or {}).get("type"),
                    )
                elif d["type"] == "token_usage_record":
                    self.requests += 1
                    self.record_usage(p, tid)
                elif d["type"] == "event_msg" and p.get("type") == "token_count" and p.get("info"):
                    info = p["info"]
                    self.stats.update(
                        usage=info.get("total_token_usage"),
                        context=dict(
                            used_tokens=(info.get("last_token_usage") or {}).get("total_tokens"),
                            window=info.get("model_context_window"),
                        ),
                    )
                self.conversation.feed(d)
                if d["type"] == "event_msg" and p.get("type") == "task_complete":
                    turn = self.conversation.turns.get(p.get("turn_id"))
                    if turn and p.get("thread_id", tid) == tid:
                        turn["end_sequence"] = self.conversation.sequence
                        turn["completed_text"] = p.get("last_agent_message") or p.get("last_assistant_message")
                self.position = f.tell()
        self.stats["model_requests"] = self.requests or None
        if self.usage_groups:
            self.stats["usage_groups"] = [dict(g) for g in self.usage_groups.values()]
        turns = self.conversation.turns.values()
        self.stats["statistics"] = dict(
            turns=len(turns),
            errors=sum(t["status"] == "failed" for t in turns),
            interruptions=sum(t["status"] == "interrupted" for t in turns),
        )

    def rows(self):
        for row in self.conversation.result()["exchanges"]:
            msg = row["user"]
            match = re.match(r"^\[KoKoRo peer: ([\w.-]+)\]\n", msg)
            yield {
                "time": row["user_timestamp"],
                "from": match[1] if match else "user",
                "user": msg[match.end() :] if match else msg,
                "item_id": row.get("item_id"),
                "client_id": row.get("client_id"),
                "assistant": row["assistant"],
                "turn_id": row["turn_id"],
                "status": row["status"],
            }


class Archive:
    def __init__(self, space, root):
        self.s = space
        self.root = folder(root)
        self.agents = folder(root / "agents")
        self.events = folder(root / "events")
        folder(root / "workspace")
        self.recent = deque(maxlen=50)
        self.rollouts = {}
        self.native_recovered = {}
        self.inherited = {}
        self.paths = {}
        self.errors = {}
        self.last = {}
        self.next_sync = 0
        logs = sorted(self.events.glob("*.jsonl"))
        if logs:
            with logs[-1].open("rb") as f:
                f.seek(max(0, logs[-1].stat().st_size - 65536))
                for line in f:
                    try:
                        event = json.loads(line)
                        if isinstance(event, dict) and "type" in event:
                            self.recent.append(event)
                    except ValueError:
                        continue
        self.scan()

    def emit(self, event, name=None, **fields):
        row = dict(time=stamp(), type=event, agent=name, **fields)
        self.recent.append(row)
        try:
            append(self.events / (row["time"][:10] + ".jsonl"), row)
        except (ValueError, OSError) as exc:
            self.s.warning = str(exc)

    def scan(self):
        # Existing bindings take precedence. Never overwrite an unrelated folder or thread.
        # bind needs the full stored Goal JSON, not the progress summary from agents().
        for a in self.s.rows("SELECT * FROM agents ORDER BY pinned DESC, rowid"):
            try:
                self.bind(a)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                self.errors[a["name"]] = str(exc)
        imported = []
        for path in self.agents.iterdir():
            if (
                path.name.startswith(".")
                or not path.is_dir()
                or self.s.one("SELECT 1 FROM agents WHERE name=?", path.name)
            ):
                continue
            name = path.name
            try:
                self.s.validate_name(name)
                folder(path)
                m = json.loads((path / "manifest.json").read_text())
                if m["name"] != name or m["version"] != 1 or not re.fullmatch("[a-f0-9]{32}", m["sid"]):
                    raise RequestError("清单中的名称、版本或 SID 无效")
                if m.get("parent_sid") is not None and not re.fullmatch("[a-f0-9]{32}", m["parent_sid"]):
                    raise RequestError("分叉来源 SID 无效")
                if m.get("profile") is not None:
                    raise RequestError("实验会话须随原 Space 恢复，不可单独导入日常环境")
                owner = m.get("owner_sid")
                if owner is not None and (
                    not re.fullmatch("[a-f0-9]{32}", owner) or owner == m["sid"] or m.get("parent_sid")
                ):
                    raise RequestError("Worker 归属无效")
                decision = m.get("decision_sid")
                if decision is not None and (
                    not re.fullmatch("[a-f0-9]{32}", decision) or decision == m["sid"]
                    or owner or m.get("parent_sid")
                ):
                    raise RequestError("决策分身来源无效")
                patrol_sid = m.get("patrol_sid")
                if patrol_sid is not None and (
                    not isinstance(patrol_sid, str) or not re.fullmatch("[a-f0-9]{32}", patrol_sid) or patrol_sid == m["sid"]
                    or owner or decision or m.get("parent_sid")
                    or self.s.one("SELECT 1 FROM agents WHERE patrol_sid=?", patrol_sid)
                ):
                    raise RequestError("巡检归属无效")
                goal = twins.goal_spec(m.get("goal"), importing=True)
                if goal and not decision:
                    raise RequestError("Goal 缺少主 Agent")
                tid = m["thread_id"]
                if tid is not None and not isinstance(tid, str):
                    raise RequestError("无效 thread ID")
                if self.s.one("SELECT 1 FROM agents WHERE sid=? OR thread=?", m["sid"], tid):
                    raise RequestError("SID 或 thread 已存在")
                if tid is not None:
                    self.link(name, tid, m["session"], importing=True)
                with self.s.db:
                    self.s.db.execute(
                        "INSERT INTO agents(name,sid,thread,parent_sid,owner_sid,decision_sid,patrol_sid,goal) VALUES(?,?,?,?,?,?,?,?)",
                        (name, m["sid"], tid, m.get("parent_sid"), owner, decision, patrol_sid,
                         json.dumps(goal, ensure_ascii=False) if goal else None)
                    )
                    if tid:
                        for r in self.rollouts[tid].rows():
                            ts = datetime.fromisoformat(r["time"]).timestamp() if r["time"] else time.time()
                            status = "unknown" if r["status"] == "running" else r["status"]
                            self.s.db.execute(
                                """INSERT INTO messages(id,name,sender,body,ts,state,turn,output,depth)
                            VALUES(?,?,?,?,?,?,?,?,0) ON CONFLICT(turn) DO NOTHING""",
                                (
                                    os.urandom(16).hex(),
                                    name,
                                    r["from"],
                                    r["user"],
                                    ts,
                                    status,
                                    r["turn_id"],
                                    r["assistant"] or "",
                                ),
                            )
                imported.append(name)
            except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
                self.errors[name] = str(exc)
        # A child directory may precede its source. Link all native logs first.
        for name in imported:
            try:
                self.bind(dict(self.s.agent(name)))
                self.emit("agent.imported", name)
            except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
                self.errors[name] = str(exc)
        self.sync(force=True)

    def link(self, name, tid, filename, importing=False, private=None):
        if not re.fullmatch(r"[a-f0-9-]{36}", tid):
            raise RequestError("无效 thread ID")
        match = re.fullmatch(r"rollout-(\d{4})-(\d\d)-(\d\d)T[0-9-]+-" + tid + r"\.jsonl", filename)
        if not match:
            raise RequestError("请保留 Codex 原生 rollout 文件名")
        private = private or self.s.home / "sessions"
        public = self.agents / name / filename
        native = private.joinpath(*match.groups(), filename)
        if not native.exists() and not importing:
            native = next(private.glob("*/*/*/" + filename), native)
        source = public if importing or public.exists() else native
        if public.is_symlink() or native.is_symlink() or not source.is_file():
            raise RequestError("原生会话缺失或为链接，请复制完整 Agent 文件夹")
        log = self.rollouts.setdefault(tid, Rollout())
        log.read(source, tid)
        if importing and (log.meta.get("id") != tid or log.position != source.stat().st_size):
            raise RequestError("原生会话不完整")
        for dest in (public, native):
            if not dest.exists():
                folder(dest.parent)
                dest.hardlink_to(source)
            elif not dest.samefile(source):
                # A normal directory copy can turn one hard link into two files.
                # Restore only an existing workspace binding with identical bytes.
                if importing or not self.s.project_local or not filecmp.cmp(dest, source, shallow=False):
                    raise RequestError("原生会话索引与文件发生冲突，未覆盖")
                with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                    link = Path(tmp) / filename
                    link.hardlink_to(source)
                    link.replace(dest)
        self.paths[tid] = public

    def base_messages(self, meta):
        # Codex stores a fork as a chain of immutable prefixes. Never replay the
        # parent's later turns or insert inherited IDs into the live queue.
        groups, seen = [], set()
        while base := meta.get("history_base"):
            tid = base["thread_id"]
            if not re.fullmatch(r"[a-f0-9-]{36}", tid) or tid in seen:
                raise RequestError("无效的分叉来源")
            seen.add(tid)
            path = next((self.s.home / "sessions").glob("*/*/*/rollout-*-" + tid + ".jsonl"), None)
            if not path or path.is_symlink():
                raise RequestError("分叉缺少来源历史，请同时迁移来源会话")
            log = Rollout()
            log.read(path, tid, base["end_byte_offset"])
            if log.position != base["end_byte_offset"]:
                raise RequestError("分叉来源历史不完整")
            groups.append([
                {"turn": r["turn_id"], "body": r["user"], "sender": r["from"], "output": r["assistant"] or "",
                 "state": r["status"], "ts": datetime.fromisoformat(r["time"]).timestamp() if r["time"] else 0,
                 "inherited": True, "source_thread": tid}
                for r in log.rows() if r["status"] != "running"
            ])
            meta = log.meta
        return [m for group in reversed(groups) for m in group]

    def comparison_turns(self, agent):
        """Keep native turn identity, including inherited turns outside the recent history window."""
        tid = agent["thread"]
        log = self.rollouts.get(tid)
        if not log or agent["name"] in self.errors:
            raise RequestError("会话历史不完整，请检查是否已迁移全部来源会话")
        if agent["parent_sid"] and not (log.meta.get("history_base") and self.inherited.get(tid)):
            raise RequestError("缺少可核实的原生分叉点")
        path = self.paths[tid]
        if path.is_symlink() or not path.is_file():
            raise RequestError("会话原始记录缺失")
        # Do not advance the live archive cursor before sync writes its summary.
        if path.stat().st_size != log.position:
            log = Rollout()
            log.read(path, tid)
        turns = {}

        def add(source, turn, sender, question, answer, state):
            key = source, turn
            if key not in turns:
                turns[key] = dict(thread=source, turn=turn, questions=[], state=state,
                                  answer=answer if state == "completed" else "")
            turns[key]["questions"].append(dict(sender=sender, text=question))

        for m in self.inherited.get(tid, ()):
            add(m["source_thread"], m["turn"], m["sender"], m["body"], m["output"], m["state"])
        for r in log.rows():
            if r["status"] != "running":
                add(tid, r["turn_id"], r["from"], r["user"], r["assistant"] or "", r["status"])
        return list(turns.values())

    def compare(self, left, right):
        if left["sid"] == right["sid"] or not (left["parent_sid"] or right["parent_sid"]):
            raise RequestError("请选择两个有分叉关系的会话")
        a, b = self.comparison_turns(left), self.comparison_turns(right)
        shared = 0
        for x, y in zip(a, b):
            if (x["thread"], x["turn"]) != (y["thread"], y["turn"]):
                break
            shared += 1
        if not shared:
            raise RequestError("没有可核实的共同分叉点，请检查来源会话")
        point = a[shared - 1]
        return dict(shared=shared, point=dict(thread=point["thread"], turn=point["turn"],
                    preview=point["questions"][-1]["text"][:100]), branches=[a[shared:], b[shared:]])

    def bind(self, a):
        name, tid = a["name"], a["thread"]
        if profiles.stateless(a):
            tid = None  # transient thread ID is routing state, not a portable rollout
        path = folder(self.agents / name)
        manifest = path / "manifest.json"
        m = json.loads(manifest.read_text()) if manifest.exists() else {}
        if m and (m["sid"] != a["sid"] or m.get("thread_id") not in (None, tid)):
            raise RequestError("Agent 目录属于其他会话")
        filename = m.get("session")
        meta = {}
        if tid:
            if not filename:
                src = next(profiles.sessions(self.s, a).glob(f"*/*/*/rollout-*-{tid}.jsonl"), None)
                if not src:
                    raise RequestError("找不到原生会话文件")
                filename = src.name
            self.link(name, tid, filename, private=profiles.sessions(self.s, a))
            meta = self.rollouts[tid].meta
            if a["parent_sid"] and tid not in self.inherited:
                self.inherited[tid] = self.base_messages(meta)
        folder(path / "capture")
        save(
            manifest,
            dict(
                version=1,
                **({"profile": json.loads(a["profile"])} if a["profile"] else {}),
                name=name,
                sid=a["sid"],
                thread_id=tid,
                parent_sid=a["parent_sid"],
                owner_sid=a["owner_sid"],
                decision_sid=a["decision_sid"],
                patrol_sid=a["patrol_sid"],
                goal=json.loads(a["goal"]) if a["goal"] else None,
                session=filename,
                description=m.get("description", ""),
                created_at=m.get("created_at") or meta.get("timestamp") or stamp(),
                original_workdir=m.get("original_workdir") or meta.get("cwd") or str(self.s.cwd),
                codex_version=meta.get("cli_version"),
            ),
        )
        self.errors.pop(name, None)
        self.summary(name, tid)
        self.recover_native_inputs(a)

    def recover_native_inputs(self, agent):
        """Read native userMessage IDs back only when the local route proves owner origin."""
        tid = agent["thread"]
        log = self.rollouts.get(tid)
        if not log or agent["name"] in self.errors:
            return
        if self.native_recovered.get(tid) == log.position:
            return
        for row in log.rows():
            if row["from"] != "user" or not row.get("item_id"):
                continue
            timestamp = row.get("time")
            try:
                ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp() if timestamp else None
            except (ValueError, TypeError, AttributeError):
                ts = None
            self.s.capture_native_input(
                tid, row["turn_id"],
                {"type": "userMessage", "id": row["item_id"], "clientId": row.get("client_id"),
                 "content": [{"type": "inputText", "text": row["user"]}]}, ts,
            )
        self.native_recovered[tid] = log.position

    def summary(self, name, tid):
        log = self.rollouts.get(tid)
        if log:
            log.read(self.paths[tid], tid)
        rows = log.rows() if log else ()
        write(
            self.agents / name / "conversation.jsonl",
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        )

    def sync(self, force=False):
        if not force and time.monotonic() < self.next_sync:
            return
        self.next_sync = time.monotonic() + 0.75
        rules = self.s.triggers.last["rules"] if hasattr(self.s, "triggers") else []
        active = Counter(
            r["then"].get("send", r["then"].get("restart"))
            for r in rules
            if r["status"] in ("enabled", "scheduled")
        )
        for a in self.s.agents():
            name, tid = a["name"], a["thread"]
            if name in self.errors:
                continue
            try:
                log = self.rollouts.get(tid)
                if log and not a["active_id"] and self.paths[tid].stat().st_size > log.position:
                    self.summary(name, tid)
                state = dict(
                    status=a["state"],
                    terminal=a["terminal"],
                    last_active=stamp(a["updated"]) if a["updated"] else None,
                    queued_messages=a["queued"],
                    active_triggers=active[name],
                    current_turn=None,
                )
                if a["active_id"]:
                    turn = self.s.one("SELECT turn FROM messages WHERE id=?", a["active_id"])["turn"]
                    state.update(
                        current_turn=dict(
                            id=turn,
                            started_at=stamp(a["started"]),
                            activity=self.s.live.get(turn, {}).get("activity"),
                        )
                    )
                if log:
                    state.update(log.stats)
                if self.last.get(name) != state or force:
                    save(self.agents / name / "state.json", state)
                    self.last[name] = state
            except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
                self.s.warning = f"{name} 的历史视图更新失败，{exc}"
