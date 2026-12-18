"""Isolated Codex 0.178 v2 notifications. No real runner, credentials or session files."""

import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from queue import SimpleQueue
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from kokoro.codex.client import Codex
from kokoro.core import delivery
from kokoro.core.space import Space
from kokoro.core.subagents import MAX_EVENTS, MAX_NODES, token
from kokoro.web.server import Handler, WebServer

ROOT, A, B, C, OTHER = (str(UUID(int=i)) for i in range(1, 6))
T = 1797494400000
SECRET = "SENSITIVE_MARKER"


def call(child=A, status="running", tool="spawnAgent", **extra):
    item = dict(
        type="collabAgentToolCall",
        tool=tool,
        senderThreadId=ROOT,
        receiverThreadIds=[child],
        id="call-" + tool + child,
        status="completed",
        prompt=SECRET,
        reasoningEffort="high",
        agentsStates={child: dict(status=status, message=SECRET)} if status else {},
    )
    return dict(item, **extra)


def activity(child, path, kind="started"):
    return dict(type="subAgentActivity", id=kind + child, agentThreadId=child, agentPath=path, kind=kind)


def emit(s, item, at=1, thread=ROOT, turn="t"):
    params = dict(threadId=thread, turnId=turn, item=item, completedAtMs=T + at * 1000)
    receiver = SimpleNamespace(events=SimpleQueue())
    Codex._handle_server_message(receiver, dict(method="item/completed", params=params))
    delivery.handle_event(s, receiver.events.get_nowait())


@contextmanager
def isolated():
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, KOKORO_SPACES=tmp + "/spaces", KOKORO_NATIVE_HOME=tmp + "/empty"),
    ):
        work = Path(tmp) / "demo"
        work.mkdir()
        s = Space(work)
        try:
            with s.db:
                s.db.executemany(
                    "INSERT INTO agents(name,sid,thread,owner_sid,parent_sid) VALUES(?,?,?,?,?)",
                    [
                        ("开发", "dev", ROOT, None, None),
                        ("校验", "qa", OTHER, "dev", None),
                        ("探索", "fork", None, None, "dev"),
                    ],
                )
            delivery.handle_event(s, dict(method="turn/started", params=dict(threadId=ROOT, turn=dict(id="t"))))
            yield s
        finally:
            s.close()


class Projection(unittest.TestCase):
    def setUp(self):
        self.s = self.enterContext(isolated())

    def view(self):
        agents = self.s.agents()
        return self.s.native_stars.view(self.s, agents[0], agents)

    def test_reorder_duplicate_and_secrets(self):
        for item, at in [(call(A, "completed", "wait"), 4), (call(), 1), (call(), 1), (call(), 2)]:
            emit(self.s, item, at)
        view = self.view()
        self.assertEqual([n["state"] for n in view["nodes"]], ["completed"])
        self.assertEqual(len(view["changes"]), 2)
        for private in (A, SECRET, "high", "prompt"):
            self.assertNotIn(private, json.dumps(view))
        self.assertNotIn(SECRET, str(self.s.native_stars.turns))

    def test_timeout_and_missing_evidence(self):
        emit(self.s, call(A, None))
        emit(self.s, call(A, None, "wait"), 3)
        emit(self.s, call(B, "completed", "wait"), 4)
        self.assertEqual([n["state"] for n in self.view()["nodes"]], ["unknown"])

    def test_conflicting_evidence(self):
        emit(self.s, call())
        emit(self.s, call(A, "errored", "wait"), 3)
        emit(self.s, call(A, "completed", "listAgents"), 3)
        self.assertEqual(self.view()["nodes"][0]["state"], "unknown")
        emit(self.s, call(A, "interrupted", "interruptAgent"), 4)
        self.assertEqual(self.view()["nodes"][0]["state"], "interrupted")

    def test_nested_gap(self):
        emit(self.s, activity(B, "/root/x/y"), 2)
        self.assertFalse(self.view()["nodes"])
        emit(self.s, activity(A, "/root/x"))
        emit(self.s, activity(B, "/root/x/y", "completed"), 3)
        self.assertEqual(self.view()["nodes"][1], dict(id=token(B), parent=token(A), state="completed"))
        emit(self.s, activity(C, "/root/x"))
        self.assertFalse(any(n["parent"] for n in self.view()["nodes"]))

    def test_initialized_then_started(self):
        emit(self.s, call(A, "pendingInit"))
        emit(self.s, activity(A, "/root/x"), 2)
        self.assertEqual(self.view()["nodes"][0]["state"], "running")
        emit(self.s, activity(A, "/root/x", "completed"), 3)
        emit(self.s, activity(A, "/root/x"), 4)
        self.assertEqual(self.view()["nodes"][0]["state"], "completed")

    def test_path_conflict(self):
        emit(self.s, activity(A, "/root/x"))
        emit(self.s, activity(B, "/root/x/y"), 2)
        emit(self.s, activity(B, "/root/x/y", "interrupted"), 3)
        emit(self.s, activity(B, "/root/z/y", "completed"), 4)
        self.assertEqual(self.view()["nodes"][1]["state"], "interrupted")
        emit(self.s, activity(A, "/root/z"), 5)
        self.assertFalse(self.view()["nodes"])
        self.assertTrue(self.view()["limited"])

    def test_scope(self):
        emit(self.s, call(), thread=OTHER)
        emit(self.s, call(), turn="other")
        emit(self.s, call(senderThreadId=OTHER))
        emit(self.s, call(OTHER))
        emit(self.s, call(ROOT))
        self.assertFalse(self.view()["nodes"])
        emit(self.s, call())
        with isolated() as other:
            agents = other.agents()
            self.assertFalse(other.native_stars.view(other, agents[0], agents)["nodes"])
        delivery.handle_event(self.s,
            dict(method="turn/completed", params=dict(threadId=ROOT, turn=dict(id="t", status="completed")))
        )
        self.assertEqual(self.view()["nodes"][0]["state"], "unknown")
        delivery.handle_event(self.s, dict(method="turn/started", params=dict(threadId=ROOT, turn=dict(id="new"))))
        emit(self.s, call())
        self.assertFalse(self.view()["nodes"])

    def test_bad_data(self):
        for item in [
            call(receiverThreadIds=None),
            call(agentsStates=[]),
            call(status=None, receiverThreadIds=[{}]),
            call("invalid"),
            call(senderThreadId=None),
            call(status=None, receiverThreadIds=[]),
            activity(A, "/root/../x"),
            activity(A, {}),
            dict(call(), status="failed"),
        ]:
            emit(self.s, item)
        self.assertFalse(self.view()["nodes"])

    def test_limits(self):
        for i in range(MAX_EVENTS + 6):
            emit(self.s, call(str(UUID(int=100 + i))), i)
        view = self.view()
        self.assertTrue(view["limited"])
        self.assertEqual(len(view["nodes"]), MAX_NODES)
        self.assertEqual(len(view["changes"]), 12)
        self.assertTrue(all(n["state"] == "unknown" for n in view["nodes"]))


def demo():
    with isolated() as s, WebServer(("127.0.0.1", 0), Handler) as http:
        http.space = s
        http.stats = SimpleNamespace(latest=None)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(json.dumps(dict(url=f"http://127.0.0.1:{http.server_port}", key=http.access)), flush=True)
        try:
            for step in sys.stdin:
                with s.lock:
                    if step.strip() == "wide":
                        for i in range(MAX_NODES):
                            emit(s, call(str(UUID(int=100 + i))), i + 10)
                    elif step.strip() == "one":
                        emit(s, call())
                    elif step.strip() == "parallel":
                        emit(s, activity(B, "/root/review"), 3)
                        emit(s, activity(C, "/root/review/test"), 4)
                        emit(s, call(A, None, "wait"), 5)
                    elif step.strip() == "finish":
                        emit(s, call(A, "errored", "wait"), 9)
                        emit(s, activity(C, "/root/review/test", "completed"), 7)
                        emit(s, activity(B, "/root/review", "completed"), 8)
        finally:
            http.shutdown()
            http.terminal.shutdown()


if __name__ == "__main__":
    demo() if "--demo" in sys.argv else unittest.main()
