"""No real model, credentials, timers or user history required."""

import json
import os
import signal
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from kokoro.codex import memory_io
from kokoro.core import agent_tools, delivery, long_memory
from kokoro.core.space import Space
from kokoro.errors import Conflict, RequestError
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

    def _completed_turn(self, name, turn):
        with self.s.db:
            self.s.db.execute(
                "INSERT INTO messages(id,name,sender,body,ts,state,turn,depth) VALUES(?,?,?,?,?,?,?,0)",
                ("msg-" + turn, name, "user", "", 1, "completed", turn),
            )

    def test_incarnate_uses_parented_memory_source_and_fork_prefix(self):
        self.create(effort="medium", identity="private source identity")
        source = self.s.agent("本体")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET parent_sid=? WHERE sid=?", ("older-lineage", source["sid"]))
            self.s.db.execute("UPDATE agents SET thread=? WHERE sid=?", ("source-thread", source["sid"]))
        self._completed_turn("本体", "fork-point")
        turns = [
            dict(thread="older-thread", turn="older", state="completed", questions=[dict(sender="user", text="更早问题")], answer="更早答复"),
            dict(thread="source-thread", turn="fork-point", state="completed", questions=[dict(sender="user", text="分叉点问题")], answer="分叉点答复"),
            dict(thread="source-thread", turn="later", state="completed", questions=[dict(sender="user", text="之后问题")], answer="之后答复"),
        ]
        self.s.client = Mock(connected=True)
        self.s.connect = Mock()
        self.s.client.request.side_effect = lambda method, params: (
            {"thread": {"id": "incarnate-thread"}} if method == "thread/fork" else {}
        )
        self.s.archive.bind = Mock()
        self.s.archive.emit = Mock()
        configured = []

        def configure(_space, row, opts):
            configured.append(dict(row))
            opts.update(model=long_memory.MODEL, config={
                "model_reasoning_effort": "medium",
                "mcp_servers.kokoro_memory": {"command": "private-memory-mcp"},
            })

        with patch.object(self.s.archive, "comparison_turns", return_value=turns), \
             patch("kokoro.core.long_memory.configure", side_effect=configure):
            child = self.s.action(dict(action="incarnate", sid=source["sid"], name="本体", new_name="分身"))

        self.assertNotEqual(child["sid"], source["sid"])
        self.assertEqual(child["parent_sid"], source["sid"])
        self.assertEqual(child["thread"], "incarnate-thread")
        child_memory = json.loads(child["memory"])
        self.assertEqual(child_memory["effort"], "medium")
        self.assertEqual(child_memory["identity"], "")
        self.assertFalse(child_memory["worker"] or child_memory["heartbeat"])
        options = next(call.args[1] for call in self.s.client.request.call_args_list
                       if call.args[0] == "thread/fork")
        self.assertEqual(options["lastTurnId"], "fork-point")
        self.assertEqual(options["model"], long_memory.MODEL)
        self.assertEqual(options["config"]["model_reasoning_effort"], "medium")
        self.assertIn("mcp_servers.kokoro_memory", options["config"])
        self.assertEqual(configured[0]["sid"], child["sid"])
        self.assertIsNone(configured[0]["thread"])
        graph = long_memory.graph_path(self.s, child["sid"]) / "graph.db"
        with closing(sqlite3.connect(graph)) as db:
            bodies = [r[0] for r in db.execute("SELECT body FROM node")]
        self.assertIn("分叉点问题", bodies)
        self.assertNotIn("之后问题", bodies)
        self.assertNotIn("private source identity", bodies)

    def test_incarnate_rejects_peer_and_subordinate_source(self):
        self.create(worker=False)
        source = self.s.agent("本体")
        with self.assertRaises(RequestError):
            self.s.action(dict(action="incarnate", sid=source["sid"], name="本体", new_name="分身"), sender="同伴")
        for column, value in (("owner_sid", "owner"), ("decision_sid", "decision"),
                              ("patrol_sid", "patrol"), ("goal", "{}"), ("closed_at", 1)):
            with self.s.db:
                self.s.db.execute(f"UPDATE agents SET {column}=? WHERE sid=?", (value, source["sid"]))
            with self.assertRaises(RequestError):
                self.s.action(dict(action="incarnate", sid=source["sid"], name="本体", new_name="分身"))
            with self.s.db:
                self.s.db.execute(f"UPDATE agents SET {column}=NULL WHERE sid=?", (source["sid"],))
        self.assertFalse(self.s.one("SELECT 1 FROM agents WHERE name='分身'"))

    def test_incarnate_connect_failure_removes_only_new_graph(self):
        self.create(worker=False)
        source = self.s.agent("本体")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=? WHERE sid=?", ("source-thread", source["sid"]))
        self._completed_turn("本体", "fork-point")
        turns = [dict(thread="source-thread", turn="fork-point", state="completed",
                      questions=[dict(sender="user", text="安全清理探针")], answer="答复")]
        self.s.connect = Mock(side_effect=OSError("synthetic connect failure"))
        with patch.object(self.s.archive, "comparison_turns", return_value=turns):
            with self.assertRaisesRegex(OSError, "synthetic connect failure"):
                self.s.sessions.incarnate(self.s.agent("本体"), "失败分身")
        self.assertFalse(self.s.one("SELECT 1 FROM agents WHERE name='失败分身'"))
        graphs = list((self.s.database.parent / "memory").glob("*/graph.db"))
        self.assertEqual(len(graphs), 1)
        self.assertEqual(graphs[0].parent.name, source["sid"])

    def test_add_fork_memory_uses_branch_prefix_and_rolls_back(self):
        self.create(effort="low", worker=False)
        source = self.s.agent("本体")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=? WHERE sid=?", ("root-thread", source["sid"]))
        source = self.s.agent("本体")
        branch = self.s.sessions.create("分支")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=?,parent_sid=? WHERE sid=?",
                              ("branch-thread", source["sid"], branch["sid"]))
        self._completed_turn("分支", "branch-point")
        turns = [
            dict(thread="root-thread", turn="root-point", state="completed", questions=[dict(sender="user", text="继承问题")], answer="继承答复"),
            dict(thread="branch-thread", turn="branch-point", state="completed", questions=[dict(sender="user", text="分支自己的问题")], answer="分支答复"),
            dict(thread="root-thread", turn="root-later", state="completed", questions=[dict(sender="user", text="本体后续问题")], answer="后续答复"),
            dict(thread="branch-thread", turn="failed-point", state="completed", questions=[dict(sender="user", text="失败分支点")], answer="答复"),
        ]
        self.s.loaded.add("branch-thread")
        self.s.archive.bind = Mock()
        with patch.object(self.s.archive, "comparison_turns", return_value=turns):
            updated = self.s.sessions.add_fork_memory(source, self.s.agent("分支"))
        self.assertEqual(updated["sid"], branch["sid"])
        self.assertEqual(updated["thread"], "branch-thread")
        self.assertNotIn("branch-thread", self.s.loaded)
        graph = long_memory.graph_path(self.s, branch["sid"]) / "graph.db"
        with closing(sqlite3.connect(graph)) as db:
            bodies = [r[0] for r in db.execute("SELECT body FROM node")]
        self.assertIn("分支自己的问题", bodies)
        self.assertNotIn("本体后续问题", bodies)

        other = self.s.sessions.create("失败分支")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=?,parent_sid=? WHERE sid=?",
                              ("failed-thread", source["sid"], other["sid"]))
        self._completed_turn("失败分支", "failed-point")
        self.s.archive.bind.side_effect = OSError("synthetic bind failure")
        with patch.object(self.s.archive, "comparison_turns", return_value=turns):
            with self.assertRaisesRegex(OSError, "synthetic bind failure"):
                self.s.sessions.add_fork_memory(source, self.s.agent("失败分支"))
        self.assertIsNone(self.s.agent("失败分支")["memory"])
        self.assertFalse(long_memory.graph_path(self.s, other["sid"]).exists())

    def test_add_fork_memory_rejects_active_or_preexisting_graph(self):
        self.create(worker=False)
        source = self.s.agent("本体")
        branch = self.s.sessions.create("分支")
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=?,parent_sid=? WHERE sid=?",
                              ("branch-thread", source["sid"], branch["sid"]))
            self.s.db.execute(
                "INSERT INTO messages(id,name,sender,body,ts,state,depth,target_sid) VALUES(?,?,?,?,?,?,0,?)",
                ("queued-branch", "分支", "user", "pending", 1, "queued", branch["sid"]),
            )
        source = self.s.agent("本体")
        with self.assertRaises(Conflict):
            self.s.sessions.add_fork_memory(source, self.s.agent("分支"))
        self.assertIsNone(self.s.agent("分支")["memory"])
        with self.s.db:
            self.s.db.execute("DELETE FROM messages WHERE id='queued-branch'")
        graph = long_memory.graph_path(self.s, branch["sid"])
        graph.mkdir(parents=True)
        sentinel = graph / "keep"
        sentinel.write_text("existing")
        with self.assertRaises(Conflict):
            self.s.sessions.add_fork_memory(source, self.s.agent("分支"))
        self.assertEqual(sentinel.read_text(), "existing")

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

    def test_deadline_uses_local_ids_without_confirming_feedback(self):
        self.create()
        original = signal.getsignal(signal.SIGALRM)
        with patch.object(memory_io, "associate", return_value=[]):
            self.hook("first", "桔梗花期")
            memory_io.call(self.db, "feedback", {"text": "下次关注季节"})

        def slow(*_):
            # The App Server treats TimeoutError as an empty socket poll.
            try:
                signal.raise_signal(signal.SIGALRM)
            except TimeoutError:
                self.fail("socket polling swallowed the association deadline")

        with patch.object(memory_io, "associate", side_effect=slow):
            reply = self.hook("second", "桔梗什么时候开花")
        self.assertEqual(signal.getsignal(signal.SIGALRM), original)
        msg = reply["hookSpecificOutput"]["additionalContext"]
        self.assertIn("本地检索", msg)
        self.assertIn("#1", msg)
        self.assertNotIn("花期", msg)
        event = snapshot(self.s, self.agent["sid"])["events"][0]
        self.assertEqual(event["status"], "TimeoutError")
        self.assertEqual([h["id"] for h in event["hits"]], [1])
        self.assertIsNone(self.db.execute("SELECT value FROM meta WHERE key='feedback_ack'").fetchone())
        with patch.object(memory_io, "associate", return_value=[]) as retry:
            self.hook("third", "继续")
            self.assertIn("下次关注季节", retry.call_args.args[-1])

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

    def test_same_turn_inputs_and_single_final(self):
        self.create()
        with patch.object(memory_io, "associate", return_value=[]):
            self.hook("shared-turn", "同一句")
            self.hook("shared-turn", "同一句")
        rows = self.db.execute("SELECT id,op,body FROM node WHERE kind='E' ORDER BY id").fetchall()
        self.assertEqual([(r[1], r[2]) for r in rows], [("shared-turn", "同一句"), ("shared-turn:1", "同一句")])
        memory_io.record_final(self.db, "shared-turn", "本体最终答复")
        memory_io.record_final(self.db, "shared-turn", "本体最终答复")
        answer = self.db.execute("SELECT id,body,ref FROM node WHERE op='shared-turn:a'").fetchone()
        self.assertEqual((answer[1], answer[2]), ("本体最终答复", rows[-1][0]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM node WHERE op='shared-turn:a'").fetchone()[0], 1)

    def test_feedback_waits_for_next_normal_association(self):
        self.create()
        prompts = []

        def associate(_db, _home, _folder, prompt):
            prompts.append(prompt)
            return []

        with patch.object(memory_io, "associate", side_effect=associate):
            self.hook("one", "当前输入")
            result = memory_io.call(self.db, "feedback", {"text": "上一条联想把纠错漏掉了"})
            self.assertIn("下次联想", result)
            self.hook("two", "下一条输入")
        self.assertIn("F 本体反馈 上一条联想把纠错漏掉了", prompts[-1])
        self.assertEqual(prompts[-1].count("下一条输入"), 1)
        self.assertEqual(memory_io.TOOLS[-1]["name"], "feedback")

    def test_feedback_survives_more_than_twelve_timeouts_and_acks_only_sent_feedback(self):
        self.create()
        prompts = []
        calls = 0

        def associate(_db, _home, _folder, prompt):
            nonlocal calls
            calls += 1
            prompts.append(prompt)
            if calls <= 14:
                raise TimeoutError()
            return []

        with patch.object(memory_io, "associate", side_effect=associate):
            self.hook("start", "first")
            memory_io.call(self.db, "feedback", {"text": "需要修正的联想建议"})
            for n in range(13):
                self.hook(f"timeout-{n}", f"期间内容-{n}")
            self.hook("success", "当前问题")
        self.assertIn("需要修正的联想建议", prompts[-1])
        self.assertEqual(prompts[-1].count("当前问题"), 1)
        feedback_id = self.db.execute("SELECT id FROM node WHERE kind='F'").fetchone()[0]
        ack = int(self.db.execute("SELECT value FROM meta WHERE key='feedback_ack'").fetchone()[0])
        current = int(self.db.execute("SELECT value FROM meta WHERE key='current'").fetchone()[0])
        self.assertEqual(ack, feedback_id)
        self.assertLess(ack, current)

    def test_memory_hook_and_mcp_config_include_thread_and_feedback(self):
        self.create()
        thread = "55555555-5555-4555-8555-555555555555"
        with self.s.db:
            self.s.db.execute("UPDATE agents SET thread=? WHERE sid=?", (thread, self.agent["sid"]))

        class Client:
            def __init__(self):
                self.hook = None

            def request(self, method, params):
                if method == "thread/start":
                    self.hook = params["config"]["hooks.UserPromptSubmit"][0]["hooks"][0]["command"]
                    return {"thread": {"id": "probe"}}
                if method == "hooks/list":
                    return {"data": [{"hooks": [{"source": "sessionFlags", "command": self.hook,
                        "eventName": "userPromptSubmit", "enabled": True, "key": "hook", "currentHash": "hash"}]}]}
                return {}

            def disconnect(self):
                pass

        self.s.client = Client()
        config = self.s.thread_options("本体")["config"]
        self.assertIn(thread, self.s.client.hook)
        self.assertIn("feedback", config["mcp_servers.kokoro_memory"]["tools"])
        with patch.object(long_memory.hindsight, "binding", return_value=0):
            tools = self.s.thread_options("本体")["config"]["mcp_servers.kokoro_memory"]["tools"]
            self.assertEqual(set(tools), {"recall", "remember", "reflect"})
            with self.db:
                self.db.execute("INSERT INTO meta VALUES(?,?)", (long_memory.recall_feedback.START, "1"))
            tools = self.s.thread_options("本体")["config"]["mcp_servers.kokoro_memory"]["tools"]
            self.assertEqual(set(tools), {"recall", "remember", "reflect", "feedback"})

    def test_incremental_native_recovery_is_idempotent_and_preserves_ids(self):
        self.create()
        thread = "33333333-3333-4333-8333-333333333333"
        native = self.s.home / "sessions" / "2026" / "12" / "24" / f"rollout-2026-12-24T12-00-00-{thread}.jsonl"
        native.parent.mkdir(parents=True)
        rows = [
            {"type": "session_meta", "payload": {"id": thread}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "sync-turn", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "旧库输入"}]}}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "sync-turn", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "断线期间的追加"}]}}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "sync-turn", "item": {"type": "AgentMessage", "phase": "commentary", "content": [{"type": "text", "text": "不可记录的过程"}]}}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "sync-turn", "item": {"type": "AgentMessage", "phase": "final_answer", "content": [{"type": "text", "text": "可靠终答"}]}}},
            {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "sync-turn"}},
            {"type": "event_msg", "payload": {"type": "item_completed", "thread_id": "another-thread", "turn_id": "private-turn", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "不得跨线程"}]}}},
            {"type": "event_msg", "payload": {"type": "task_complete", "thread_id": "another-thread", "turn_id": "private-turn", "last_agent_message": "错误终答"}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "aborted-turn", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "中断输入"}]}}},
            {"type": "event_msg", "payload": {"type": "turn_aborted", "turn_id": "aborted-turn"}},
        ]
        native.write_text("".join(json.dumps(row) + "\n" for row in rows))
        old_id = long_memory.add(self.db, "sync-turn:0", "E", "旧库输入", "手工修订")
        memory_io.sync_native(self.db, self.s.home, thread)
        memory_io.sync_native(self.db, self.s.home, thread)
        self.assertEqual(self.db.execute("SELECT id,source FROM node WHERE op='sync-turn:0'").fetchone(),
                         (old_id, "手工修订"))
        appended = self.db.execute("SELECT body FROM node WHERE op='sync-turn:1'").fetchone()[0]
        self.assertEqual(appended, "断线期间的追加")
        answer = self.db.execute("SELECT body,ref FROM node WHERE op='sync-turn:a'").fetchone()
        self.assertEqual(answer, ("可靠终答", self.db.execute("SELECT id FROM node WHERE op='sync-turn:1'").fetchone()[0]))
        self.assertFalse(self.db.execute("SELECT 1 FROM node WHERE body='不可记录的过程'").fetchone())
        self.assertFalse(self.db.execute("SELECT 1 FROM node WHERE body IN ('不得跨线程','错误终答','中断输入')").fetchone())

    def test_recovery_matches_input_occurrences_and_keeps_last_reference(self):
        self.create()
        with self.db:
            last = long_memory.add(self.db, "one:1", "E", "相同", "当前输入")
        for _ in range(2):
            memory_io.recover_turn(self.db, "one", ["漏记", "相同"], "相同")
            memory_io.recover_turn(self.db, "two", ["重复", "重复"], "答复")
        self.assertEqual(self.db.execute("SELECT ref FROM node WHERE op='one:a'").fetchone(), (last,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM node").fetchone(), (6,))
        self.assertEqual(len(memory_io.turn_inputs(self.db, "two")), 2)

    def test_recovery_ignores_wrong_native_owner_and_survives_read_failure(self):
        self.create()
        thread = "77777777-7777-4777-8777-777777777777"
        native = self.s.home / "sessions" / "2026" / "12" / "24" / f"rollout-old-{thread}.jsonl"
        native.parent.mkdir(parents=True)
        rows = [
            {"type": "session_meta", "payload": {"id": "unrelated"}},
            {"type": "event_msg", "payload": {"turn_id": "t", "type": "user_message", "message": "other"}},
            {"type": "event_msg", "payload": {"turn_id": "t", "type": "task_complete"}},
        ]
        native.write_text("".join(json.dumps(row) + "\n" for row in rows))
        memory_io.sync_native(self.db, self.s.home, thread)
        self.assertEqual(self.db.execute("SELECT count(*) FROM node").fetchone(), (0,))
        with patch.object(memory_io, "associate", return_value=[]), patch.object(
            memory_io, "sync_native", side_effect=OSError
        ) as read:
            data = dict(prompt="current", turn_id="mine", session_id=thread)
            memory_io.hook(self.db, data, self.s.home, self.path)
            read.assert_called_once_with(self.db, self.s.home, thread)
        self.assertEqual(self.db.execute("SELECT body FROM node").fetchall(), [("current",)])

    def test_delivery_records_only_completed_private_direct_final(self):
        self.create()
        s = self.s
        thread = "44444444-4444-4444-8444-444444444444"
        with s.db:
            s.db.execute("UPDATE agents SET thread=? WHERE sid=?", (thread, self.agent["sid"]))
            s.enqueue("direct", "本体", "user", "直接输入", None, 0)
            s.db.execute("UPDATE messages SET state='running',turn='delivery-turn' WHERE id='direct'")
        with self.db:
            long_memory.add(self.db, "delivery-turn", "E", "直接输入", "当前输入")
        with patch.object(memory_io, "record_final", wraps=memory_io.record_final) as record:
            delivery.handle_event(s, {"method": "turn/completed", "params": {"threadId": thread,
                "turn": {"id": "delivery-turn", "status": "completed", "items": [
                    {"type": "agentMessage", "phase": "commentary", "text": "过程"},
                    {"type": "agentMessage", "phase": "final_answer", "text": "只保存终答"},
                ]}}})
            record.assert_called_once()
            self.assertEqual(record.call_args.args[1:], ("delivery-turn", "只保存终答"))
        self.assertEqual(self.db.execute("SELECT body FROM node WHERE op='delivery-turn:a'").fetchone()[0], "只保存终答")

    def test_locked_memory_does_not_hold_runner_completion(self):
        self.create()
        s = self.s
        thread = "66666666-6666-4666-8666-666666666666"
        with s.db:
            s.db.execute("UPDATE agents SET thread=? WHERE sid=?", (thread, self.agent["sid"]))
            s.enqueue("locked", "本体", "user", "直接输入", None, 0)
            s.db.execute("UPDATE messages SET state='running',turn='locked-turn' WHERE id='locked'")
        with self.db:
            long_memory.add(self.db, "locked-turn", "E", "直接输入", "当前输入")
        with patch("kokoro.core.delivery.sqlite3.connect", side_effect=sqlite3.OperationalError("busy")) as connect:
            delivery.handle_event(s, {"method": "turn/completed", "params": {"threadId": thread,
                "turn": {"id": "locked-turn", "status": "completed", "items": [
                    {"type": "agentMessage", "phase": "final_answer", "text": "任务仍完成"},
                ]}}})
        connect.assert_called_once()
        self.assertEqual(connect.call_args.kwargs["timeout"], 0)
        self.assertEqual(s.one("SELECT state FROM messages WHERE id='locked'")[0], "completed")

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
