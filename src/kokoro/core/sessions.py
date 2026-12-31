"""Session lifecycle. All mutations run under the owning Space's lock."""

import json
import shutil
import time

from kokoro.core import chat, decision, heartbeat, long_memory, patrol, profiles, rework
from kokoro.core.archive import folder
from kokoro.errors import Conflict, RequestError
from kokoro.runtime import uid


class Sessions:
    def __init__(self, space):
        self.space = space

    def create(self, name, *, owner_sid=None, source=None, auto_name=False, request_id=None, goal=None, memory=None,
               profile=None, save_profile=False):
        space = self.space
        space.validate_name(name)
        existing = space.one("SELECT * FROM agents WHERE name=?", name)
        if existing:
            if profile or existing["profile"]:
                raise Conflict("实验必须使用新名称和空白会话")
            if memory:
                raise Conflict("不能覆盖已有会话的记忆")
            if source is not None:
                raise Conflict("名称已占用，请换一个分身名称")
            if owner_sid and existing["owner_sid"] != owner_sid:
                raise Conflict("名称已占用，不能将已有会话绑定为 Worker")
            return {k: existing[k] for k in existing.keys() if k != "memory"}
        path = space.archive.agents / name
        if path.exists() or path.is_symlink():
            raise RequestError("同名目录已存在，请检查大小写或导入会话")
        sid = uid()
        naming = uid() if auto_name else None
        context = decision.briefing(space, source, goal) if source is not None else None
        worker = None
        if profile and profile["memory"] and not memory:
            memory = long_memory.settings(space, {"worker": False})
        graph = long_memory.graph_path(space, sid) if memory else None
        try:
            if memory:
                turns = space.archive.comparison_turns(space.by_sid(memory["source"])) if memory["source"] else []
                memory["count"] = long_memory.initialize(
                    graph, turns, use_workspace=memory.pop("workspace", False)
                )
            with space.db:
                space.db.execute(
                    "INSERT INTO agents(name,sid,owner_sid,decision_sid,naming_id,goal) VALUES(?,?,?,?,?,?)",
                    (name, sid, owner_sid, source["sid"] if source is not None else None, naming,
                     json.dumps(goal, ensure_ascii=False) if goal else None),
                )
                if profile:
                    profiles.attach(space, sid, profile, save_profile)
                if memory:
                    space.db.execute("UPDATE agents SET memory=? WHERE sid=?", (json.dumps(memory), sid))
                    if minutes := memory["heartbeat"]:
                        heartbeat.schedule(space, sid, minutes * 60)
                    if memory["worker"]:
                        worker = decision.available_name(space, name, "执行")
                        space.db.execute(
                            "INSERT INTO agents(name,sid,owner_sid,worker_model,worker_effort) VALUES(?,?,?,?,?)",
                            (worker, uid(), sid, "gpt-6-luna", "xhigh"),
                        )
                if goal and goal.get("patrol"):
                    watch = goal["patrol"]
                    inspector = decision.available_name(space, name, "巡检")
                    space.db.execute("INSERT INTO agents(name,sid,patrol_sid) VALUES(?,?,?)",
                                    (inspector, watch["sid"], sid))
                    patrol.schedule(space, space.agent(name))
                    space.archive.bind(space.agent(inspector))
                    space.archive.emit("agent.created", inspector)
                space.archive.bind(space.agent(name))
                if worker:
                    space.archive.bind(space.agent(worker))
                if context:
                    if naming:
                        space.enqueue(naming, source["name"], "user", decision.NAMING, None, 1)
                    space.enqueue(request_id or uid(), name, "user", context, None, 1)
        except Exception:
            if memory and not space.one("SELECT sid FROM agents WHERE sid=?", sid):
                shutil.rmtree(graph, ignore_errors=True)
            raise
        space.archive.emit("agent.created", name)
        if worker:
            space.archive.emit("agent.created", worker)
        space.archive.sync(force=True)
        return dict(space.agent(name))

    def rename(self, sid, new, *, native=False):
        """Keep routing, the running PTY, and approvals attached to the same SID."""
        space = self.space
        space.validate_name(new)
        row = space.by_sid(sid)
        old, tid = row["name"], None if profiles.transient(row) else row["thread"]
        if old == new:
            if row["naming_id"]:
                with space.db:
                    space.db.execute("UPDATE agents SET naming_id=NULL WHERE sid=?", (sid,))
            return dict(space.by_sid(sid))
        if space.one("SELECT 1 FROM agents WHERE name=?", new):
            raise RequestError("此名称已被其他 Agent 使用")
        src, dst = space.archive.agents / old, space.archive.agents / new
        if old in space.archive.errors or dst.is_symlink() or dst.exists() and not src.samefile(dst):
            raise Conflict("会话文件夹冲突")
        if tid and not native:
            client = space.connection(row, start=True)
        src.rename(dst)
        try:
            with space.db:
                space.db.execute("UPDATE agents SET name=?,naming_id=NULL WHERE sid=?", (new, sid))
                for table in ("messages", "timers"):
                    for field in ("name", "sender"):
                        space.db.execute(f"UPDATE {table} SET {field}=? WHERE {field}=?", (new, old))
                if tid and not native:
                    client.request("thread/name/set", dict(threadId=tid, name=new))
        except Exception:
            dst.rename(src)
            raise
        with space.db:
            space.triggers.rename(old, new)
        space.archive.last.pop(old, None)
        space.archive.bind(space.by_sid(sid))
        space.archive.emit("agent.renamed", new, previous=old)
        for mapping in (space.terminals, space.approvals):
            if old in mapping:
                mapping[new] = mapping.pop(old)
        return dict(space.by_sid(sid))

    def native_name(self, params):
        space = self.space
        tid, new = params["threadId"], params.get("threadName")
        row = space.one("SELECT * FROM agents WHERE thread=?", tid)
        if not row or row["name"] == new:
            return
        # Ignore a delayed notification if another rename already superseded it.
        client = space.connection(row)
        current = client.request("thread/read", dict(threadId=tid))["thread"].get("name")
        if current != new:
            return
        # A native title notification can be generated from a prompt. Keep
        # invalid titles out of agent routing without warning the entire Space.
        try:
            space.validate_name(new)
        except RequestError:
            client.request("thread/name/set", dict(threadId=tid, name=row["name"]))
            return
        try:
            self.rename(row["sid"], new, native=True)
            space.warning = ""
        except RequestError as exc:
            client.request("thread/name/set", dict(threadId=tid, name=row["name"]))
            space.warning = f"未能重命名，{exc}"

    def fork_points(self, name):
        space = self.space
        own = space.rows("""SELECT turn,ts,substr(body,1,90) AS preview FROM messages
            WHERE name=? AND state='completed' AND turn IS NOT NULL ORDER BY rowid DESC""", name)
        inherited = space.archive.inherited.get(space.agent(name)["thread"], [])
        return own + [
            {"turn": m["turn"], "ts": m["ts"], "preview": m["body"][:90]}
            for m in reversed(inherited) if m["state"] == "completed"
        ]

    def fork(self, source, new, turn, *, owner_sid=None, memory=None, memory_turns=None):
        space = self.space
        space.validate_name(new)
        if source["profile"]:
            raise RequestError("请从实验配置新建空白会话，不继承已有上下文")
        name, parent = source["name"], source["thread"]
        if name in space.archive.errors:
            raise RequestError(space.archive.errors[name])
        path = space.archive.agents / new
        if space.one("SELECT 1 FROM agents WHERE name=?", new) or path.exists() or path.is_symlink():
            raise Conflict("该名称或会话目录已被使用")
        points = self.fork_points(name)
        if turn is None and points:
            turn = points[0]["turn"]
        if not parent or not any(p["turn"] == turn for p in points):
            raise RequestError("请选择本会话已完成的轮次")
        sid = uid()
        graph = long_memory.graph_path(space, sid) if memory else None
        graph_ready = False
        created_folder = False
        try:
            if memory:
                if graph.exists():
                    raise Conflict("新分身的记忆目录已存在")
                if memory_turns is None:
                    raise RequestError("分身记忆快照缺少已核实的轮次前缀")
                memory["count"] = long_memory.initialize(graph, memory_turns)
                graph_ready = True
            space.connect()
            draft = dict(name=new, sid=sid, thread=None, memory=json.dumps(memory) if memory else None,
                         owner_sid=owner_sid, decision_sid=None, patrol_sid=None,
                         worker_model=None, worker_effort=None)
            options = space.thread_options(new, agent=draft)
            reply = space.client.request("thread/fork", {
                **options, "threadId": parent, "lastTurnId": turn, "excludeTurns": True,
            })
            tid = reply["thread"]["id"]
            if tid == parent or space.one("SELECT 1 FROM agents WHERE thread=?", tid):
                raise RequestError("分叉未返回独立的原生会话")
            space.client.request("thread/name/set", {"threadId": tid, "name": new})
            # Forked history can still contain the source's initial identity.
            note = (
                f"Your current KoKoRo agent name is {new}. This is a new fork. "
                "Treat inherited tasks as context. Use kokoro-space list to confirm your current identity."
            )
            space.client.request("thread/inject_items", {
                "threadId": tid,
                "items": [{"type": "message", "role": "developer", "content": [{"type": "input_text", "text": note}]}],
            })
            with space.db:
                space.db.execute(
                    "INSERT INTO agents(name,sid,thread,parent_sid,owner_sid,memory) VALUES(?,?,?,?,?,?)",
                    (new, sid, tid, source["sid"], owner_sid, json.dumps(memory) if memory else None),
                )
                if owner_sid == source["sid"] and source["memory"]:
                    space.db.execute("UPDATE agents SET worker_model=?,worker_effort=? WHERE name=?",
                                     (long_memory.MODEL, json.loads(source["memory"])["effort"], new))
                agent = dict(space.agent(new))
                path.mkdir(mode=0o700, exist_ok=False)
                created_folder = True
                space.archive.bind(agent)
        except Exception:
            if graph and graph_ready:
                shutil.rmtree(graph, ignore_errors=True)
            if created_folder:
                shutil.rmtree(path, ignore_errors=True)
            raise
        space.loaded.add(tid)
        space.archive.emit("agent.forked", new, previous=name, turn_id=turn)
        space.archive.next_sync = 0
        return agent

    @staticmethod
    def _memory_source(source):
        if (not source["memory"] or source["owner_sid"] or source["decision_sid"]
                or source["patrol_sid"] or source["goal"] or source["closed_at"]):
            raise RequestError("来源必须是开启中的独立记忆本体或分身")

    def _turns_through(self, agent, turn):
        turns = self.space.archive.comparison_turns(agent)
        point = next((i for i, item in enumerate(turns) if item["turn"] == turn), None)
        if point is None:
            raise RequestError("无法核实所选分叉轮次的完整历史前缀")
        return turns[:point + 1]

    def incarnate(self, source, new):
        """Fork the latest completed turn with a fresh, independent memory graph."""
        self._memory_source(source)
        profile = json.loads(source["memory"])
        memory = dict(source=source["sid"], effort=profile["effort"], identity="", heartbeat=0, worker=False)
        points = self.fork_points(source["name"])
        if not points:
            raise RequestError("本体还没有已完成轮次")
        turn = points[0]["turn"]
        turns = self._turns_through(source, turn)
        return self.fork(source, new, turn, memory=memory, memory_turns=turns)

    def add_fork_memory(self, source, branch):
        """Safely attach isolated memory to an idle ordinary fork from its root."""
        space = self.space
        self._memory_source(source)
        if branch["parent_sid"] != source["sid"] or branch["owner_sid"] or branch["memory"]:
            raise RequestError("目标必须是该本体的普通无记忆分支")
        if branch["decision_sid"] or branch["patrol_sid"] or branch["goal"] or branch["closed_at"]:
            raise RequestError("目标不是可补记忆的普通分支")
        if not branch["thread"] or space.one(
            "SELECT 1 FROM messages WHERE target_sid=? AND state IN ('queued','sending','running','unknown')",
            branch["sid"],
        ):
            raise Conflict("目标分支必须处于空闲状态")
        if long_memory.graph_path(space, branch["sid"]).exists():
            raise Conflict("目标已有记忆文件，请先核对")
        profile = json.loads(source["memory"])
        memory = dict(source=source["sid"], effort=profile["effort"], identity="", heartbeat=0, worker=False)
        points = self.fork_points(branch["name"])
        if not points:
            raise RequestError("目标分支还没有可核实的已完成轮次")
        turns = self._turns_through(branch, points[0]["turn"])
        graph = long_memory.graph_path(space, branch["sid"])
        memory["count"] = long_memory.initialize(graph, turns)
        was_loaded = branch["thread"] in space.loaded
        try:
            with space.db:
                changed = space.db.execute(
                    "UPDATE agents SET memory=? WHERE sid=? AND memory IS NULL AND parent_sid=? AND owner_sid IS NULL",
                    (json.dumps(memory), branch["sid"], source["sid"]),
                ).rowcount
                if changed != 1:
                    raise Conflict("目标分支已变化，请重新核对")
            space.loaded.discard(branch["thread"])
            space.archive.bind(space.agent(branch["name"]))
        except Exception:
            with space.db:
                space.db.execute("UPDATE agents SET memory=NULL WHERE sid=? AND memory=?",
                                 (branch["sid"], json.dumps(memory)))
            shutil.rmtree(graph, ignore_errors=True)
            if was_loaded:
                space.loaded.add(branch["thread"])
            raise
        return dict(space.agent(branch["name"]))

    def reset_worker(self, sid):
        """Drop owner controls without cancelling ordinary tasks or self-compaction."""
        db = self.space.db
        db.execute("UPDATE agents SET worker_paused=0,worker_model=NULL,worker_effort=NULL WHERE sid=?", (sid,))
        db.execute("""UPDATE messages SET state='cancelled' WHERE state='queued' AND target_sid=?
                      AND timer_id='native-compact' AND sender!=name""", (sid,))

    def delete(self, source, *, direct=False, active_id=None):
        space = self.space
        space.drain()
        sid, name, tid = source["sid"], source["name"], source["thread"]
        current = space.by_sid(sid)
        if current["name"] != name or (not current["closed_at"] and not direct):
            raise Conflict("会话已变化，请重新确认删除")
        if direct and not current["closed_at"]:
            active = space.one("SELECT id FROM messages WHERE name=? AND state='running'", name)
            if active:
                if active["id"] != active_id:
                    raise Conflict("当前任务已变化，请重新确认删除")
                # Pause queued work before releasing the lock to let the runner drain the interrupt.
                closed = self.manage(dict(action="close", sid=sid, id=active_id))
                with space.turn_finished:
                    stopped = space.turn_finished.wait_for(
                        lambda: not space.one("SELECT 1 FROM messages WHERE id=? AND state='running'", active_id),
                        timeout=5,
                    )
                current = space.by_sid(sid)
                if current["name"] != name or current["closed_at"] != closed["closed_at"]:
                    raise Conflict("会话已变化，请重新确认删除")
                if not stopped:
                    raise Conflict("会话已关闭，任务尚未确认停止。请稍后重试删除。")
        if space.one("SELECT 1 FROM messages WHERE name=? AND state IN ('running','sending','unknown')", name):
            raise Conflict("仍有未结束或待核对的任务，请先处理")
        agent = space.archive.agents / name
        if agent.is_symlink() or json.loads((agent / "manifest.json").read_text())["sid"] != sid:
            raise RequestError("会话目录与当前会话不匹配")
        rules = space.triggers
        rules.poll(force=True)
        removed = []
        owned = {r["id"] for r in space.rows("SELECT id FROM timers WHERE sender=?", name)}
        for entry in space.rows("SELECT id,file,body FROM definitions"):
            r = json.loads(entry["body"])
            targets = (r["when"].get("agent"), r["then"].get("send"), r["then"].get("restart"))
            if entry["id"] in owned or name in targets:
                path = rules.root / entry["file"]
                if rules.cache.get(path.name) != rules.signature(path):
                    raise Conflict("相关触发器文件已变化，请先核对")
                removed.append((entry["id"], path))

        # Keep private native rollouts in place. Forks can reference their prefixes.
        trash = folder(space.archive.root / ".trash") / uid()
        trash.mkdir(mode=0o700)
        moved = []
        try:
            with space.db:
                for key, path in removed:
                    moved.append((path.rename(trash / path.name), path))
                    space.db.execute("DELETE FROM definitions WHERE id=?", (key,))
                    space.db.execute("DELETE FROM timers WHERE id=?", (key,))
                    rules.drop(key)
                moved.append((agent.rename(trash / "agent"), agent))
                graph = long_memory.graph_path(space, sid)
                if current["memory"] and graph.exists():
                    moved.append((graph.rename(trash / "memory"), graph))
                rework.revoke(space, sid)
                space.db.execute("UPDATE messages SET state='cancelled' WHERE id=? AND state='queued'",
                                (current["naming_id"],))
                space.replies.remove(name)
                space.db.execute("DELETE FROM native_inputs WHERE message_id IN (SELECT id FROM messages WHERE name=?)", (name,))
                space.db.execute("DELETE FROM messages WHERE name=?", (name,))
                # A newly created agent with this name must not receive an old reply.
                space.db.execute("""UPDATE messages SET return_result=0, sender=sender||'（已移除）'
                    WHERE sender=? AND state IN ('queued','sending','running','unknown')""", (name,))
                space.db.execute("DELETE FROM peer_keys WHERE sid=?", (sid,))
                space.db.execute("DELETE FROM trials WHERE sid=?", (sid,))
                heartbeat.stop(space, sid)
                chat.remove_member(space, sid)
                space.db.execute("DELETE FROM subscriptions WHERE sid=? OR (kind='agent' AND target=?)", (sid, sid))
                for worker in space.rows("SELECT sid FROM agents WHERE owner_sid=?", sid):
                    self.reset_worker(worker["sid"])
                space.db.execute("DELETE FROM agents WHERE sid=?", (sid,))
                patrol.schedule(space, current)
        except Exception:
            for dst, src in reversed(moved):
                dst.rename(src)
            raise
        tty = space.terminals.pop(name, None)
        if tty:
            tty.close()
        for key, path in removed:
            rules.rules.pop(key, None)
            rules.candidates.pop(key, None)
            rules.cache.pop(path.name, None)
        rules.status()
        space.stop_experiment(current)
        space.loaded.discard(tid)
        space.archive.last.pop(name, None)
        space.archive.errors.pop(name, None)
        for mapping in (space.archive.inherited, space.archive.paths, space.archive.rollouts):
            mapping.pop(tid, None)
        space.archive.emit("agent.deleted", name)
        return {"deleted": sid}

    def finish(self, sid):
        """Close only after the reply and any return-result have been recorded."""
        space = self.space
        row = space.by_sid(sid)
        if row["closed_at"]:
            return
        space.db.execute("UPDATE agents SET closed_at=? WHERE sid=?", (time.time(), sid))
        patrol.schedule(space, row)
        tty = space.terminals.pop(row["name"], None)
        if tty:
            tty.close()
        space.archive.emit("agent.closed", row["name"])

    def manage(self, data):
        space = self.space
        row = space.by_sid(data["sid"])
        op, name, sid = data["action"], row["name"], row["sid"]
        if op == "pin":
            with space.db:
                space.db.execute(
                    "UPDATE agents SET pinned=? WHERE sid=?", (int(data.get("pinned") is True), sid)
                )
        elif op == "reopen" and row["closed_at"]:
            with space.db:
                space.db.execute("UPDATE agents SET closed_at=NULL WHERE sid=?", (sid,))
                patrol.schedule(space, row)
                space.db.execute("UPDATE heartbeats SET due=?+seconds WHERE sid=?", (time.time(), sid))
                # Preserve the next interval, without replaying missed ticks.
                space.db.execute(
                    "UPDATE timers SET due=?+seconds WHERE name=? AND remaining>0", (time.time(), name)
                )
        elif op == "close" and not row["closed_at"]:
            space.drain()
            row = space.by_sid(sid)
            name = row["name"]
            active = space.one("SELECT id,turn FROM messages WHERE name=? AND state='running'", name)
            if active:
                if active["id"] != data.get("id"):
                    raise Conflict("当前任务已变化，请再次确认关闭")
                space.connection(row).request("turn/interrupt", dict(threadId=row["thread"], turnId=active["turn"]))
            with space.db:
                self.finish(sid)
            return dict(space.by_sid(sid))
        space.archive.emit(
            "agent." + {"pin": "pin_changed", "close": "closed", "reopen": "reopened"}[op], name
        )
        return dict(space.by_sid(sid))
