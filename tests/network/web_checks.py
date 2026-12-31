"""Exercise Space using local Codex and a deterministic, isolated model."""

import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

from lifecycle import Lifecycle, SlowResponses

from kokoro.core import delivery
from kokoro.core.space import Space
from kokoro.errors import Conflict
from kokoro.runtime import PROJECT
from kokoro.web.server import Handler, SystemStats, WebServer


def peer_responses(self):
    """Let the real Codex shell execute the script advertised in the skills catalog."""
    data = self.rfile.read(int(self.headers["Content-Length"]))
    body = json.loads(data)
    probe = getattr(self.server, "wire_probe_model", None)
    available = body.get("tools") or (probe and body.get("model") == probe)
    if available:
        self.server.inputs.append(json.dumps(body))
    if body.get("tools") and "fail-this-request" in str(body["input"]):
        self.send_error(400, "synthetic failure")
        return
    legacy = "legacy-probe" in str(body.get("input")) and not self.server.legacy_called
    command = None
    last = (body.get("input") or [{}])[-1]
    if body.get("tools") and isinstance(last, dict) and last.get("role") == "user":
        for marker, steps in getattr(self.server, "plan", {}).items():
            if marker in str(last):
                command = steps(last) if callable(steps) else steps
                break
    if available and (
        command or legacy or ("peer-probe" in str(body["input"]) and not self.server.called)
    ):
        if legacy:
            self.server.legacy_called = True
        else:
            self.server.called = True
        cmd = shlex.join(["python3", str(self.server.script), *(command or ["send", "qa", "please check"])])
        args = json.dumps(dict(cmd=cmd))
        item = dict(
            type="function_call",
            name="kokoro" if legacy else "exec_command",
            id="fc_1",
            call_id="call_1",
            arguments=json.dumps(dict(action="send", name="qa", text="stale")) if legacy else args,
            status="completed",
        )
        response = dict(id="resp_1", object="response", model="gpt-5.4", output=[item], status="completed")
        events = [
            ("response.created", dict(response={**response, "output": [], "status": "in_progress"})),
            (
                "response.output_item.added",
                dict(output_index=0, item={**item, "arguments": "", "status": "in_progress"}),
            ),
            ("response.output_item.done", dict(output_index=0, item=item)),
            ("response.completed", dict(response=response)),
        ]
        payload = "".join(
            f"event: {event}\ndata: {json.dumps(dict(type=event, **params))}\n\n" for event, params in events
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    else:
        stream = self.rfile
        self.rfile = io.BytesIO(data)
        try:
            original(self)
        finally:
            self.rfile = stream


original = SlowResponses.do_POST


class WebLab(Lifecycle):
    def setUp(self):
        super().setUp()
        self.server.inputs = []
        self.server.legacy_called = False
        self.server.called = False
        self.enterContext(patch.object(SlowResponses, "do_POST", peer_responses))
        self.enterContext(patch.dict(os.environ, dict(self.env, KOKORO_SPACES=str(self.work / "spaces"))))
        # Use an isolated copy so a hot edit can never change the developer's actual skill.
        skills = self.work / "skills"
        shutil.copytree(PROJECT / "shared/skills/kokoro-space", skills / "kokoro-space")
        self.server.script = skills / "kokoro-space/scripts/peers.py"
        self.http = WebServer(("127.0.0.1", 0), Handler)
        self.http.stats = SystemStats(self.work)
        self.http.stopping = threading.Event()
        self.addCleanup(self.http.terminal.shutdown)
        self.addCleanup(self.http.server_close)
        self.addCleanup(lambda: self.s.close())
        self.addCleanup(self.http.shutdown)
        self.start_space()
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        for name in ("dev", "qa"):
            self.s.sessions.create(name)

    def start_space(self):
        self.s = self.http.space = Space(self.work, self.http.server_port)
        self.s.skills = self.work / "skills"

    def until(self, predicate, timeout=12):
        def check():
            self.s.tick()
            return predicate()

        self.wait_for(check, timeout)

    def done(self, name, count):
        rows = self.s.history(name)
        return len(rows) == count and all(m["state"] == "completed" for m in rows)

    def test_group_post_reaches_running_and_idle_native_sessions(self):
        from kokoro.core.chat_activity import stamp

        # Hold the first model response until the native app-server accepts the steer.
        self.server.release.clear()
        self.addCleanup(self.server.release.set)
        self.server.final = lambda _: "original-task-only"
        room = self.s.action(dict(action="chat-create", title="test-group",
                                  members=[self.s.agent(n)["sid"] for n in ("dev", "qa")]))["room"]
        self.s.action(dict(action="send", name="dev", text="BusyDevTest"))
        self.until(lambda: any("BusyDevTest" in raw for raw in self.server.inputs))
        turn = self.s.history("dev")[-1]["turn"]
        post = self.s.action(dict(action="chat-send", room=room, text="GroupProbeXYZ"))["id"]
        sent = self.s.one("SELECT ts FROM posts WHERE id=?", post)[0]
        self.s.tick()
        self.assertEqual(self.s.history("dev")[-1]["turn"], turn)
        self.server.release.set()
        self.until(lambda: not self.s.running_count())
        for name in ("dev", "qa"):
            prompts = [str(json.loads(raw)["input"]) for raw in self.server.inputs if f"agent name is {name}" in raw]
            matches = [text for text in prompts if "GroupProbeXYZ" in text]
            self.assertEqual(len(matches), 1, name)
            self.assertIn(f"#{post} · {stamp(sent)}", matches[0])
            self.assertTrue(self.done(name, 1), name)
        self.assertEqual(self.s.history("dev")[-1]["turn"], turn)
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 1)

    def test_original_group_reply_after_live_post(self):
        import re

        self.server.release.clear()
        self.addCleanup(self.server.release.set)
        self.server.final = lambda _: "mixed-final-private"
        room = self.s.action(dict(action="chat-create", title="mixed",
                                  members=[self.s.agent(n)["sid"] for n in ("dev", "qa")]))["room"]
        post = self.s.action(dict(action="chat-send", room=room, text="@dev OriginalQuestion"))["id"]
        self.until(lambda: any("OriginalQuestion" in raw for raw in self.server.inputs))

        def reply_to_original(last):
            route = re.search(r"原帖请用 chat-reply (\d+)", str(last))
            if route:
                return ["chat-reply", route[1], "explicit-original-answer"]

        self.server.plan = {"LaterUpdate": reply_to_original}
        self.s.action(dict(action="chat-send", room=room, text="LaterUpdate"), sender="qa")
        self.s.tick()
        self.server.release.set()
        self.until(lambda: not self.s.running_count())
        posts = self.s.rows("SELECT reply,body FROM posts ORDER BY id")
        self.assertEqual(len(posts), 3)
        self.assertEqual((posts[-1]["reply"], posts[-1]["body"]), (post, "explicit-original-answer"))
        self.assertTrue(self.done("dev", 1))

    def test_group_invitation_while_native_listener_is_busy(self):
        self.server.release.clear()
        self.addCleanup(self.server.release.set)
        self.server.final = lambda _: "listener-final-must-stay-private"
        room = self.s.action(dict(action="chat-create", title="listener",
                                  members=[self.s.agent(n)["sid"] for n in ("dev", "qa")]))["room"]
        self.s.action(dict(action="chat-send", room=room, text="FirstAmbient"), sender="qa")
        self.until(lambda: any("FirstAmbient" in raw for raw in self.server.inputs))
        turn = self.s.history("dev")[-1]
        self.assertTrue(turn["id"].startswith("chat-listen-"))
        post = self.s.action(dict(action="chat-send", room=room, text="@dev LiveInvite"))["id"]
        # Both agents see LiveInvite. Only the busy recipient chooses to speak.
        self.server.plan = {"LiveInvite": lambda last: (
            ["chat-send", room, "listener-answered", "--reply-to", str(post), "--key", "invitation"]
            if "实时旁听" in str(last) else None)}
        self.s.tick()
        self.server.release.set()
        self.until(lambda: not self.s.running_count())
        self.assertEqual([r["turn"] for r in self.s.history("dev") if r["turn"]], [turn["turn"]])
        self.assertEqual(self.s.one("SELECT count(*) FROM posts")[0], 3)
        self.assertEqual(self.s.one("SELECT author,body FROM posts WHERE reply=?", post)["author"], "dev")
        self.assertEqual(self.s.one("SELECT body FROM posts WHERE reply=?", post)[0], "listener-answered")

    def test_peers(self):
        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="peer-probe"))
        self.until(lambda: self.done("dev", 1) and self.done("qa", 1))
        self.assertEqual(self.s.history("qa")[0]["sender"], "dev")
        self.assertTrue(
            any("[KoKoRo peer: dev]" in b and "agent name is qa" in b for b in self.server.inputs)
        )
        self.assertTrue(any("agent name is dev" in b and "call_1" in b for b in self.server.inputs))
        self.assertNotEqual(self.s.agent("dev")["thread"], self.s.agent("qa")["thread"])
        self.assertTrue(
            any(str(self.s.skills) in b and "/kokoro-space/SKILL.md" in b for b in self.server.inputs)
        )
        self.assertFalse(
            any(t.get("name") == "kokoro" for b in self.server.inputs for t in json.loads(b)["tools"])
        )
        print("native skill discovery and shell delivery on distinct threads without a dynamic tool")

    def test_resume_skill(self):
        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="before"))
        self.until(lambda: self.done("dev", 1))
        tid = self.s.agent("dev")["thread"]
        self.s.close()
        added = self.s.skills / "restart-probe" / "SKILL.md"
        added.parent.mkdir()
        added.write_text("---\nname: restart-probe\ndescription: Test discovery on cold resume.\n---\nLocal fixture.\n")
        suffix = "/restart-probe/SKILL.md"  # Codex may shorten the root to r1.
        self.assertFalse(any(suffix in body for body in self.server.inputs))
        self.start_space()
        self.s.action(dict(action="send", name="dev", text="peer-probe"))
        self.until(lambda: self.done("dev", 2) and self.done("qa", 1))
        self.assertEqual(tid, self.s.agent("dev")["thread"])
        self.assertTrue(any(suffix in body and str(self.s.skills) in body and "agent name is dev" in body
                            for body in self.server.inputs))
        print("same thread discovered a new Skill and ran the peer script after cold restart")

    def test_refine(self):
        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="peer-probe"))
        self.until(lambda: self.done("dev", 1) and self.done("qa", 1))
        thread = self.s.agent("dev")["thread"]
        script = self.server.script
        script.write_text(
            script.read_text().replace(
                "result = call(**args)",
                """if args["action"] == "send":
        args["text"] = "v2 " + args["text"]
    result = call(**args)""",
            )
        )
        self.server.called = False
        self.s.action(dict(action="send", name="dev", text="peer-probe again"))
        self.until(lambda: self.done("dev", 2) and self.done("qa", 2))
        self.assertEqual([m["body"] for m in self.s.history("qa")], ["please check", "v2 please check"])
        self.assertEqual(self.s.agent("dev")["thread"], thread)
        print("same live thread picked up the edited shared script on its next call")

    def test_commands(self):
        self.s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        dev = self.s.agent("dev")

        def run(*args, thread=dev["thread"], ok=True):
            proc = subprocess.run(
                [sys.executable, self.server.script, *args],
                env=dict(os.environ, KOKORO_PORT=str(self.http.server_port), CODEX_THREAD_ID=thread),
                capture_output=True,
                text=True,
                timeout=5,
            )
            if ok:
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return json.loads(proc.stdout)
            self.assertNotEqual(proc.returncode, 0)

        run("list", thread="wrong-space", ok=False)
        self.assertEqual(run("list")["self"], "dev")
        self.assertEqual(run("create", "测试")["name"], "测试")
        self.assertEqual(run("worker", "helper")["owner_sid"], dev["sid"])
        self.assertEqual([a["name"] for a in run("workers")], ["helper"])
        run("worker", "qa", ok=False)
        run("send", "qa", "wrong worker", "--worker", ok=False)
        self.assertIsNone(run("release", "helper")["owner_sid"])
        self.assertEqual(run("workers"), [])
        self.assertEqual(run("read", "@me", "--limit", "1")[0]["body"], "hold")
        timer = run("timer", "测试", "--every", "5s", "--count", "1", "5 秒定时测试，时间到。")["timer_id"]
        self.assertEqual(run("list")["timers"][0]["seconds"], 5)
        self.assertEqual(run("cancel", timer)["cancelled"], timer)
        self.s.sessions.rename(dev["sid"], "后端")
        self.assertEqual(run("list")["self"], "后端")
        run("send", "@me", "loop", ok=False)
        run("timer", "@me", "--every", "1s", "--count", "1", "定时")
        with self.assertRaises(ValueError):
            self.s.peer(dev["thread"], dict(action="close", sid=dev["sid"]))
        self.server.release.set()
        self.until(lambda: self.done("后端", 2))
        self.assertEqual(self.s.history("后端")[-1]["sender"], "后端")
        run("list", ok=False)
        print("skill CLI list/create/read/timer/cancel, identity, @me, stale thread and loop checks")

    def test_legacy(self):
        self.s.connect()
        legacy = dict(
            name="kokoro", description="Previous tool", inputSchema={"type": "object", "properties": {}}
        )
        tid = self.s.client.request("thread/start", dict(cwd=str(self.work), dynamicTools=[legacy]))[
            "thread"
        ]["id"]
        self.s.client.request("thread/name/set", dict(threadId=tid, name="dev"))
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=? WHERE name='dev'", (tid,))
        self.s.close()
        self.start_space()
        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="legacy-probe"))
        self.until(lambda: self.done("dev", 1))
        self.assertTrue(any("kokoro-space/SKILL.md" in b for b in self.server.inputs))
        self.assertTrue(any("Retired. Nothing was sent" in b for b in self.server.inputs))
        self.assertFalse(self.s.history("qa"))
        self.s.action(dict(action="send", name="dev", text="peer-probe"))
        self.until(lambda: self.done("dev", 2) and self.done("qa", 1))
        self.assertEqual(self.s.agent("dev")["thread"], tid)
        print("legacy thread retained, old action rejected, subsequent script delivered once")

    def test_close(self):
        self.s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        self.s.action(dict(action="send", name="dev", text="later"))
        self.s.action(dict(action="timer", name="dev", seconds=30, count=2, text="paused"))
        dev = self.s.agents()[0]
        self.assertTrue(dev["started"])
        close = dict(action="close", sid=dev["sid"])
        with self.assertRaises(ValueError):
            self.s.action(close)
        self.s.action(dict(close, id=dev["active_id"]))
        self.until(lambda: self.s.history("dev")[0]["state"] == "interrupted")
        with self.assertRaises(ValueError):
            self.s.load("dev")
        with self.assertRaises(ValueError):
            self.s.action(dict(action="send", name="dev", text="denied"), sender="qa")
        self.s.db.execute("UPDATE timers SET due=0")
        self.s.action(dict(action="pin", sid=self.s.agent("qa")["sid"], pinned=True))
        self.server.release.set()
        self.s.action(dict(action="send", name="qa", text="other"))
        self.until(lambda: self.done("qa", 1))
        self.s.close()
        self.start_space()
        self.s.tick()
        qa, closed = self.s.agents()
        self.assertTrue(qa["pinned"])
        self.assertEqual((closed["state"], closed["queued"]), ("closed", 1))
        t = self.s.schedules()[0]
        self.assertTrue(t["paused"])
        self.assertEqual(t["remaining"], 2)
        self.s.action(dict(action="reopen", sid=dev["sid"]))
        self.until(lambda: self.s.history("dev")[-1]["state"] == "completed")
        self.assertEqual(self.s.agent("dev")["thread"], dev["thread"])
        self.assertGreater(self.s.schedules()[0]["due"], time.time())
        print("close interrupts only confirmed work, persists pin, pauses queue/timer, reopens in place")

    def test_direct_delete(self):
        s = self.s
        sid = s.agent("dev")["sid"]
        delete = dict(action="delete", name="dev", sid=sid, direct=True)
        with self.assertRaises(ValueError):
            s.action(delete, sender="qa")
        with self.assertRaises(ValueError):
            s.action(dict(delete, name="qa"))
        s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        for stale in (None, "different-task"):
            with self.assertRaisesRegex(ValueError, "任务已变化"):
                s.action(dict(delete, id=stale))
        self.assertFalse(s.agent("dev")["closed_at"])
        self.assertEqual(s.history("dev")[0]["state"], "running")
        self.server.release.set()
        self.until(lambda: self.done("dev", 1))
        thread = s.agent("dev")["thread"]
        s.action(dict(action="send", name="dev", text="pending"))
        s.action(dict(action="timer", name="dev", seconds=600, count=1, text="later"))
        self.assertEqual(s.action(delete), {"deleted": sid})
        self.assertFalse(s.schedules())
        self.assertFalse(s.one("SELECT 1 FROM messages WHERE name='dev'"))
        self.assertTrue(list(s.archive.root.glob(".trash/*/agent/manifest.json")))
        with self.assertRaises(ValueError):
            s.native_start(s.client, dict(threadId=thread))
        self.assertNotEqual(s.sessions.create("dev")["sid"], sid)
        with self.assertRaises(ValueError):
            s.action(delete)

    def test_delete_timeout(self):
        s = self.s
        sid = s.agent("dev")["sid"]
        active = s.action(dict(action="send", name="dev", text="hold"))["id"]
        self.until(self.server.started.is_set)
        s.action(dict(action="send", name="dev", text="pending"))
        s.action(dict(action="timer", name="dev", seconds=600, count=1, text="later"))
        with patch.object(s.turn_finished, "wait_for", return_value=False):
            with self.assertRaisesRegex(Conflict, "尚未确认停止"):
                s.action(dict(action="delete", name="dev", sid=sid, direct=True, id=active))
        self.until(lambda: s.history("dev")[0]["state"] == "interrupted")
        s.close()
        self.start_space()
        self.s.tick()
        self.assertTrue(self.s.by_sid(sid)["closed_at"])
        self.assertTrue(self.s.schedules()[0]["paused"])
        self.assertEqual(self.s.history("dev")[1]["state"], "queued")
        self.assertEqual(len(self.server.inputs), 1)
        self.assertEqual(self.s.action(dict(action="delete", name="dev", sid=sid)), {"deleted": sid})

    def test_delete_rollback(self):
        import sqlite3

        s = self.s
        sid = s.agent("dev")["sid"]
        timer = s.action(dict(action="timer", name="qa", seconds=600, count=1, text="later"), sender="dev")
        message = s.action(dict(action="send", name="dev", text="pending"))
        rule = s.triggers.root / (timer["timer_id"] + ".yaml")
        manifest = s.archive.agents / "dev/manifest.json"
        before = rule.read_bytes(), manifest.read_bytes()
        # Abort the final SQL delete after moving both the rule and agent to trash.
        s.db.execute("""CREATE TEMP TRIGGER fail_delete BEFORE DELETE ON agents
                        BEGIN SELECT RAISE(ABORT, 'rollback test'); END""")
        request = dict(action="delete", name="dev", sid=sid, direct=True)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "rollback test"):
            s.action(request)
        self.assertEqual((rule.read_bytes(), manifest.read_bytes()), before)
        self.assertEqual(s.history("dev")[0]["id"], message["id"])
        self.assertEqual(s.schedules()[0]["id"], timer["timer_id"])
        s.db.execute("DROP TRIGGER fail_delete")
        self.assertEqual(s.action(request), {"deleted": sid})
        self.assertFalse(s.schedules())
        self.assertFalse(rule.exists())

    def test_delete_during_reopen(self):
        s = self.s
        sid = s.agent("dev")["sid"]
        s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        active = s.history("dev")[0]["id"]

        def reopen(*args, **kwargs):
            s.action(dict(action="reopen", sid=sid))
            return True

        with patch.object(s.turn_finished, "wait_for", side_effect=reopen):
            with self.assertRaisesRegex(ValueError, "会话已变化"):
                s.action(dict(action="delete", sid=sid, name="dev", direct=True, id=active))
        self.assertFalse(s.by_sid(sid)["closed_at"])
        self.until(lambda: s.history("dev")[0]["state"] == "interrupted")

    def test_fork_delete(self):
        self.server.release.set()
        s = self.s
        source = s.agent("dev")
        fork = {"action": "fork", "name": "dev", "sid": source["sid"], "new_name": "child"}
        delete = {"action": "delete", "name": "dev", "sid": source["sid"]}
        for request in (fork, delete):
            with self.assertRaises(ValueError):
                s.action(request)
        for i in (1, 2):
            s.action({"action": "send", "name": "dev", "text": f"step-{i}"})
            self.until(lambda i=i: self.done("dev", i))
        turn = s.history("dev")[0]["turn"]
        for invalid in ({"last_turn_id": "wrong"}, {"new_name": "qa"}, {"new_name": "../x"}):
            with self.assertRaises(ValueError):
                s.action({**fork, **invalid})
        with self.assertRaises(ValueError):
            s.action(fork, sender="qa")
        timer = s.action({"action": "timer", "name": "dev", "seconds": 600, "count": 1, "text": "future"})
        s.action({"action": "timer", "name": "qa", "seconds": 600, "count": 1, "text": "sent"}, sender="dev")
        s.action({"action": "send", "name": "dev", "text": "pending"})
        s.action({"action": "close", "sid": source["sid"]})
        child = s.action({**fork, "last_turn_id": turn})
        self.assertNotEqual(child["thread"], s.agent("dev")["thread"])
        self.assertEqual([r["body"] for r in s.history("child")], ["step-1"])
        self.assertEqual(s.sessions.fork_points("child")[0]["turn"], turn)
        self.assertNotIn("child", s.terminals)
        s.sessions.rename(source["sid"], "original")
        self.assertEqual(next(a for a in s.agents() if a["name"] == "child")["parent_name"], "original")
        with self.assertRaises(ValueError):
            s.action(delete)
        for request in (delete, fork):
            with self.assertRaises(ValueError):
                s.action({**request, "name": "original"}, sender="qa")
        s.action({**delete, "name": "original"})
        self.assertFalse(s.one("SELECT 1 FROM definitions WHERE id=?", timer["timer_id"]))
        self.assertFalse(s.schedules())
        self.assertFalse(s.one("SELECT 1 FROM messages WHERE name='original'"))
        self.assertTrue(list(s.archive.root.glob(".trash/*/agent/manifest.json")))
        self.assertFalse((s.archive.agents / "original").exists())
        s.close()
        self.start_space()
        s = self.s
        self.assertFalse(s.archive.errors)
        self.assertEqual([r["body"] for r in s.history("child")], ["step-1"])
        s.action({"action": "send", "name": "child", "text": "alternate"})
        self.until(lambda: self.done("child", 2))
        self.assertIn("step-1", self.server.inputs[-1])
        self.assertNotIn("step-2", self.server.inputs[-1])
        self.assertIn("agent name is child", self.server.inputs[-1])
        self.assertNotIn("pending", [m["body"] for m in s.history("child")])
        self.assertNotEqual(s.sessions.create("original")["sid"], source["sid"])
        self.assertIsNone(next(a for a in s.agents() if a["name"] == "child")["parent_name"])

    def test_worker(self):
        self.server.release.set()
        dev = self.s.agent("dev")["sid"]
        create = dict(action="worker", name="helper", owner_sid=self.s.agent("qa")["sid"])
        worker = self.s.action(create, sender="dev")
        self.assertEqual(worker["owner_sid"], dev)
        self.assertIsNone(worker["thread"])
        self.assertIsNone(worker["parent_sid"])
        self.assertEqual(self.s.action(create, sender="dev")["sid"], worker["sid"])
        with self.assertRaises(ValueError):
            self.s.action(create, sender="qa")
        with self.assertRaises(ValueError):
            self.s.action(dict(action="release", name="helper"), sender="qa")

        def delegate(owner, target, text):
            return self.s.action(dict(action="send", name=target, worker=True, text=text,
                                      return_result=True), sender=owner, depth=1)["id"]

        first = delegate("dev", "helper", "first-worker-note")
        self.until(lambda: self.done("helper", 1) and self.done("dev", 1))
        self.assertEqual(self.s.history("dev")[0]["reply_to"], first)
        tid = self.s.agent("helper")["thread"]
        self.s.sessions.rename(dev, "lead")
        self.s.sessions.rename(worker["sid"], "review")
        self.s.action(dict(action="close", sid=worker["sid"]))
        self.s.close()
        self.start_space()
        self.s.action(dict(action="reopen", sid=worker["sid"]))
        self.assertEqual(next(a for a in self.s.agents() if a["name"] == "review")["owner_name"], "lead")
        second = delegate("lead", "review", "second-worker-note")
        self.until(lambda: self.done("review", 2) and self.done("lead", 2))
        self.assertEqual(self.s.history("lead")[-1]["reply_to"], second)
        self.assertEqual(self.s.agent("review")["thread"], tid)
        self.assertTrue(any("first-worker-note" in b and "second-worker-note" in b for b in self.server.inputs))
        child = self.s.action(dict(action="fork", sid=worker["sid"], name="review", new_name="branch"))
        self.assertIsNone(child["owner_sid"])
        self.assertEqual(child["parent_sid"], worker["sid"])
        self.s.action(dict(action="release", name="review"), sender="lead")
        self.assertEqual(self.s.agent("review")["thread"], tid)
        self.assertTrue(self.done("review", 2))
        with self.assertRaises(ValueError):
            delegate("lead", "review", "stale")
        manifest = self.s.archive.agents / "review" / "manifest.json"
        self.assertIsNone(json.loads(manifest.read_text())["owner_sid"])

    def test_worker_portable(self):
        from kokoro.runtime import public_dir

        dev = self.s.agent("dev")["sid"]
        worker = self.s.action(dict(action="worker", owner_sid=dev, name="helper"))
        work = self.work / "worker-transfer"
        work.mkdir()
        self.s.close()
        for name in ("helper", "dev"):
            shutil.copytree(self.s.archive.agents / name, public_dir(work) / "agents" / name)
        self.s = Space(work)
        self.assertFalse(self.s.archive.errors)
        self.assertEqual(self.s.agent("helper")["owner_sid"], dev)
        self.s.action(dict(action="close", sid=dev))
        self.s.action(dict(action="delete", sid=dev, name="dev"))
        self.s.sessions.create("dev")
        self.assertIsNone(next(a for a in self.s.agents() if a["name"] == "helper")["owner_name"])
        with self.assertRaises(ValueError):
            self.s.action(dict(action="release", name="helper"), sender="dev")
        self.s.action(dict(action="release", name="helper", sid=worker["sid"]))
        self.assertIsNone(self.s.agent("helper")["owner_sid"])

    def test_compare_forks(self):
        self.server.release.set()
        s = self.s
        root = s.agent("dev")["sid"]

        def send(name, count):
            s.action(dict(action="send", name=name, text="重复提问"))
            self.until(lambda: self.done(name, count))

        def fork(name, child, turn):
            return s.action(dict(action="fork", sid=s.agent(name)["sid"], name=name, new_name=child,
                                 last_turn_id=turn))["sid"]

        def compare(a, b):
            return s.action(dict(action="compare_forks", sid=a, other_sid=b))

        send("dev", 1)
        send("dev", 2)
        first, second = [m["turn"] for m in s.history("dev")]
        early = fork("dev", "early", first)
        late = fork("dev", "late", second)
        self.assertEqual(compare(root, late)["branches"], [[], []])
        self.assertEqual(compare(early, root)["branches"][1][0]["turn"], second)
        send("early", 2)
        send("late", 3)
        nested = fork("late", "nested", first)
        s.action(dict(action="close", sid=root))
        before = s.db.total_changes
        result = compare(early, late)
        self.assertEqual(s.db.total_changes, before)
        self.assertEqual(result["shared"], 1)
        self.assertEqual(result["point"]["turn"], first)
        left, right = result["branches"]
        self.assertEqual([m["turn"] for m in left], [s.history("early")[-1]["turn"]])
        self.assertEqual([m["turn"] for m in right], [second, s.history("late")[-1]["turn"]])
        self.assertEqual([m["thread"] for m in right], [s.agent("dev")["thread"], s.agent("late")["thread"]])
        self.assertEqual([m["answer"] for m in left + right], ["offline-ok"] * 3)
        self.assertEqual(compare(nested, late)["branches"], [[], right])
        with self.assertRaises(ValueError):
            compare(early, early)
        with self.assertRaises(ValueError):
            s.action(dict(action="compare_forks", sid=early, other_sid=late), sender="qa")
        s.action(dict(action="delete", name="dev", sid=root))
        send("qa", 1)
        s.sessions.rename(s.agent("qa")["sid"], "dev")
        with self.assertRaises(ValueError):
            compare(early, s.agent("dev")["sid"])
        self.assertEqual(compare(early, late), result)
        # Missing private prefixes after migration must fail closed, even for identical text.
        s.close()
        work = self.work / "missing-base"
        work.mkdir()
        from kokoro.runtime import public_dir
        for name in ("early", "late"):
            shutil.copytree(s.archive.agents / name, public_dir(work) / "agents" / name)
        self.s = Space(work)
        with self.assertRaisesRegex(ValueError, "历史不完整"):
            self.s.action(dict(action="compare_forks", sid=early, other_sid=late))

    def test_fork_portable(self):
        from kokoro.runtime import public_dir

        self.server.release.set()
        self.s.action({"action": "send", "name": "dev", "text": "inherited-text"})
        self.until(lambda: self.done("dev", 1))
        sid = self.s.agent("dev")["sid"]
        child = self.s.action({"action": "fork", "name": "dev", "sid": sid, "new_name": "A"})
        self.s.action({"action": "send", "name": "A", "text": "child-text"})
        self.until(lambda: self.done("A", 2))
        self.s.action({"action": "fork", "name": "A", "sid": child["sid"], "new_name": "B"})
        work = self.work / "fork-transfer"
        work.mkdir()
        self.s.close()
        for name in ("B", "A", "dev"):
            shutil.copytree(self.s.archive.agents / name, public_dir(work) / "agents" / name)
        self.s = Space(work)
        self.assertFalse(self.s.archive.errors)
        self.assertEqual(self.s.agent("A")["parent_sid"], sid)
        self.assertEqual([r["body"] for r in self.s.history("B")], ["inherited-text", "child-text"])
        self.s.action({"action": "send", "name": "B", "text": "leaf-text"})
        self.until(lambda: self.done("B", 3))
        for text in ("inherited-text", "child-text", "leaf-text"):
            self.assertIn(text, self.server.inputs[-1])

    def test_workspace_move(self):
        # Exercise the default layout with a real thread and a local fake model.
        self.s.close()
        os.environ.pop("KOKORO_SPACES", None)
        os.environ["HOME"] = str(self.work)
        self.server.release.set()
        project = self.work / "项目 A"
        project.mkdir()
        self.s = Space(project)
        dev = self.s.sessions.create("开发")["sid"]
        self.s.action(dict(action="pin", sid=dev, pinned=True))
        self.s.action(dict(action="send", name="开发", text="before-move"))
        self.until(lambda: self.done("开发", 1))
        thread = self.s.agent("开发")["thread"]
        worker = self.s.action(dict(action="worker", owner_sid=dev, name="助手"))
        self.s.action(dict(action="fork", sid=dev, name="开发", new_name="分叉"))
        (self.s.archive.root / "workspace/report.txt").write_text("ok")
        self.s.close()

        moved = project.rename(self.work / "项目 B")
        self.s = Space(moved)
        self.assertEqual(self.s.archive.root, moved / ".kokoro/shared")
        self.assertEqual((self.s.archive.root / "workspace/report.txt").read_text(), "ok")
        self.assertFalse(self.s.archive.errors)
        self.assertEqual(self.s.by_sid(dev)["thread"], thread)
        self.assertTrue(self.s.by_sid(dev)["pinned"])
        self.assertEqual(self.s.by_sid(worker["sid"])["owner_sid"], dev)
        self.assertEqual(self.s.agent("分叉")["parent_sid"], dev)
        self.assertEqual(self.s.history("分叉")[0]["body"], "before-move")
        self.s.action(dict(action="send", name="开发", text="after-move"))
        self.until(lambda: self.done("开发", 2))
        self.assertIn("before-move", self.server.inputs[-1])
        self.assertIn("after-move", self.server.inputs[-1])
        self.assertEqual(self.s.agent("开发")["thread"], thread)
        self.assertEqual(self.s.client.env["KOKORO_SPACE"], str(self.s.archive.root))
        self.s.close()

        # Finder, cp and normal copytree can lose hard links. A copied workspace
        # must have its own writable native session and never mutate the source.
        clone = self.work / "项目 C"
        shutil.copytree(moved, clone)
        self.s = Space(clone)
        self.assertFalse(self.s.archive.errors)
        self.assertEqual(self.s.load("开发"), thread)
        session = self.s.archive.paths[thread]
        native, = (clone / ".kokoro/state/sessions").rglob("*-" + thread + ".jsonl")
        self.assertTrue(native.samefile(session))
        self.assertFalse(session.samefile(moved / session.relative_to(clone)))
        self.s.close()
        # Reject a genuinely conflicting copy, even if its size is unchanged.
        native.unlink()
        native.write_bytes(b"x" * session.stat().st_size)
        self.s = Space(clone)
        self.assertIn("冲突", self.s.archive.errors["开发"])
        self.assertTrue(native.read_bytes().startswith(b"x"))

    def test_portable(self):
        from kokoro.runtime import public_dir

        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="before-migration"))
        self.until(lambda: self.done("dev", 1))
        agent = self.s.agent("dev")
        self.s.sessions.rename(agent["sid"], "开发")
        src = self.s.archive.agents / "开发"
        self.assertFalse((src.parent / "dev").exists())
        work = self.work / "new-project"
        work.mkdir()
        dest = public_dir(work) / "agents" / "开发"
        self.s.close()
        shutil.copytree(src, dest)
        self.s = Space(work)
        self.assertFalse(self.s.archive.errors)
        for field in ("thread", "sid"):
            self.assertEqual(self.s.agent("开发")[field], agent[field])
        self.assertEqual(self.s.history("开发")[0]["body"], "before-migration")
        self.assertFalse((dest / "auth.json").exists())
        self.assertEqual(json.loads((dest / "state.json").read_text())["status"], "idle")
        session = dest / json.loads((dest / "manifest.json").read_text())["session"]
        self.assertFalse(session.is_symlink())
        self.assertTrue(next((self.s.home / "sessions").rglob("rollout-*.jsonl")).samefile(session))
        self.s.action(dict(action="send", name="开发", text="after-migration"))
        self.until(lambda: self.done("开发", 2))
        self.assertIn("before-migration", self.server.inputs[-1])
        self.assertIn("after-migration", self.server.inputs[-1])
        self.assertIn("offline-ok", self.server.inputs[-1])
        self.s.close()
        self.s = Space(work)
        self.assertEqual(self.s.load("开发"), agent["thread"])
        self.assertIn("after-migration", session.read_text())
        self.assertNotIn("after-migration", next(src.glob("rollout-*.jsonl")).read_text())
        self.assertEqual(
            [json.loads(x)["user"] for x in (dest / "conversation.jsonl").read_text().splitlines()],
            ["before-migration", "after-migration"],
        )
        self.assertEqual(json.loads((dest / "state.json").read_text())["statistics"]["turns"], 2)
        self.assertEqual(json.loads((dest / "state.json").read_text())["usage"]["total_tokens"], 4)
        self.assertTrue((dest.parent.parent / "workspace").is_dir())
        print(
            "folder copy into fresh workdir, index rebuild, unchanged SID/thread, prior context and cold resume"
        )

    def test_invalid_thread_import(self):
        s = self.s
        root = s.archive.agents
        original = json.loads((root / "dev/manifest.json").read_text())
        for i, tid in enumerate(([], {}, 2**80, None), 1):
            name = f"copy{i}"
            (root / name).mkdir()
            manifest = dict(original, name=name, sid=str(i)*32, thread_id=tid)
            (root / name / "manifest.json").write_text(json.dumps(manifest))
        s.archive.scan()
        self.assertEqual(set(s.archive.errors), {"copy1", "copy2", "copy3"})
        self.assertEqual({a["name"] for a in s.agents()}, {"dev", "qa", "copy4"})
        self.assertEqual(s.agent("copy4")["sid"], "4"*32)
        self.assertEqual(json.loads((root / "copy1/manifest.json").read_text())["thread_id"], [])

    def test_bad_copy(self):
        root = self.s.archive.agents
        shutil.copytree(root / "dev", root / "duplicate")
        p = root / "duplicate" / "manifest.json"
        p.write_text(json.dumps(dict(json.loads(p.read_text()), name="duplicate")))
        (root / "broken").mkdir()
        (root / "broken" / "manifest.json").write_text("{")
        self.s.close()
        self.start_space()
        self.assertEqual(set(self.s.archive.errors), {"duplicate", "broken"})
        self.assertEqual(len(self.s.agents()), 2)
        self.assertEqual((root / "broken" / "manifest.json").read_text(), "{")
        print("invalid and duplicate imports did not affect healthy agents")

    def test_file_triggers(self):
        from kokoro.core.archive import write

        self.server.release.set()
        root = self.s.triggers.root
        rule = root / "report.yaml"

        def update(text):
            write(rule, text)
            self.s.triggers.poll(force=True)

        good = "name: report\nwhen: {every: 1s, count: 2}\nthen: {send: dev, message: report}\n"
        update(good)
        self.assertEqual(self.s.schedules()[0]["remaining"], 2)
        update("when: []")
        self.assertTrue(self.s.triggers.errors)
        self.assertFalse(self.s.schedules())
        update(good + "enabled: false\n")
        self.assertFalse(self.s.schedules())
        update(good)
        self.until(lambda: self.done("dev", 1))
        self.s.close()
        self.start_space()
        self.assertEqual(self.s.schedules()[0]["remaining"], 1)
        self.until(lambda: self.done("dev", 2))
        self.s.triggers.poll(force=True)
        self.assertEqual(json.loads((root / "status.json").read_text())["rules"][0]["status"], "completed")
        update("when: {event: turn.completed, agent: dev}\nthen: {send: qa, message: review}")
        write(
            root / "back.yaml", "when: {event: turn.completed, agent: qa}\nthen: {send: dev, message: loop}"
        )
        self.s.triggers.poll(force=True)
        self.s.action(dict(action="send", name="dev", text="run"))
        self.until(lambda: self.done("qa", 1))
        self.assertEqual(len(self.s.history("dev")), 3)
        self.assertEqual(self.s.history("qa")[0]["body"], "review")
        self.assertTrue(any(e["type"] == "trigger.fired" for e in self.s.archive.recent))
        task = self.s.action(dict(action="timer", name="qa", seconds=60, count=1, text="timer"))
        path = root / (task["timer_id"] + ".yaml")
        self.s.sessions.rename(self.s.agent("qa")["sid"], "测试")
        self.assertIn("测试", path.read_text())
        self.s.action(dict(action="cancel", **task))
        self.assertIn("enabled: false", path.read_text())
        self.assertFalse(self.s.schedules())
        print(
            "timer file edit, invalid config pause, cold restart, event dispatch without feedback, rename, cancel"
        )

    def test_trigger_failure_route(self):
        self.server.release.set()
        s = self.s
        rule = dict(
            action="rule",
            request_id="a" * 32,
            when=dict(event="turn.failed", agent="dev"),
            then=dict(send="qa", message="investigate"),
        )
        key = s.action(rule)["id"]
        self.assertEqual(s.action(rule)["id"], key)
        s.action(dict(action="send", name="dev", text="fail-this-request"))
        self.until(lambda: self.done("qa", 1))
        self.assertEqual(s.history("dev")[0]["state"], "failed")
        s.triggers.poll(force=True)
        run = s.triggers.last["rules"][0]["last"]
        self.assertEqual((run["state"], run["message_id"]), ("completed", s.history("qa")[0]["id"]))
        s.action(dict(action="close", sid=s.agent("qa")["sid"]))
        s.action(dict(action="send", name="dev", text="fail-this-request"))
        self.until(lambda: s.history("dev")[-1]["state"] == "failed")
        s.triggers.poll(force=True)
        self.assertIn("已关闭", s.triggers.last["rules"][0]["last"]["error"])
        self.assertEqual(len(s.history("qa")), 1)

    def test_watch_workspace(self):
        self.server.release.set()
        folder = self.s.archive.root / "workspace"
        file = folder / "汇总.json"
        file.write_text("old")
        (folder / "link").symlink_to(self.work)

        def watch(path):
            return self.s.action(
                dict(
                    action="rule",
                    request_id="c" * 32,
                    when=dict(file=path),
                    then=dict(send="qa", message="check"),
                )
            )

        for invalid in ["../events", str(file), "link/private", "", "."]:
            with self.assertRaises(ValueError):
                watch(invalid)
        key = watch(file.name)["id"]

        def rule():
            self.s.triggers.poll(force=True)
            return self.s.triggers.last["rules"][0]

        def toggle(enabled, **kwargs):
            self.s.action(dict(action="toggle", id=key, enabled=enabled, **kwargs))

        self.assertNotIn("last", rule())
        toggle(False)
        file.write_text("skip")
        self.assertEqual(rule()["status"], "disabled")
        toggle(True)
        self.assertNotIn("last", rule())
        self.s.close()
        file.write_text("new")
        self.start_space()
        file.write_text("writing")
        self.assertNotIn("last", rule())
        file.write_text("complete")
        self.until(lambda: self.done("qa", 1))
        run = rule()["last"]
        self.assertEqual(run["state"], "completed")
        file.write_text("feedback")
        self.s.close()
        self.start_space()
        self.assertEqual(rule()["last"], run)
        toggle(True, rearm=run["message_id"])
        with self.assertRaises(ValueError):
            toggle(True, rearm=run["message_id"])
        self.assertNotIn("last", rule())
        sid = self.s.agent("qa")["sid"]
        self.s.action(dict(action="close", sid=sid))
        file.write_text("change while closed")
        self.assertEqual(rule()["status"], "paused")
        self.s.sessions.rename(sid, "复核")
        self.s.action(dict(action="reopen", sid=sid))
        self.until(lambda: self.done("复核", 2))
        self.assertEqual(len(self.s.history("复核")), 2)

    def test_restart_rule(self):
        path = self.s.triggers.root / "restart.yaml"
        path.write_text("when: {event: agent.crashed, agent: dev}\nthen: {restart: dev}")
        self.s.triggers.poll(force=True)
        self.s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        tid = self.s.agent("dev")["thread"]
        old = self.s.client.process
        old.kill()
        old.wait(timeout=5)
        self.until(lambda: "dev" in self.s.terminals)
        self.assertNotEqual(old.pid, self.s.client.process.pid)
        self.assertEqual(self.s.agent("dev")["thread"], tid)
        self.assertEqual(self.s.history("dev")[0]["state"], "unknown")
        self.assertEqual(len(self.server.inputs), 1)
        print("crash rule restores terminal once, no in-flight replay")

    def test_capture(self):
        import runpy

        reader = PROJECT / "shared/skills/kokoro-space/scripts/read_capture.py"
        requests = runpy.run_path(str(reader))["requests"]

        self.s.close()
        self.s = Space(self.work, capture=True)
        self.server.release.set()
        for n in (1, 2):
            for name in ("dev", "qa"):
                self.s.action(dict(action="send", name=name, text=f"secret-{name}-{n}"))
            self.until(lambda: all(self.done(name, n) for name in ("dev", "qa")))
        for name in ("dev", "qa"):
            folder = self.s.archive.agents / name / "capture"
            self.wait_for(
                lambda: (
                    (folder / "index.jsonl").is_file()
                    and len((folder / "index.jsonl").read_text().splitlines()) == 2
                )
            )
            index = [json.loads(line) for line in (folder / "index.jsonl").read_text().splitlines()]
            self.assertIn(
                b"response.completed",
                subprocess.check_output([sys.executable, reader, folder, index[0]["id"], "--response"]),
            )
            responses = [json.loads(line) for line in (folder / "responses.jsonl").read_text().splitlines()]
            recovered = list(requests(folder / "requests.jsonl"))
            self.assertEqual([k for k, _, _ in recovered], [r["id"] for r in responses])
            self.assertEqual([m["turn"] for m in self.s.history(name)], [r["turn_id"] for r in index])
            self.assertTrue(all(r["complete"] and r["status"] == 200 for r in index))
            self.assertTrue(all("response.completed" in r["body"] for r in responses))
            for _, body, _ in recovered:
                self.assertIn(json.loads(body), [json.loads(b) for b in self.server.inputs])
                self.assertIn(f"secret-{name}-", body)
            self.assertLess(
                (folder / "requests.jsonl").stat().st_size,
                sum(len(body.encode()) for _, body, _ in recovered),
            )
        print("concurrent Responses capture, full SSE, reversible deduplication, thread and turn attribution")

    def test_isolation(self):
        other = Space(self.work / "home")
        try:
            peer = other.sessions.create("dev")
            self.assertNotEqual(self.s.agent("dev")["sid"], peer["sid"])
            with self.assertRaises(ValueError):
                other.action(dict(action="send", name="qa", text="must not route"))
            self.assertEqual(len(other.agents()), 1)
        finally:
            other.close()

    def test_api_errors(self):
        from urllib.error import HTTPError

        from kokoro.tui.attach import api_client
        from kokoro.web.server import browser_url

        url = browser_url(f"http://127.0.0.1:{self.http.server_port}", self.http.access)
        api = api_client(url, self.work)
        sid = self.s.agent("dev")["sid"]
        invalid_goal = dict(objective="检查间隔", count=1, patrol=dict(minutes=0))
        for action, args, status, code in [
            ("decision", dict(sid=sid, name="watch", goal=invalid_goal), 400, "invalid_request"),
            ("goal-check", dict(sid="missing"), 404, "session_missing"),
            ("goal-check", dict(sid=sid), 409, "conflict"),
            ("delete", dict(sid=sid, name="dev"), 409, "conflict"),
            ("create", dict(name="bad/path"), 400, "invalid_request"),
            ("state", dict(sid="missing"), 404, "session_missing"),
            ("rename", dict(sid=sid, name="old", new_name="new"), 409, "conflict"),
        ]:
            with self.subTest(action=action), self.assertRaises(ValueError) as caught:
                api(action, **args)
            self.assertEqual(caught.exception.__cause__.code, status)
            self.assertEqual(caught.exception.code, code)
        with patch.object(self.s, "action", side_effect=RuntimeError("private detail")), \
                patch("traceback.print_exc") as logged, self.assertRaises(ValueError) as caught:
            api("list")
        self.assertIsInstance(caught.exception.__cause__, HTTPError)
        self.assertEqual(caught.exception.__cause__.code, 500)
        self.assertNotIn("private detail", str(caught.exception))
        logged.assert_called_once()
        from kokoro.infra.app_server import AppServerRpcError

        refusal = AppServerRpcError("thread/read", -32000, "private detail")
        with patch.object(self.s, "action", side_effect=refusal), patch("traceback.print_exc"), \
                self.assertRaises(ValueError) as caught:
            api("list")
        self.assertEqual(caught.exception.__cause__.code, 502)
        self.assertIn("thread/read", str(caught.exception))
        self.assertNotIn("private detail", str(caught.exception))
        self.assertIn("agents", api("list"))

    def test_web_version(self):
        from urllib.error import HTTPError

        from kokoro.tui.attach import api_client
        from kokoro.web.server import WEB_FILES, WEB_VERSION, browser_url

        url = f"http://127.0.0.1:{self.http.server_port}"
        self.http.access = "test-only"
        with self.assertRaises(HTTPError) as rejected:
            api_client(url, self.work)("web-version")
        self.assertEqual(rejected.exception.code, 403)
        api = api_client(browser_url(url, self.http.access), self.work)
        with patch("kokoro.web.build.revision", side_effect=AssertionError("Git queried again")):
            result = api("web-version")
            self.assertEqual(result["version"], WEB_VERSION)
            self.assertTrue(result["backend_match"])
            self.assertEqual(set(result["page"]), set(WEB_FILES))
            self.assertNotIn(str(PROJECT), json.dumps(result))
            self.assertNotIn(self.http.access, json.dumps(result))
            self.assertNotIn(self.http.bridge["token"], json.dumps(result))
            with patch.dict(WEB_FILES, {"/": self.work / "missing"}):
                self.assertIsNone(api("web-version")["page"])
            with patch.object(self.http.build, "start", None):
                self.assertIsNone(api("web-version")["backend_match"])
            self.assertEqual(result, api("web-version"))

    def test_web_refresh(self):
        first = self.s.snapshot("dev", panel="")
        version = first["history_version"]
        self.assertFalse(first["events"] or first["activity"])
        self.assertTrue(self.s.snapshot(None, panel="events")["events"])
        self.assertIn("dev", self.s.snapshot(None, panel="members")["activity"])
        self.assertIsNone(self.s.snapshot("dev", history_version=version)["messages"])
        self.assertEqual(self.s.snapshot("qa", history_version=version)["messages"], [])

        self.s.action({"action": "send", "name": "dev", "text": "hold"})
        self.until(self.server.started.is_set)
        active = self.s.snapshot("dev", history_version=version)
        turn = active["messages"][0]["turn"]
        delivery.handle_event(self.s, {"method": "item/agentMessage/delta", "params": {"turnId": turn, "delta": "partial"}})
        update = self.s.snapshot("dev", history_version=active["history_version"])
        self.assertTrue(update["messages"][0]["output"].endswith("partial"))
        self.server.release.set()
        self.until(lambda: self.done("dev", 1))
        done = self.s.snapshot("dev", history_version=version)
        self.assertEqual(done["messages"][0]["state"], "completed")
        self.assertIsNone(self.s.snapshot("dev", history_version=done["history_version"])["messages"])

    def test_replies(self):
        s = self.s
        index = s.replies

        def start(key, name="dev", sender="user", auto=False):
            with s.db:
                s.enqueue(key, name, sender, "private prompt", None, 0, auto=auto)
                s.db.execute("UPDATE messages SET state='running',turn=id WHERE id=?", (key,))

        def finish(key, text=None, status="completed"):
            items = [dict(type="agentMessage", phase="commentary", text="private progress")]
            if text:
                items.append(dict(type="agentMessage", phase="final_answer", text=text))
            delivery.handle_event(s, dict(method="turn/completed", params=dict(turn=dict(id=key, status=status, items=items))))

        start("slow")
        start("fast", "qa", "dev", auto=True)
        finish("fast", "same")
        pending = s.one("SELECT id,state FROM messages WHERE reply_to='fast'")
        self.assertEqual(pending["state"], "queued")
        self.assertEqual(len(index.summary(None)["items"]), 1)
        s.action(dict(action="drop", name="dev", id=pending["id"]))
        finish("slow", "same")
        finish("slow", "duplicate")
        for status in ("completed", "failed", "interrupted"):
            start(status)
            finish(status, None if status == "completed" else "partial", status)
        report = index.summary(None)
        self.assertEqual([r["source"] for r in report["items"]], ["user", "peer"])
        self.assertEqual([r["preview"] for r in report["items"]], ["same", "same"])
        self.assertNotIn("private", str(report))
        self.assertNotIn("items", index.summary(report["version"]))
        seq = report["items"][0]["seq"]
        self.assertFalse(any(m.get("focus") for m in s.snapshot("qa", reply=seq)["messages"]))
        with s.db:
            for i in range(101):
                s.enqueue(str(i), "dev", "user", "later", None, 0)
        page = s.snapshot("dev", reply=seq)
        first = page["messages"][0]
        self.assertEqual((first["id"], first["output"], first["focus"]), ("slow", "same", seq))
        self.assertTrue(first["earlier"])
        self.assertEqual(len(page["messages"]), 101)
        self.assertIsNone(s.snapshot("dev", reply=seq, history_version=page["history_version"])["messages"])
        self.assertNotIn("focus", s.snapshot("dev", history_version=page["history_version"])["messages"][0])
        for i in range(52):
            start(f"answer-{i}")
            finish(f"answer-{i}", "x" * 500)
        items = index.summary(None)["items"]
        self.assertEqual(len(items), 50)
        self.assertEqual(len(items[0]["preview"]), 161)

    def test_reply_upgrade(self):
        self.server.release.set()
        self.s.action(dict(action="send", name="qa", text="existing"))
        self.until(lambda: self.done("qa", 1))
        scope = self.s.replies.scope
        # Simulate upgrading a database without the index, then a normal restart.
        self.s.db.execute("DROP TABLE replies")
        self.s.close()
        self.start_space()
        report = self.s.replies.summary(None)
        self.assertEqual(report["scope"], scope)
        self.assertEqual([r["preview"] for r in report["items"]], ["offline-ok"])
        self.s.close()
        self.start_space()
        self.assertEqual(self.s.replies.summary(None)["items"], report["items"])
        sid = self.s.agent("qa")["sid"]
        self.s.action(dict(action="close", sid=sid))
        self.s.action(dict(action="delete", sid=sid, name="qa"))
        self.assertNotEqual(self.s.sessions.create("qa")["sid"], sid)
        self.assertFalse(self.s.replies.summary(None)["items"])
        other = self.work / "another"
        other.mkdir()
        second = Space(other)
        self.addCleanup(second.close)
        self.assertNotEqual(second.replies.scope, scope)

    def test_network(self):
        from urllib.request import ProxyHandler, Request, build_opener

        def network():
            req = Request(
                f"http://127.0.0.1:{self.http.server_port}/api",
                b'{"action":"state","panel":"network","flow":true}',
                {"X-KoKoRo": "1", "Content-Type": "application/json", "X-Space-Key": self.http.access},
            )
            with build_opener(ProxyHandler({})).open(req) as res:
                return json.load(res)["flow"]

        with self.s.db:
            self.s.enqueue("early", "qa", "dev", "check", None, 1, auto=True)
            for i in range(45):
                self.s.enqueue(str(i), "dev", "qa", "done", None, 1)
            self.s.db.execute("UPDATE messages SET state='completed' WHERE name='dev'")
            self.s.enqueue("private", "qa", "user", "direct input", None, 0)
            self.s.enqueue("timer", "qa", "dev", "scheduled", "rule", 1)
        rows = network()
        self.assertEqual(len(rows), 41)
        self.assertEqual(rows[0]["id"], "44")
        self.assertEqual(rows[-1]["id"], "early")
        self.assertFalse(rows[-1]["answered"])
        with self.s.db:
            self.s.enqueue("reply", "dev", "qa", "ready", None, 2, reply_to="early")
        rows = network()
        self.assertTrue(rows[-1]["answered"])
        self.assertEqual(rows[0]["reply_to"], "early")
        self.assertEqual(len(rows), 41)

    def test_board(self):
        from urllib.error import HTTPError
        from urllib.request import ProxyHandler, Request, build_opener

        url = f"http://127.0.0.1:{self.http.server_port}"
        opener = build_opener(ProxyHandler({}))

        def link():
            req = Request(
                url + "/api",
                b'{"action":"state"}',
                {"X-KoKoRo": "1", "Content-Type": "application/json", "X-Space-Key": self.http.access},
            )
            with opener.open(req) as res:
                return json.load(res)["board"]

        self.http.access = "private"
        with self.assertRaises(HTTPError) as denied:
            opener.open(
                Request(
                    url + "/api", b'{"action":"list"}', {"X-KoKoRo": "1", "Content-Type": "application/json"}
                )
            )
        self.assertEqual(denied.exception.code, 403)
        self.assertIsNone(link())
        page = self.s.archive.root / "workspace/绘心/index.html"
        page.parent.mkdir()
        page.write_text("first")
        board = url + link()
        for content in ("first", "updated"):
            page.write_text(content)
            with opener.open(board) as res:
                self.assertEqual(res.read().decode(), content)
                self.assertIn("sandbox allow-scripts;", res.headers["Content-Security-Policy"])
                self.assertNotIn("allow-same-origin", res.headers["Content-Security-Policy"])
        page.unlink()
        page.symlink_to(self.s.archive.agents / "dev/manifest.json")
        self.assertIsNone(link())
        for path in (board, board + "/../manifest.json", url + "/board/unknown"):
            with self.assertRaises(HTTPError) as denied:
                opener.open(path)
            self.assertEqual(denied.exception.code, 404)

    def test_attach(self):
        import pty
        import signal
        import termios

        cmd = [PROJECT / "nightly.sh", "web"]
        work = self.work / "headless"
        work.mkdir()

        def web(action):
            return subprocess.check_output([*cmd, action, "-C", work], text=True, timeout=10)

        self.addCleanup(web, "stop")
        master, slave = pty.openpty()
        self.addCleanup(os.close, slave)
        self.addCleanup(os.close, master)
        original = termios.tcgetattr(slave)
        termios.tcsetwinsize(slave, (32, 96))
        for attempt in range(2):
            self.proc = subprocess.Popen(
                [*cmd, "attach", "dev", "-C", work, "--port", "0"],
                stdin=slave,
                stdout=slave,
                stderr=slave,
            )
            self.addCleanup(self.proc.wait, 5)
            self.addCleanup(self.proc.terminate)
            self.fd, self.buf = master, b""
            self.wait_for(lambda: self.drain(0.2) or b"OpenAI Codex" in self.buf, 10)
            self.assertIn("dev\tidle\tattached", web("agents"))
            termios.tcsetwinsize(slave, (36, 102 + attempt))
            self.proc.send_signal(signal.SIGWINCH)
            self.drain(0.25)
            os.write(master, b"\x11")
            self.assertEqual(self.proc.wait(5), 0)
            restored = termios.tcgetattr(slave)
            # Darwin marks pending input for reprocessing when ICANON returns.
            if sys.platform == "darwin":
                restored[3] &= ~termios.PENDIN
            self.assertEqual(restored, original)
            self.assertEqual(web("agents").strip(), "dev\tidle\tbackground")

    def test_tui_tree(self):
        import asyncio
        from copy import deepcopy

        from textual.widgets import Static

        from kokoro.tui.dashboard import Dashboard, agent_tree

        app = Dashboard(f"http://127.0.0.1:{self.http.server_port}", self.work)
        template = self.s.agents()[0]
        agents = []

        def add(sid, parent=None, **fields):
            row = dict(template, sid=sid, name=sid, parent_sid=parent)
            row["parent_name"] = next((a["name"] for a in agents if a["sid"] == parent), None)
            row.update(fields)
            agents.append(row)
            return row

        add("other", terminal="exited")
        add("root", terminal="attached")
        add("plain", owner_sid="root", owner_name="root")
        add("branch", "root", terminal="background", state="running")
        leaf = add("leaf", "branch", name="中文" * 30, pinned=True)
        add("sibling", "branch")
        add("orphan", "missing")
        add("closed", "root", closed_at=1, state="closed")
        add("archived", "closed", closed_at=1, state="closed")

        def api(action, **fields):
            if action == "fork":
                return add("new", fields["sid"])
            self.assertEqual(action, "list")
            return {"agents": deepcopy(agents), "timers": []}

        app.api = api

        def visible():
            return [o.id for o in app.rows.options]

        async def check():
            async with app.run_test(size=(80, 22)) as pilot:
                async def press(*keys):
                    await pilot.press(*keys)
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    self.assertEqual(app.rows.highlighted_option.id, app.current["sid"])

                await press()
                self.assertEqual(
                    visible(),
                    ["root", "branch", "leaf", "sibling", "plain", "other", "orphan", "closed", "archived"],
                )
                self.assertIn("运行任务 1 · 终端 2", app.query_one("#brand", Static).content.plain)
                await pilot.resize_terminal(36, 15)
                await press("right", "right")
                title = app.rows.highlighted_option.prompt
                self.assertIn("│ ├─◆ 中文", title.plain)
                self.assertIn("…", title.plain)
                self.assertLessEqual(title.cell_len, 31)
                await press("backspace", "left")
                self.assertEqual(app.current["sid"], "branch")
                self.assertNotIn("leaf", visible())
                await press("left")
                self.assertEqual(app.current["sid"], "root")
                await press("right", "tab", "tab")
                self.assertIn("▸", app.rows.highlighted_option.prompt.plain)
                leaf.update(pinned=False, name="重命名")
                app.poll()
                await press()
                self.assertEqual(visible()[:4], ["other", "root", "plain", "branch"])
                self.assertEqual(app.current["sid"], "branch")
                self.assertNotIn("leaf", visible())
                await press("right")
                self.assertIn("leaf", visible())
                await press("left")
                app.request("fork", sid="branch")
                await press()
                self.assertEqual(app.current["sid"], "new")
                self.assertIn("leaf", visible())
                await pilot.resize_terminal(80, 22)
                await press("end", "left")
                self.assertEqual(app.current["sid"], "closed")
                self.assertIn("← root", app.rows.highlighted_option.prompt.plain)
                await press("backspace")
                self.assertEqual(app.current["sid"], "root")
                await press("right")
                self.assertIn("Worker", app.rows.highlighted_option.prompt.plain)
                await press("backspace")
                self.assertEqual(app.current["sid"], "root")
                await press("end", "up", "up", "backspace")
                self.assertEqual(app.current["sid"], "orphan")
                self.assertIn("来源已移除", app.rows.highlighted_option.prompt.plain)

        asyncio.run(check())
        add("a", "b")
        add("b", "a")
        self.assertCountEqual(
            [a["sid"] for a, _, _ in agent_tree(agents, set(), None)], [a["sid"] for a in agents]
        )

    def test_tui_search(self):
        import asyncio
        from copy import deepcopy

        from textual.widgets import Static

        from kokoro.tui.dashboard import Dashboard

        app = Dashboard(f"http://127.0.0.1:{self.http.server_port}", self.work)
        template = self.s.agents()[0]
        agents = [
            dict(template, sid="root", name="开发"),
            dict(template, sid="worker", name="检查", owner_sid="root", owner_name="开发"),
            dict(template, sid="fork", name="验收Qa", parent_sid="worker", parent_name="检查"),
            dict(template, sid="other", name="无关"),
            dict(template, sid="second", name="验收QA二-窄屏终端", owner_sid="other", owner_name="无关"),
            dict(template, sid="before", name="开始"),
        ]

        def api(action, **fields):
            self.assertEqual(action, "list")
            return {"agents": deepcopy(agents), "timers": []}

        app.api = api
        join = self.enterContext(patch("kokoro.tui.dashboard.join"))
        self.enterContext(patch.object(app, "suspend"))

        async def check():
            async with app.run_test(size=(80, 24)) as pilot:
                async def press(*keys):
                    await pilot.press(*keys)
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    if app.search.display:
                        self.assertIs(app.focused, app.search)
                    if app.current:
                        self.assertEqual(app.rows.highlighted_option.id, app.current["sid"])

                await press()
                self.assertIn("/", str(app.query_one("#keys", Static).content))
                await press("right", "left", "left", "left", "end")
                self.assertEqual(app.folded, {"root", "worker"})
                await press("slash", "验", "收", "q", "a")
                self.assertEqual(
                    [o.id for o in app.rows.options], ["root", "worker", "fork", "other", "second"]
                )
                self.assertIn("Worker", app.rows.options[1].prompt.plain)
                self.assertIn("Fork", app.rows.options[2].prompt.plain)
                await pilot.resize_terminal(40, 16)
                await pilot.pause()
                self.assertIn("验收Qa", app.rows.options[2].prompt.plain)
                self.assertIn("窄屏终端", app.rows.options[4].prompt.plain)
                await pilot.resize_terminal(80, 24)
                self.assertEqual(app.current["sid"], "fork")
                await press("down")
                self.assertEqual(app.current["sid"], "second")
                await press("up")
                self.assertEqual(app.current["sid"], "fork")
                await press("shift+tab", "x", "d", "n", "p", "r", "t", "f", "q", "down", "enter")
                self.assertEqual(app.search.value, "验收qaxdnprtfq")
                self.assertIsNone(app.current)
                self.assertIsNone(app.rows.highlighted_option)
                self.assertIn("没有匹配", str(app.query_one("#empty", Static).content))
                join.assert_not_called()
                await press("escape")
                self.assertFalse(app.search.display)
                self.assertEqual(app.folded, {"root", "worker"})
                self.assertEqual(app.current["sid"], "before")
                await press("slash", "检")
                self.assertEqual(app.current["sid"], "worker")
                self.assertEqual([o.id for o in app.rows.options], ["root", "worker"])
                await press("backspace", "q", "a", "down")
                self.assertEqual(app.current["sid"], "second")
                agents.reverse()
                app.poll()
                await press()
                self.assertEqual(app.current["sid"], "second")
                self.assertEqual(app.rows.highlighted, 1)
                await press("enter")
                join.assert_called_once_with(app.address, app.api, "second")
                join.reset_mock()
                await press("slash", "q", "a")
                agents[1]["name"] = "已改名"
                app.poll()
                await press()
                await press("enter")
                self.assertIsNone(app.current)
                join.assert_not_called()
                await press("down", "enter")
                join.assert_called_once_with(app.address, app.api, "fork")
                self.assertFalse(app.search.display)
                self.assertEqual(app.current["sid"], "fork")
                self.assertIs(app.focused, app.rows)
                await press("slash", "q", "tab", "slash")
                self.assertEqual(app.page, "timers")
                self.assertFalse(app.search.display)
                await press("tab")
                self.assertEqual(app.current["sid"], "fork")

        asyncio.run(check())

    def test_tui_search_input(self):
        import asyncio

        from textual.events import Key
        from textual.widgets import Static

        from kokoro.tui.dashboard import Dashboard

        app = Dashboard(f"http://127.0.0.1:{self.http.server_port}", self.work)
        template = self.s.agents()[0]
        agents = [
            dict(template, sid="c", name="文档QA-01"),
            dict(template, sid="d", name="文档Qa-02"),
            dict(template, sid="e", name="文档qa-03"),
        ]
        app.api = lambda action: {"agents": agents.copy(), "timers": []}
        join = self.enterContext(patch("kokoro.tui.dashboard.join"))
        self.enterContext(patch.object(app, "suspend"))

        async def check():
            async with app.run_test(size=(80, 24)) as pilot:
                async def refresh():
                    app.poll()
                    await app.workers.wait_for_complete()
                    await pilot.pause()

                await refresh()
                for keys, delayed, sid in (
                    (("a", "down"), False, "d"),
                    (("a", "down"), True, "d"),
                    (("down", "a"), False, "c"),
                    (("a", "backspace", "down"), False, "d"),
                ):
                    await pilot.press("slash", "文", "档", "Q")
                    # One terminal read. Pilot.press would drain messages between keys.
                    for key in keys:
                        app.post_message(Key(key, key if len(key) == 1 else None))
                    if delayed:
                        await pilot.pause()
                        self.assertEqual(app.rows.highlighted_option.id, sid)
                    app.post_message(Key("enter", None))
                    await pilot.pause()
                    join.assert_called_once_with(app.address, app.api, sid)
                    join.reset_mock()

                await pilot.press("slash", "文", "档", "Q", "a", "-", "0", "2")
                self.assertEqual(app.current["sid"], "d")
                old = agents.pop(1)
                for replacement in (None, "new", "newer"):
                    if replacement:
                        agents[:] = [dict(old, sid=replacement)]
                    await refresh()
                    await pilot.press("enter")
                    self.assertIsNone(app.current)
                    self.assertIsNone(app.rows.highlighted_option)
                    self.assertIn("重新选择", str(app.query_one("#detail", Static).content))
                    join.assert_not_called()
                app.post_message(Key("enter", None))
                app.post_message(Key("down", None))
                await pilot.pause()
                join.assert_not_called()
                self.assertEqual(app.current["sid"], "newer")
                await pilot.press("enter")
                join.assert_called_once_with(app.address, app.api, "newer")

                join.reset_mock()
                await pilot.press("slash", "文")
                agents[0] = dict(old, sid="last")
                await refresh()
                self.assertIsNone(app.current)
                await pilot.press("档", "enter")
                join.assert_called_once_with(app.address, app.api, "last")

        asyncio.run(check())

    def test_tui_fork(self):
        import asyncio

        from textual.widgets import Input, Select

        from kokoro.tui.dashboard import Dashboard, Dialog
        from kokoro.web.server import browser_url

        self.server.release.set()
        for count in (1, 2):
            self.s.action({"action": "send", "name": "dev", "text": f"[demo] {count}"})
            self.until(lambda count=count: self.done("dev", count))
        first, latest = self.s.history("dev")
        url = browser_url(f"http://127.0.0.1:{self.http.server_port}", self.http.access)
        app = Dashboard(url, self.work)

        async def check():
            async with app.run_test(size=(42, 15)) as pilot:
                async def press(*keys):
                    await pilot.press(*keys)
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()

                await press()
                parent = app.current["sid"]
                await press("f")
                self.assertEqual(app.screen.query_one(Select).value, latest["turn"])
                app.screen.query_one(Input).value = "实验"
                await press("tab", "enter", "down", "enter")
                self.assertEqual(app.screen.query_one(Select).value, first["turn"])
                await press("tab", "enter")
                self.assertEqual(app.current["name"], "实验")
                self.assertEqual(app.current["parent_sid"], parent)
                self.assertEqual(app.rows.highlighted, 1)
                self.assertIn("└─实验", app.rows.highlighted_option.prompt.plain)
                self.assertIn("未启动", app.rows.highlighted_option.prompt.plain)
                self.assertEqual([m["body"] for m in self.s.history("实验")], [first["body"]])
                await press("d")
                self.assertIsInstance(app.screen, Dialog)
                await press("escape")
                self.assertFalse(app.current["closed_at"])
                self.assertEqual(app.current["name"], "实验")
                await press("d", "enter")
                self.assertEqual([a["name"] for a in app.data["agents"]], ["dev", "qa"])

        asyncio.run(check())

    def test_tui(self):
        import asyncio

        from textual.widgets import Input

        from kokoro.tui.dashboard import Dashboard, Dialog, duration
        from kokoro.web.server import browser_url

        url = browser_url(f"http://127.0.0.1:{self.http.server_port}", self.http.access)
        app = Dashboard(url, self.work)

        async def check():
            async with app.run_test(size=(86, 24)) as pilot:

                async def sync():
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()

                await sync()
                self.assertEqual(app.current["name"], "dev")
                await pilot.press("down", "p")
                await sync()
                self.assertEqual(app.current["name"], "qa")
                self.assertTrue(self.s.agent("qa")["pinned"])
                self.assertEqual(app.rows.highlighted, 0)
                # A highlight from the pre-dialog list can arrive during the refresh.
                api = app.api

                def delayed_highlight(action, **fields):
                    if action == "list":
                        rows = app.rows
                        event = rows.OptionHighlighted(rows, rows.highlighted_option, rows.highlighted)
                        app.call_from_thread(app.on_option_list_option_highlighted, event)
                    return api(action, **fields)

                with patch.object(app, "api", delayed_highlight):
                    await pilot.press("n", "q", "a", "2", "enter")
                    await sync()
                self.assertEqual(app.current["name"], "qa2")
                sid = app.current["sid"]
                self.s.sessions.rename(sid, "验证")
                app.poll()
                await sync()
                self.assertEqual(app.current["name"], "验证")
                await pilot.press("t")
                self.assertIsInstance(app.screen, Dialog)
                fields = list(app.screen.query(Input))
                fields[0].value = "2h"
                await pilot.press("tab")
                self.assertIs(app.focused, fields[1])
                fields[1].value = "3"
                await pilot.press("enter")
                fields[2].value = "整理状态 [demo]"
                await pilot.press("enter")
                await sync()
                await pilot.press("tab")
                await sync()
                self.assertEqual(app.current["seconds"], 7200)
                self.assertEqual(app.current["remaining"], 3)
                self.assertEqual(duration(app.current["seconds"]), "2时")
                await pilot.resize_terminal(42, 15)
                await pilot.press("x", "escape")
                self.assertEqual(len(self.s.schedules()), 1)
                await pilot.press("x", "enter")
                await sync()
                self.assertEqual(self.s.schedules(), [])
                await pilot.press("tab", "x", "enter")
                await sync()
                self.assertEqual(app.current["state"], "closed")
                await pilot.press("enter")
                await sync()
                self.assertEqual(app.current["state"], "idle")
                self.assertEqual(app.current["sid"], sid)
                app.request("rename", sid=sid, name="验证", new_name="qa")
                await sync()
                self.assertTrue(app.online)
                self.assertEqual(app.current["name"], "验证")

        asyncio.run(check())

    def test_tui_terminal(self):
        import pty
        import termios

        from kokoro.tui.attach import api_client

        work = self.work / "dashboard"
        work.mkdir()
        cmd = [PROJECT / "nightly.sh"]
        self.addCleanup(subprocess.run, [*cmd, "web", "stop"], cwd=work, timeout=15)
        master, slave = pty.openpty()
        self.addCleanup(os.close, slave)
        self.addCleanup(os.close, master)
        termios.tcsetwinsize(slave, (24, 80))
        self.proc = subprocess.Popen(
            [*cmd, "tui", "--port", "0"],
            cwd=work,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor"),
        )
        self.addCleanup(self.proc.wait, 5)
        self.addCleanup(self.proc.terminate)
        self.fd, self.buf = master, b""

        def expect(label):
            self.wait_for(lambda: self.drain(0.12) or label.encode() in self.buf, 10)
            self.buf = b""

        expect("已连接")
        self.send("n")
        expect("新建会话")
        self.send("dev")
        self.drain(0.15)
        self.send("\r")
        expect("未启动")
        url = subprocess.check_output([*cmd, "web", "status"], cwd=work, text=True).strip()
        api = api_client(url, work)
        self.send("/qxd")
        expect("没有匹配")
        self.send("\x15DEV")
        expect("命中 1")
        self.send("\r")
        expect("OpenAI Codex")
        self.drain(0.3)
        self.send("background-test")
        self.drain(0.35)
        self.send("\r")
        self.wait_for(lambda: self.drain(0.1) or self.server.started.is_set())
        agent = api("list")["agents"][0]
        self.assertEqual(agent["state"], "running")
        # The former shortcut must pass through without detaching.
        self.send("\x1d\x1b[93;5u\x1b[27;5;93~")
        self.drain(0.25)
        self.assertEqual(api("list")["agents"][0]["terminal"], "attached")
        # VS Code's xterm.js can send CSI-u key-down and key-up separately.
        self.send("\x1b[113;")
        time.sleep(0.005)
        self.send("5u")
        time.sleep(0.005)
        self.send("\x1b[113;5:3u")
        expect("KoKoRo")
        self.wait_for(lambda: api("list")["agents"][0]["terminal"] == "background")
        self.assertEqual(api("list")["agents"][0]["state"], "running")
        self.server.release.set()
        self.wait_for(lambda: api("list")["agents"][0]["state"] == "idle")
        for detach in ("\x11", "\x1b[27;5;113~", "\x1b[113;5:1u", "\x11q"):
            self.send("\r")
            expect("offline-ok")
            self.assertEqual(api("list")["agents"][0]["thread"], agent["thread"])
            self.drain(0.3)
            self.send(detach)
            expect("KoKoRo")
            self.drain(0.35)
        self.send("q")
        self.assertEqual(self.proc.wait(6), 0)
        result = subprocess.check_output([*cmd, "web", "agents"], cwd=work, text=True)
        self.assertEqual(result.strip(), "dev\tidle\tbackground")

    def test_launcher(self):
        import socket
        from concurrent.futures import ThreadPoolExecutor

        work = self.work / "launcher"
        work.mkdir()
        cmd = [PROJECT / "nightly.sh"]
        env = dict(os.environ, KOKORO_NO_BROWSER="1")
        self.addCleanup(subprocess.run, [*cmd, "web", "stop"], env=env, cwd=work, timeout=15)

        def run(*args):
            return subprocess.check_output([*cmd, *args], cwd=work, env=env, text=True, timeout=15).strip()

        # Either our listener or a real local service already owns the default port.
        listener = self.enterContext(socket.socket())
        # Match WebServer so TIME_WAIT alone does not masquerade as a live listener.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, WebServer.allow_reuse_address)
        try:
            listener.bind(("127.0.0.1", 8770))
            listener.listen()
        except OSError as exc:
            import errno

            if exc.errno != errno.EADDRINUSE:
                raise
        first = run()
        self.assertIn("已启动  PID", first)
        self.assertIn("运行中（Web 进程内）", first)
        self.assertIn("按需启动", first)
        self.assertIn("0 个终端", first)
        url = run("web", "status")
        self.assertIn(url, first)
        self.assertFalse(url.startswith("http://127.0.0.1:8770"))
        repeated = run()
        self.assertEqual(first.replace("已启动", "已复用"), repeated)
        self.assertEqual(run("web", "stop"), "已停止")
        self.assertEqual(run("web", "status"), "未运行")
        with ThreadPoolExecutor(3) as pool:
            replies = list(pool.map(lambda _: run(), range(3)))
        self.assertEqual(sum("已启动  PID" in msg for msg in replies), 1)
        self.assertEqual(len({msg.replace("已启动", "已复用") for msg in replies}), 1)
        self.assertIn("pick a nightly session", run("nightly", "--help"))
        if sys.platform == "darwin":
            # Check the exact URL handed to Chrome without opening a real tab in tests.
            stub = work / "open"
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > opened\n')
            stub.chmod(0o700)
            env["PATH"] = str(work) + os.pathsep + env["PATH"]
            env.pop("KOKORO_NO_BROWSER")
            env.pop("SSH_CONNECTION", None)
            run()
            self.assertEqual(
                (work / "opened").read_text().splitlines(), ["-a", "Google Chrome", run("web", "status")]
            )

    def test_daemon(self):
        from urllib.error import HTTPError
        from urllib.request import ProxyHandler, Request, build_opener

        work = self.work / "test-web"
        work.mkdir()

        def web(cmd):
            return subprocess.check_output(
                [PROJECT / "nightly.sh", "web", cmd, "-C", work, "--port", "0"], text=True, timeout=10
            ).strip()

        self.addCleanup(web, "stop")
        address = web("start")
        self.assertEqual(address, web("start"))
        url, _, access = address.partition("/#key=")
        if sys.platform.startswith("linux"):
            self.assertTrue(access)
        opener = build_opener(ProxyHandler({}))

        def api(action, origin=None, **params):
            req = Request(
                url + "/api",
                json.dumps(dict(action=action, **params)).encode(),
                {
                    "Content-Type": "application/json",
                    "X-KoKoRo": "1",
                    "Origin": origin or url,
                    "X-Space-Key": access,
                },
            )
            with opener.open(req, timeout=4) as response:
                return json.load(response)

        with self.assertRaises(HTTPError) as denied:
            api("create", "https://invalid.example", name="forbidden")
        self.assertEqual(denied.exception.code, 403)
        with self.assertRaises(HTTPError):
            api("create", cwd="other", name="wrong-space")
        self.assertFalse(api("state")["agents"])
        self.server.release.set()
        api("create", name="工作")
        api("send", name="工作", text="hello")
        self.wait_for(lambda: api("state", name="工作")["messages"][0]["state"] == "completed")
        self.wait_for(lambda: (api("state").get("system") or {}).get("cpu"), 5)
        state = api("state")
        self.assertNotIn("flow", state)
        flow = api("state", flow=True)["flow"]
        self.assertEqual(
            (flow[0]["name"], flow[0]["preview"], flow[0]["state"]), ("工作", "hello", "completed")
        )
        self.assertGreater(state["system"]["disk"]["free"], 0)
        self.assertGreater(state["system"]["memory"]["total"], 0)
        agent = state["agents"][0]
        tid = agent["thread"]
        api("rename", sid=agent["sid"], name="工作", new_name="工作台")
        from websockets.sync.client import connect

        endpoint = state["terminal"]
        self.assertEqual(endpoint["url"], "ws" + url[4:] + "/terminal")
        with connect(endpoint["url"], origin=url, proxy=None, close_timeout=1) as ws:
            ws.send(json.dumps(dict(sid=agent["sid"], cols=100, rows=32, token=endpoint["token"])))
            self.assertIn("cols", json.loads(ws.recv(timeout=4)))
        web("stop")
        self.assertEqual(web("status"), "未运行")
        url, _, access = web("start").partition("/#key=")
        self.assertEqual(api("state")["agents"][0]["thread"], tid)
        self.assertEqual(api("state", name="工作台")["messages"][0]["output"], "offline-ok")
        print("daemon start, reuse, cross-origin rejection, stop, persisted transcript")

    def terminal_helpers(self):
        """Connect like xterm and answer native cursor queries in the simulated terminal."""
        from websockets.sync.client import connect

        http = self.http
        url = http.bridge["url"]

        def open_ws(name, token=http.bridge["token"]):
            ws = connect(
                url,
                origin=f"http://127.0.0.1:{http.server_port}",
                proxy=None,
                close_timeout=1,
                max_size=4 * 1024 * 1024,
            )
            self.addCleanup(ws.close)
            ws.send(json.dumps(dict(sid=self.s.agent(name)["sid"], cols=112, rows=32, token=token, if_free=True)))
            return ws

        def expect(ws, text, seconds=8):
            data = b""
            until = time.monotonic() + seconds
            while time.monotonic() < until:
                self.s.tick()
                try:
                    part = ws.recv(timeout=0.08)
                except TimeoutError:
                    continue
                if isinstance(part, str):
                    self.assertNotIn("error", json.loads(part))
                    continue
                if b"\033[6n" in part:
                    ws.send(b"\033[2;1R")
                data += part
                if text.encode() in data:
                    return
            self.fail(f"{text!r} missing: {data[-300:]!r}")

        return open_ws, expect

    def test_terminal(self):
        from websockets.exceptions import ConnectionClosed, InvalidStatus
        from websockets.sync.client import connect

        from kokoro.codex.native_pty import REPLAY_LIMIT

        open_ws, expect = self.terminal_helpers()
        # The library logs the deliberately rejected handshake from a worker thread.
        with self.assertLogs("websockets", level="ERROR") as expected:
            with self.assertRaises(InvalidStatus):
                connect(self.http.bridge["url"], origin="http://wrong-origin", proxy=None)
            self.wait_for(lambda: expected.records, 2)
        with self.assertRaises(ConnectionClosed):
            open_ws("dev", "invalid").recv(timeout=2)
        self.assertIsNone(self.s.client)

        dev = open_ws("dev")
        expect(dev, "OpenAI Codex")
        self.assertFalse(self.server.inputs)
        pid = self.s.terminals["dev"].process.pid
        dev.send(json.dumps(dict(cols=99, rows=30)))
        self.until(lambda: self.s.terminals["dev"].cols == 99)
        # Even if a second tab missed the state update, don't replay, resize or replace.
        other = open_ws("dev")
        with self.assertRaises(ConnectionClosed):
            other.recv(timeout=2)
        self.assertEqual(other.close_code, 4004)
        self.assertEqual(self.s.terminals["dev"].cols, 99)
        dev.send("中文草稿".encode())
        expect(dev, "稿")
        dev.close()
        dev = open_ws("dev")
        self.assertFalse(json.loads(dev.recv(timeout=2))["clipped"])
        expect(dev, "稿")
        self.assertEqual(pid, self.s.terminals["dev"].process.pid)
        dev.send(b" peer-probe")
        time.sleep(0.35)
        dev.send(b"\r")
        self.until(lambda: self.s.agents()[0]["state"] == "running")
        self.server.release.set()
        expect(dev, "offline-ok")
        self.until(lambda: self.done("dev", 1) and self.done("qa", 1))
        self.assertIn("中文草稿", self.s.history("dev")[0]["body"])
        self.assertEqual(self.s.history("qa")[0]["sender"], "dev")
        self.assertIn("danger-full-access", self.server.inputs[0])
        self.assertIn("Approval policy is currently never", self.server.inputs[0])
        self.s.agent_limit = 1
        self.server.release.clear()
        self.s.action(dict(action="send", name="qa", text="busy"))
        self.until(lambda: self.s.running_count() == 1)
        dev.send(b"over-capacity")
        time.sleep(0.35)
        dev.send(b"\r")
        expect(dev, "turn/start failed")
        self.assertEqual(len(self.s.history("dev")), 1)
        self.server.release.set()
        self.until(lambda: self.done("qa", 2))
        self.s.action(dict(action="timer", name="dev", seconds=1, count=1, text="这是个定时消息"))
        expect(dev, "clock-1")
        self.until(lambda: self.done("dev", 2))
        thread = self.s.client.request(
            "thread/read", {"threadId": self.s.agent("dev")["thread"], "includeTurns": True}
        )["thread"]
        self.assertEqual([m["turn"] for m in self.s.history("dev")], [turn["id"] for turn in thread["turns"]])
        tty = self.s.terminals["dev"]
        self.assertIn("kokoro-space/SKILL.md", self.server.inputs[0])
        # Fill the replay with synthetic PTY chunks, then force a real eviction.
        chunk = bytes(65536)
        with tty.lock:
            tty.output.clear()
            tty.output.extend([chunk] * (REPLAY_LIMIT // len(chunk)))
            tty.length = REPLAY_LIMIT
        dev.send(b"draft")
        self.until(lambda: tty.clipped)
        dev.close()
        dev = open_ws("dev")
        replay = json.loads(dev.recv(timeout=2))
        self.assertTrue(replay["replay"] and replay["clipped"])
        received = 0
        while isinstance(frame := dev.recv(timeout=3), bytes):
            self.assertLessEqual(len(frame), 1024 * 1024)
            received += len(frame)
        self.assertTrue(json.loads(frame)["ready"])
        self.assertTrue(REPLAY_LIMIT - len(chunk) < received <= REPLAY_LIMIT)
        self.s.action(dict(action="close", sid=self.s.agent("dev")["sid"]))
        self.assertNotIn("dev", self.s.terminals)
        self.assertIsNotNone(tty.process.poll())
        print("native CLI, isolated viewer, resize, reconnect, Chinese input, peer script, live timer")

    def test_rename(self):
        self.s.action(dict(action="send", name="dev", text="in progress"))
        self.until(self.server.started.is_set)
        sid = self.s.agent("dev")["sid"]
        tid = self.s.agent("dev")["thread"]
        req = dict(action="rename", name="dev", sid=sid, new_name="后端")
        for invalid in ("", "qa", "user", "x/y"):
            with self.assertRaises(ValueError):
                self.s.action({**req, "new_name": invalid})
        self.assertEqual(self.s.agent("dev")["thread"], tid)
        self.s.action(dict(action="send", name="dev", text="queued"), sender="qa")
        self.s.action(dict(action="timer", name="qa", text="test", seconds=60, count=2), sender="dev")
        self.s.action(dict(action="timer", name="dev", text="test", seconds=60, count=2))
        self.s.action(req)
        self.s.sessions.create("dev")
        with self.assertRaises(ValueError):
            self.s.action({**req, "new_name": "wrong"})
        self.s.action(dict(action="send", name="dev", sid=sid, text="from stale tab"))
        self.assertEqual(self.s.history("dev"), [])
        self.assertEqual(self.s.agent("后端")["sid"], sid)
        self.assertEqual(self.s.agent("后端")["thread"], tid)
        self.assertEqual(self.s.action({"action": "list"}, sender="后端")["self"], "后端")
        self.assertEqual(
            {(t["sender"], t["name"]) for t in self.s.snapshot("后端")["timers"]},
            {("后端", "qa"), ("user", "后端")},
        )
        self.server.release.set()
        self.until(lambda: self.done("后端", 3))
        self.assertEqual(self.s.client.request("thread/read", dict(threadId=tid))["thread"]["name"], "后端")
        self.s.client.request("thread/name/set", dict(threadId=tid, name="backend"))
        self.until(lambda: self.s.by_sid(sid)["name"] == "backend")
        self.assertEqual(self.s.history("backend")[1]["sender"], "qa")
        self.s.close()
        self.start_space()
        self.assertEqual(self.s.load("backend"), tid)
        self.assertTrue(self.done("backend", 3))
        print("rename kept SID, thread, running turn, queue, timers and historical routing after restart")

    def test_permissions(self):
        self.server.release.set()
        for name in ("dev", "qa"):
            self.s.action(dict(action="send", name=name, text="test access"))
        self.until(lambda: self.done("dev", 1) and self.done("qa", 1))
        self.s.close()
        self.start_space()
        self.s.action(dict(action="send", name="dev", text="test after restart"))
        self.until(lambda: self.done("dev", 2))
        self.assertEqual(len(self.server.inputs), 3)
        for body in self.server.inputs:
            self.assertIn("danger-full-access", body)
            self.assertIn("Approval policy is currently never", body)
        print("full access on independent and resumed threads")

    def test_queue(self):
        send = dict(action="send", name="dev", text="a")
        for _ in range(2):
            self.s.action(send, key="req")
        self.s.action({**send, "text": "b"})
        self.s.action({**send, "name": "qa"})
        self.until(lambda: len(self.server.inputs) == 2)
        self.assertEqual([m["state"] for m in self.s.history("dev")], ["running", "queued"])
        self.assertEqual(self.s.history("qa")[0]["state"], "running")
        self.server.release.set()
        self.until(lambda: self.done("dev", 2) and self.done("qa", 1))
        tid = self.s.agent("dev")["thread"]
        self.s.close()
        self.start_space()
        self.s.action(send)
        self.until(lambda: self.done("dev", 3))
        self.assertEqual(tid, self.s.agent("dev")["thread"])
        self.assertEqual(len(self.server.inputs), 4)
        print("concurrent agents, FIFO, idempotency, restart")

    def test_clock(self):
        self.server.release.set()
        interval, count = (10, 5) if os.getenv("KOKORO_SOAK") else (2, 3)
        task = dict(
            action="timer",
            name="dev",
            seconds=interval,
            count=count,
            text="这是个定时消息，你report一下当前时间。",
        )
        self.s.action(task)
        self.until(lambda: self.done("dev", count), interval * count + 10)
        self.assertEqual(len(self.server.times), count)
        for a, b in zip(self.server.times, self.server.times[1:]):
            self.assertAlmostEqual(b - a, interval, delta=1)
        tid = self.s.action(task)["timer_id"]
        self.s.action(dict(action="cancel", timer_id=tid))
        self.assertFalse(self.s.snapshot("dev")["timers"])

    def test_crash(self):
        self.s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        tid = self.s.agent("dev")["thread"]
        self.s.client.process.kill()
        self.s.client.process.wait(timeout=4)
        self.until(lambda: self.s.history("dev")[0]["state"] == "unknown")
        with self.assertRaisesRegex(ValueError, "待核对"):
            self.s.action(dict(action="delete", name="dev", sid=self.s.agent("dev")["sid"], direct=True))
        self.s.action(dict(action="send", name="dev", text="second"))
        self.s.tick()
        first = self.s.history("dev")[0]
        self.assertEqual(self.s.history("dev")[1]["state"], "queued")
        self.s.action(dict(action="review", name="dev", id=first["id"]))
        self.server.release.set()
        self.until(lambda: self.s.history("dev")[-1]["state"] == "completed")
        self.assertEqual(tid, self.s.agent("dev")["thread"])
        self.assertEqual(len(self.server.inputs), 2)
        print("unconfirmed delivery held, restart without replay")

    def test_interrupt(self):
        self.s.action(dict(action="send", name="dev", text="hold"))
        self.until(self.server.started.is_set)
        self.s.action(dict(action="interrupt", name="dev", id=self.s.history("dev")[0]["id"]))
        self.until(lambda: self.s.history("dev")[0]["state"] == "interrupted")


if __name__ == "__main__":
    names = sys.argv[1:] or [k for k in WebLab.__dict__ if k.startswith("test_")]
    raise SystemExit(
        not unittest.TextTestRunner(verbosity=2)
        .run(unittest.TestSuite(WebLab(n) for n in names))
        .wasSuccessful()
    )
