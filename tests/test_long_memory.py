"""No real model, credentials, timers or user history required."""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from kokoro.codex import memory_io
from kokoro.core import agent_tools, long_memory
from kokoro.core.space import Space
from kokoro.errors import RequestError
from kokoro.web.memory import snapshot


class PersonalMemory(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                clear=True,
                HOME=str(root),
                PATH=os.environ["PATH"],
                KOKORO_SPACES=str(root / "spaces"),
                KOKORO_NATIVE_HOME=str(root / "empty"),
            )
        )
        self.enterContext(
            patch.object(Space, "connect", side_effect=AssertionError("unexpected native access"))
        )
        self.s = Space(root)
        self.addCleanup(self.s.close)

    def create(self, **options):
        self.agent = self.s.action(dict(action="create", name="本体", memory=options))
        self.path = long_memory.graph_path(self.s, self.agent["sid"])
        self.db = self.enterContext(closing(sqlite3.connect(self.path / "graph.db")))

    def test_default_team_is_idle(self):
        self.create(identity="私有身份")
        main, worker = self.s.agents()
        self.assertNotIn("私有身份", json.dumps(main, ensure_ascii=False))
        self.assertEqual(main["sid"], worker["owner_sid"])
        self.assertFalse(main["thread"] or worker["thread"] or main["memory"]["heartbeat"])
        self.assertFalse(self.s.rows("SELECT * FROM messages"))
        self.assertFalse(self.s.rows("SELECT * FROM heartbeats"))
        options = self.s.thread_options(worker["name"])
        self.assertEqual(options["model"], "gpt-6-luna")
        self.assertEqual(options["config"], {"model_reasoning_effort": "xhigh"})
        self.assertFalse(worker["memory"])

    def test_plain_and_opt_out(self):
        self.s.sessions.create("普通")
        self.assertNotIn("config", self.s.thread_options("普通"))
        self.create(worker=False, heartbeat=15)
        self.assertEqual(len(self.s.agents()), 2)
        self.assertEqual(self.s.agents()[1]["memory"]["heartbeat"], 900)
        self.s.sessions.rename(self.agent["sid"], "新名")
        self.assertTrue(self.path.exists())
        self.s.sessions.delete(self.s.agent("新名"), direct=True)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.s.rows("SELECT * FROM heartbeats"))

    def test_invalid_and_peer(self):
        for settings in (
            {"worker": 1},
            {"heartbeat": True},
            {"source": []},
            {"effort": "x"},
            {"command": "x"},
        ):
            with self.assertRaises(RequestError):
                self.create(**settings)
        with self.assertRaises(RequestError):
            self.s.action(dict(action="create", name="越权", memory={}), sender="同伴")
        self.assertFalse(self.s.agents())

    def test_snapshot(self):
        src = self.s.sessions.create("旧")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread='old' WHERE name='旧'")

        def turn(key, *texts, sender="user", state="completed"):
            return dict(
                turn=key, state=state, questions=[dict(text=t, sender=sender) for t in texts], answer="回答"
            )

        old = [
            turn("a", "代号来源", "代号是什么"),
            turn("b", "月光石"),
            turn("c", "隐私", sender="同伴"),
            turn("d", "未完成", state="running"),
            turn("e", "【群聊 · 讨论】"),
        ]
        with patch.object(self.s.archive, "comparison_turns", return_value=old):
            self.create(source=src["sid"])
        self.assertEqual(self.s.agents()[1]["memory"]["count"], 2)
        self.assertEqual(
            self.db.execute("SELECT body FROM node").fetchall(),
            [("代号来源",), ("代号是什么",), ("回答",), ("月光石",), ("回答",)],
        )
        self.assertEqual(long_memory.search(self.db, "月光", 6), [4])
        self.assertIn("月光石", long_memory.material(self.db, [2], 6, neighbors=True))

    def hook(self, turn, text):
        return memory_io.hook(self.db, dict(prompt=text, turn_id=turn), self.s.home, self.path)

    def test_graph_and_privacy(self):
        self.create()
        with patch.object(memory_io, "associate", side_effect=[[], [1, 2, 2, 99, -1], TimeoutError()]):
            self.assertIsNone(self.hook("t1", "用户原话"))
            record = dict(kind="B", text="判断")
            for _ in range(2):
                self.assertIn("#2", memory_io.call(self.db, "remember", record))
            hints = self.hook("t2", "再想一下")
            msg = hints["hookSpecificOutput"]["additionalContext"]
            self.assertIn("#1 #2", msg)
            self.assertNotIn("原话", msg)
            self.assertNotIn("#99", msg)
            self.assertIn("用户原话", memory_io.call(self.db, "recall", dict(query="#2")))
            self.assertIsNone(self.hook("t3", "超时继续"))
            self.assertIn("判断", memory_io.call(self.db, "recall", dict(query="判断")))
            for text in [
                "【群聊 · 试验】",
                "[KoKoRo peer: 同伴]",
                "【心跳】",
                "[KoKoRo 会将本轮最终答复回传给委托方，无需调用 reply]",
            ]:
                self.assertIsNone(self.hook("public", text))
                with self.assertRaises(ValueError):
                    memory_io.call(self.db, "recall", dict(query="#1"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM node").fetchone()[0], 4)

    def test_read_only_history(self):
        self.create()
        sid = self.agent["sid"]
        initial = len(self.s.agents())
        self.assertEqual(snapshot(self.s, sid)["events"], [])
        with patch.object(memory_io, "associate", side_effect=[[], [1, 2, 2, 99], TimeoutError()]):
            self.hook("first", "回到起点")
            memory_io.call(self.db, "remember", dict(kind="B", text="A" * 700))
            self.hook("second", "第二次")
            self.hook("third", "超时")
        view = snapshot(self.s, sid)
        self.assertEqual(view["counts"], {"B": 1, "E": 3})
        timeout, hit, empty = view["events"]
        self.assertEqual(timeout["status"], "TimeoutError")
        self.assertEqual([x["id"] for x in hit["hits"]], [1, 2])
        self.assertTrue(hit["hits"][1]["clipped"])
        self.assertEqual((empty["status"], empty["hits"]), ("ok", []))
        self.assertEqual(len(self.s.agents()), initial)
        self.assertFalse(self.s.rows("SELECT * FROM messages"))
        for key in (self.s.agent("本体-执行")["sid"], None, "../", 42):
            with self.assertRaises(RequestError):
                snapshot(self.s, key)
        with self.assertRaises(RequestError):
            self.s.action(dict(action="memory-view", sid=sid), sender="本体-执行")
        self.s.sessions.rename(sid, "新名")
        self.assertEqual(snapshot(self.s, sid)["counts"], view["counts"])
        (self.path / "graph.db").rename(self.path / "absent")
        with self.assertRaises(RequestError):
            snapshot(self.s, sid)
        self.assertFalse((self.path / "graph.db").exists())

    def test_memory_legacy_and_limit(self):
        self.create()
        with self.db:
            for i in range(25):
                long_memory.add(self.db, str(i), "E", "旧输入", "当前输入")
            last = dict(event=25, ids=[1], status="ok", ms=50)
            self.db.execute("INSERT INTO meta VALUES('last',?)", (json.dumps(last),))
        view = snapshot(self.s, self.agent["sid"])
        self.assertEqual(len(view["events"]), 20)
        self.assertEqual(view["events"][0]["hits"][0]["id"], 1)
        self.assertEqual(view["events"][-1]["status"], "unknown")

    def test_optional_fork(self):
        self.create()
        with patch.object(self.s.sessions, "fork") as fork:
            for flag in (False, True):
                agent_tools.handle(
                    self.s, self.agent, dict(action="fork-self", new_name="深入", as_worker=flag)
                )
                self.assertEqual(fork.call_args.kwargs["owner_sid"], self.agent["sid"] if flag else None)
            with self.assertRaises(RequestError):
                agent_tools.handle(
                    self.s, self.s.agent("本体-执行"), dict(action="fork-self", as_worker=True)
                )
