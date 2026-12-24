"""Public YAML definitions, private durable counters. File edits are reconciled before delivery."""

import hashlib
import json
import re
import time
from pathlib import Path

import yaml

from kokoro.core import subscriptions
from kokoro.core.archive import folder, save, stamp, write
from kokoro.errors import RequestError


def duration(value):
    m = re.fullmatch(r"([1-9][0-9]*)([smh]?)", str(value))
    if not m:
        raise RequestError("间隔应为 10s、5m 或 1h")
    return int(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[m[2]]


class Triggers:
    def __init__(self, space):
        self.s = space
        self.root = folder(space.archive.root / "triggers")
        self.errors = {}
        self.rules = {}
        self.cache = {}
        self.candidates = {}
        self.last = None
        self.next_scan = 0
        self.pending = []
        self.exited = set()
        # Migrate timers made before the public rule directory existed.
        with self.s.db:
            for t in self.s.rows(
                "SELECT * FROM timers WHERE remaining>0 AND id NOT IN (SELECT id FROM definitions)"
            ):
                self.publish(t["id"], t["name"], t["body"], t["seconds"], t["remaining"])
        self.poll(force=True)

    def store(self, key, path, rule):
        text = yaml.safe_dump(rule, allow_unicode=True, sort_keys=False)
        write(path, text)
        self.register(key, path, rule)
        self.cache[path.name] = self.signature(path)

    def register(self, key, path, rule):
        self.s.db.execute(
            """INSERT INTO definitions(id,file,enabled,body) VALUES(?,?,?,?) ON CONFLICT(id)
            DO UPDATE SET enabled=excluded.enabled,body=excluded.body""",
            (key, path.name, rule.get("enabled", True), json.dumps(rule, ensure_ascii=False)),
        )
        self.rules[key] = rule
        self.errors.pop(path.name, None)

    @staticmethod
    def signature(path):
        st = path.lstat()
        return st.st_ino, st.st_size, st.st_mtime_ns

    def publish(self, key, name, text, seconds, count):
        filename = (
            key if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key) else hashlib.sha256(key.encode()).hexdigest()
        )
        path = self.root / (filename + ".yaml")
        if path.exists():
            raise RequestError("规则文件已存在")
        self.store(
            key,
            path,
            dict(
                name=filename,
                enabled=True,
                when=dict(every=f"{seconds}s", count=count),
                then=dict(send=name, message=text),
            ),
        )
        self.s.archive.emit("trigger.created", name, trigger=key)

    def cancel(self, key):
        entry = self.s.one("SELECT * FROM definitions WHERE id=?", key)
        if entry:
            rule = json.loads(entry["body"])
            rule["enabled"] = False
            self.store(key, self.root / entry["file"], rule)

    def rename(self, old, new):
        for entry in self.s.rows("SELECT * FROM definitions"):
            path = self.root / entry["file"]
            if (
                not path.exists()
                or self.cache.get(entry["file"]) != self.signature(path)
                or entry["file"] in self.errors
            ):
                continue
            r = json.loads(entry["body"])
            changed = False
            for part, k in (("when", "agent"), ("then", "send"), ("then", "restart")):
                if r[part].get(k) == old:
                    r[part][k] = new
                    changed = True
            if changed:
                self.store(entry["id"], path, r)

    def read(self, path, entry):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 256000:
            raise RequestError("规则必须是小于 256 KB 的普通文件")
        rule = yaml.safe_load(path.read_text())
        self.apply(path, entry, rule)

    def change(self, data):
        self.poll(force=True)
        rearm = False
        with self.s.db:
            if data["action"] == "rule":
                token = data.get("request_id")
                if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9-]{32,36}", token):
                    raise RequestError("请提供规则请求 ID")
                path = self.root / (token + ".yaml")
                entry = self.s.one("SELECT * FROM definitions WHERE file=?", path.name)
                rule = dict(when=data.get("when"), then=data.get("then"))
                if entry or path.exists():
                    if not entry or path.name in self.errors or json.loads(entry["body"]) != rule:
                        raise RequestError("规则已变更")
                    return dict(id=entry["id"])
            else:
                entry = self.s.one("SELECT * FROM definitions WHERE id=?", data.get("id"))
                if not entry or entry["file"] in self.errors:
                    raise RequestError("规则已删除或无效")
                path = self.root / entry["file"]
                if self.cache.get(path.name) != self.signature(path):
                    raise RequestError("规则已变更，请刷新")
                rule = dict(json.loads(entry["body"]), enabled=data.get("enabled"))
                if data.get("rearm"):
                    if (
                        "file" not in rule["when"]
                        or not entry["last_run"]
                        or json.loads(entry["last_run"])["message_id"] != data["rearm"]
                    ):
                        raise RequestError("该规则已变更")
                    rearm = True
            key = self.apply(path, entry, rule, persist=True, rearm=rearm)
        self.status()
        return dict(id=key)

    def fingerprint(self, value):
        if not isinstance(value, str) or not value.strip() or len(value) > 512:
            raise RequestError("请指定共享 workspace 下的文件")
        rel = Path(value)
        if rel.is_absolute() or ".." in rel.parts or not rel.parts:
            raise RequestError("请使用 workspace 内的相对路径")
        path = self.s.archive.root
        for part in ("workspace", *rel.parts):
            path = path / part
            if path.is_symlink():
                raise RequestError("不支持监听符号链接")
        if not path.exists():
            return "missing"
        if not path.is_file():
            raise RequestError("只能监听普通文件")
        return json.dumps(self.signature(path))

    def apply(self, path, entry, rule, persist=False, rearm=False):
        if not isinstance(rule, dict) or type(rule.get("enabled", True)) is not bool:
            raise RequestError("enabled 必须为 true 或 false")
        if not isinstance(rule.get("name", ""), str) or rule.keys() - {"when", "then", "name", "enabled"}:
            raise RequestError("规则只接受 name 、enabled、when 和 then")
        when, then = rule["when"], rule["then"]
        if not isinstance(when, dict) or not isinstance(then, dict):
            raise RequestError("需要 when 和 then")
        key = entry["id"] if entry else "file-" + hashlib.sha256(path.name.encode()).hexdigest()[:20]
        if set(then) == {"send", "message"}:
            name = then["send"]
            text = then["message"]
            if not isinstance(text, str) or not text.strip() or len(text) > 50000:
                raise RequestError("消息应为 1–50000 个字符")
        elif set(then) == {"restart"} and when.get("event") == "agent.crashed":
            name = then["restart"]
        else:
            raise RequestError("需要 send 和 message，或异常重启规则")
        self.s.validate_name(name)
        self.s.agent(name)
        enabled = rule.get("enabled", True)
        previous = json.loads(entry["body"]) if entry else None
        changed = not previous or previous["when"] != when or previous["then"] != then
        baseline = None
        if "every" in when:
            if set(when) != {"every", "count"}:
                raise RequestError("定时消息需要 every 和 count")
            seconds, count = duration(when["every"]), when["count"]
            if not 1 <= seconds <= 31536000 or type(count) is not int or not 1 <= count <= 1000:
                raise RequestError("间隔应在 1 秒至 365 天，次数为 1–1000")
            if changed:
                self.s.db.execute(
                    """INSERT INTO timers VALUES(?,?,'user',?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name,body=excluded.body,
                    seconds=excluded.seconds,remaining=excluded.remaining,due=excluded.due""",
                    (key, name, text, seconds, count, time.time() + seconds),
                )
            elif enabled and not entry["enabled"]:
                self.s.db.execute("UPDATE timers SET due=?+seconds WHERE id=?", (time.time(), key))
        elif set(when) == {"file"}:
            baseline = self.fingerprint(when["file"])
        else:
            if set(when) != {"event", "agent"} or when["event"] not in (
                "turn.completed",
                "turn.failed",
                "agent.crashed",
            ):
                raise RequestError("事件可选 turn.completed、turn.failed、agent.crashed")
            self.s.validate_name(when["agent"])
            self.s.agent(when["agent"])
            if "restart" in then and name != when["agent"]:
                raise RequestError("仅可重启发生异常的 Agent")
        if "every" not in when:
            self.s.db.execute("DELETE FROM timers WHERE id=?", (key,))
        if not enabled or changed:
            self.drop(key)
            self.candidates.pop(key, None)
        if persist:
            self.store(key, path, rule)
        else:
            self.register(key, path, rule)
        if rearm or changed or (baseline and enabled and not previous.get("enabled", True)):
            self.s.db.execute("UPDATE definitions SET baseline=?,last_run=NULL WHERE id=?", (baseline, key))
        if rearm or previous != rule:
            self.s.archive.emit("trigger.updated" if entry else "trigger.created", name, trigger=key)
        return key

    def drop(self, key):
        self.s.db.execute("UPDATE messages SET state='cancelled' WHERE timer_id=? AND state='queued'", (key,))

    def poll(self, force=False):
        if not force and time.monotonic() < self.next_scan:
            return
        self.next_scan = time.monotonic() + 0.6
        existing = {r["file"]: r for r in self.s.rows("SELECT * FROM definitions")}
        files = {p.name: p for p in self.root.glob("*.yaml") if not p.name.startswith(".")}
        with self.s.db:
            for filename in existing.keys() - files.keys():
                key = existing[filename]["id"]
                self.s.db.execute("DELETE FROM definitions WHERE id=?", (key,))
                self.s.db.execute("UPDATE timers SET remaining=0 WHERE id=?", (key,))
                self.drop(key)
                self.candidates.pop(key, None)
                self.rules.pop(key, None)
                self.cache.pop(filename, None)
                self.s.archive.emit("trigger.removed", trigger=key)
            for filename, path in files.items():
                entry = existing.get(filename)
                try:
                    sig = self.signature(path)
                    if self.cache.get(filename) == sig:
                        continue
                    self.read(path, entry)
                    self.cache[filename] = sig
                except (ValueError, TypeError, OSError, KeyError, yaml.YAMLError, RecursionError) as exc:
                    self.errors[filename] = str(exc)[:250]
                    self.cache.pop(filename, None)
                    if entry:
                        self.rules.pop(entry["id"], None)
                        self.s.db.execute("UPDATE definitions SET enabled=0 WHERE id=?", (entry["id"],))
                        self.drop(entry["id"])
        self.errors = {k: v for k, v in self.errors.items() if k in files}
        for name, tty in list(self.s.terminals.items()):
            if tty.process.poll() not in (None, 0, 130) and tty.process.pid not in self.exited:
                self.exited.add(tty.process.pid)
                self.s.archive.emit("agent.crashed", name)
                self.pending.append(("agent.crashed", name, None))
        with self.s.db:
            subscriptions.files(self.s, self.fingerprint)
        self.watch()
        self.status()

    def watch(self):
        for entry in self.s.rows(
            "SELECT * FROM definitions WHERE enabled=1 AND baseline IS NOT NULL AND last_run IS NULL"
        ):
            key = entry["id"]
            r = self.rules[key]
            name = r["then"]["send"]
            try:
                current = self.fingerprint(r["when"]["file"])
                self.errors.pop(entry["file"], None)
            except (ValueError, OSError) as exc:
                self.errors[entry["file"]] = str(exc)[:250]
                self.candidates.pop(key, None)
                continue
            if current in ("missing", entry["baseline"]) or self.s.agent(name)["closed_at"]:
                self.candidates.pop(key, None)
                continue
            signature, since = self.candidates.get(key, (None, 0))
            if signature != current:
                self.candidates[key] = current, time.monotonic()
                continue
            if time.monotonic() - since < 0.5:
                continue
            self.candidates.pop(key, None)
            with self.s.db:
                mid = f"{key}:{time.time_ns()}"
                path = json.dumps(r["when"]["file"], ensure_ascii=False)
                text = f"[KoKoRo 共享 workspace 文件变化: {path}]\n" + r["then"]["message"]
                self.s.enqueue(mid, name, "user", text, key, 1)
                self.record(key, name, mid)

    def record(self, key, name, mid=None, error=None):
        run = dict(time=stamp(), message_id=mid, error=error)
        self.s.db.execute("UPDATE definitions SET last_run=? WHERE id=?", (json.dumps(run), key))
        self.s.archive.emit(
            "trigger.failed" if error else "trigger.fired", name, trigger=key, message_id=mid, error=error
        )

    def status(self):
        timers = {
            t["id"]: t
            for t in self.s.rows("""SELECT t.*,a.closed_at FROM timers t
            JOIN agents a ON a.name=t.name""")
        }
        entries = {
            r["id"]: r
            for r in self.s.rows("""SELECT d.id,d.file,d.last_run,m.state AS delivery
              FROM definitions d LEFT JOIN messages m ON m.id=json_extract(d.last_run,'$.message_id')""")
        }
        closed = {a["name"] for a in self.s.rows("SELECT name FROM agents WHERE closed_at IS NOT NULL")}
        view = []
        for key, r in self.rules.items():
            t = timers.get(key)
            status = "enabled" if r.get("enabled", True) else "disabled"
            row = dict(id=key, name=r.get("name") or key, when=r["when"], then=r["then"])
            entry = entries[key]
            row["file"] = entry["file"]
            if entry["last_run"]:
                run = json.loads(entry["last_run"])
                run["state"] = entry["delivery"] or ("failed" if run["error"] else "completed")
                row["last"] = run
            if t:
                if status == "enabled":
                    status = (
                        "completed" if not t["remaining"] else "paused" if t["closed_at"] else "scheduled"
                    )
                row.update(remaining=t["remaining"], next=stamp(t["due"]) if status == "scheduled" else None)
            elif status == "enabled":
                if "file" in r["when"] and entry["last_run"]:
                    status = "completed"
                elif r["then"].get("send", r["then"].get("restart")) in closed:
                    status = "paused"
            view.append(dict(row, status=status))
        value = dict(rules=view, errors=self.errors.copy())
        if self.last != value or not (self.root / "status.json").exists():
            save(self.root / "status.json", value)
            self.last = value

    def fire(self):
        pending, self.pending = self.pending, []
        for event, name, turn in pending:
            if event == "agent.crashed":
                if actor := self.s.one("SELECT sid FROM agents WHERE name=?", name):
                    with self.s.db:
                        subscriptions.agent(self.s, actor["sid"], name, event)
            for key, r in self.rules.items():
                if not r.get("enabled", True) or r["when"] != {"event": event, "agent": name}:
                    continue
                then = r["then"]
                target = then.get("send", name)
                try:
                    if self.s.agent(target)["closed_at"]:
                        raise RequestError("目标会话已关闭")
                    with self.s.db:
                        ident = None
                        if "restart" in then:
                            self.restart(name, key)
                        else:
                            ident = f"{key}:{turn or time.time_ns()}"
                            self.s.enqueue(ident, target, name, then["message"], key, 1)
                        self.record(key, target, ident)
                except Exception as exc:
                    with self.s.db:
                        self.record(key, target, error=str(exc)[:160])

    def restart(self, name, key):
        s = self.s
        row = s.agent(name)
        s.db.execute("CREATE TABLE IF NOT EXISTS restart_times(id TEXT PRIMARY KEY,ts REAL)")
        last = s.one("SELECT ts FROM restart_times WHERE id=?", key)
        if last and time.time() - last["ts"] < 60:
            raise RequestError("60 秒内已尝试重启，不再重复")
        with s.db:
            s.db.execute("INSERT OR REPLACE INTO restart_times VALUES(?,?)", (key, time.time()))
        s.terminal(row["sid"], 100, 32)
