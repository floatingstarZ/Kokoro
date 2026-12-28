"""Native same-turn owner inputs remain independent history/search records."""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from kokoro.core import delivery
from kokoro.core.archive import Rollout
from kokoro.core.history import _records, history_page, search_history
from kokoro.core.long_memory import graph_path
from kokoro.core.space import Space


class NativeInputs(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(
            os.environ,
            clear=True,
            HOME=str(self.root),
            PATH=os.environ["PATH"],
            KOKORO_SPACES=str(self.root / "spaces"),
            KOKORO_NATIVE_HOME=str(self.root / "native"),
        ))
        self.enterContext(patch.object(Space, "connect", side_effect=AssertionError("unexpected native access")))
        self.space = Space(self.root)
        self.addCleanup(self.space.close)
        self.agent = self.space.sessions.create("owner")
        self.space.sessions.create("peer")
        with self.space.db:
            self.space.db.execute("UPDATE agents SET thread=? WHERE sid=?", ("thread-owner", self.agent["sid"]))
        self.agent = self.space.agent("owner")

    def task(self, key, turn, body, *, sender="user", depth=0, timer=None, sender_sid=None):
        self.space.enqueue(key, "owner", sender, body, timer, depth)
        with self.space.db:
            self.space.db.execute(
                "UPDATE messages SET state='running',turn=?,sender_sid=? WHERE id=?",
                (turn, sender_sid, key),
            )
        return self.space.one("SELECT * FROM messages WHERE id=?", key)

    def native_item(self, turn, item_id, body, *, client_id="owner-terminal"):
        item = {"id": item_id, "type": "userMessage", "content": [{"type": "inputText", "text": body}]}
        if client_id:
            item["clientId"] = client_id
        delivery.handle_event(self.space, {
            "method": "item/started",
            "params": {
                "threadId": "thread-owner",
                "turnId": turn,
                "item": item,
            },
        })

    def complete(self, turn, text):
        delivery.handle_event(self.space, {
            "method": "turn/completed",
            "params": {"threadId": "thread-owner", "turn": {
                "id": turn, "status": "completed",
                "items": [{"id": "final-" + turn, "type": "agentMessage", "phase": "final_answer", "text": text}],
            }},
        })

    def test_duplicate_owner_inputs_are_ordered_idempotent_and_searchable(self):
        parent = self.task("owner-task", "turn-owner", "重复输入")
        self.native_item("turn-owner", "item-owner-1", "重复输入")
        self.native_item("turn-owner", "item-owner-2", "重复输入")
        self.native_item("turn-owner", "item-owner-2", "重复输入")  # native event replay
        self.complete("turn-owner", "唯一终答")

        rows = self.space.history("owner")
        self.assertEqual([row["body"] for row in rows], ["重复输入", "重复输入"])
        self.assertEqual(sum(bool(row.get("output")) for row in rows), 1)
        self.assertEqual(next(row["output"] for row in rows if row.get("output")), "唯一终答")
        self.assertEqual(self.space.one("SELECT body FROM messages WHERE id=?", parent["id"])["body"], "重复输入")
        self.assertEqual(self.space.one("SELECT count(*) n FROM native_inputs WHERE message_id=?", parent["id"])["n"], 2)
        read_rows = self.space.action({"action": "read", "sid": self.agent["sid"], "limit": 100})
        self.assertEqual(sum(bool(row["output"]) for row in read_rows), 1)
        self.assertEqual(next(row["output"] for row in read_rows if row["output"]), "唯一终答")
        peer_rows = self.space.action({"action": "read", "name": "owner", "limit": 100}, sender="peer")
        self.assertEqual([row["body"] for row in peer_rows], ["重复输入"])
        self.assertEqual(peer_rows[0]["output"], "")
        status = self.space.action({"action": "status", "id": parent["id"]}, sender="peer")
        self.assertEqual(status["output"], "")

        sid = self.agent["sid"]
        result = search_history(self.space, sid, "重复输入")
        self.assertEqual(len(result["hits"]), 2)
        # A page may end between additions and the original message.
        resumed = search_history(self.space, sid, "重复输入", start="msg:owner-task")
        self.assertEqual([hit["record"] for hit in resumed["hits"]], ["msg:owner-task"])
        answer = search_history(self.space, sid, "唯一终答")["hits"]
        self.assertEqual(len(answer), 1)
        self.assertTrue(answer[0]["record"].startswith("input:"))
        with closing(sqlite3.connect(self.space.database.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            queries = []
            db.set_trace_callback(queries.append)
            list(_records(db, self.space.by_sid(sid), (), {}, None))
            self.assertEqual(sum("native_inputs" in query for query in queries), 1)
        page = history_page(self.space, sid, None, around=answer[0]["record"])
        self.assertIn(answer[0]["record"], [row["record"] for row in page["messages"]])

    def test_group_start_allows_plain_owner_append_but_excludes_peer_and_timer(self):
        group = "【群聊 讨论】主人\n群聊起始内容"
        group_task = self.task("group-task", "turn-group", group, depth=1)
        self.native_item("turn-group", "group-item", group)
        self.native_item("turn-group", "owner-append", "主人追加术语")
        self.complete("turn-group", "群聊轮终答")
        group_rows = [row for row in self.space.history("owner") if row["turn"] == "turn-group"]
        self.assertEqual([row["body"] for row in group_rows], [group, "主人追加术语"])
        self.assertEqual(sum(bool(row.get("output")) for row in group_rows), 1)
        self.assertEqual(search_history(self.space, self.agent["sid"], "主人追加术语")["hits"][0]["question"][1], "主人追加术语")
        self.assertEqual(self.space.one("SELECT body FROM messages WHERE id=?", group_task["id"])["body"], group)

        peer = self.task("peer-task", "turn-peer", "[KoKoRo peer: peer]\n同伴上下文", sender="peer", depth=1)
        self.native_item("turn-peer", "peer-item", "[KoKoRo peer: peer]\n同伴上下文")
        self.native_item("turn-peer", "not-owner", "不可归属的追加上下文")
        timer = self.task("timer-task", "turn-timer", "内部定时输入", timer="timer-id")
        self.native_item("turn-timer", "timer-item", "内部定时输入")
        self.native_item("turn-timer", "timer-extra", "不可归属的定时上下文")
        self.assertEqual(self.space.one("SELECT count(*) n FROM native_inputs WHERE message_id IN (?,?)",
                                        peer["id"], timer["id"])["n"], 0)
        self.assertFalse(search_history(self.space, self.agent["sid"], "不可归属的追加上下文")["hits"])

    def test_cold_recovery_is_idempotent_and_requires_known_owner_route(self):
        direct = self.task("old-owner", "old-turn", "冷恢复首条")
        timer = self.task("old-timer", "old-timer-turn", "定时原文", timer="timer-id")
        with self.space.db:
            # Prior index_native rows had neither route SID.
            self.space.db.execute("UPDATE messages SET target_sid=NULL WHERE id=?", (direct["id"],))
        rollout_path = self.root / "synthetic-rollout.jsonl"
        events = [
            {"type": "session_meta", "payload": {"id": "thread-owner"}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "old-turn",
             "item": {"id": "old-1", "type": "UserMessage", "clientId": "owner-terminal",
                      "content": [{"type": "text", "text": "冷恢复首条"}]}}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "old-turn",
             "item": {"id": "old-2", "type": "UserMessage", "client_id": "owner-terminal",
                      "content": [{"type": "text", "text": "冷恢复追加"}]}}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "old-timer-turn",
             "item": {"id": "timer-extra", "type": "UserMessage", "content": [{"type": "text", "text": "不归属定时输入"}]}}},
            {"type": "event_msg", "payload": {"type": "item_completed", "turn_id": "old-turn",
             "item": {"id": "peer-extra", "type": "UserMessage", "clientId": "owner-terminal",
                      "content": [{"type": "text", "text": "[KoKoRo peer: peer]\n不归属同伴输入"}]}}},
        ]
        rollout_path.write_text("".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
        rollout = Rollout()
        rollout.read(rollout_path, "thread-owner")
        original_rows = rollout.rows
        scans = []

        def counted_rows():
            scans.append(1)
            return original_rows()

        rollout.rows = counted_rows
        self.space.archive.rollouts["thread-owner"] = rollout
        self.space.archive.recover_native_inputs(self.agent)
        self.space.archive.recover_native_inputs(self.agent)
        self.assertEqual(len(scans), 1)
        self.assertEqual(self.space.one("SELECT count(*) n FROM native_inputs WHERE message_id=?", direct["id"])["n"], 2)
        self.assertEqual(self.space.one("SELECT count(*) n FROM native_inputs WHERE message_id=?", timer["id"])["n"], 0)
        self.assertFalse(search_history(self.space, self.agent["sid"], "不归属同伴输入")["hits"])

    def test_chat_receipt_envelope_without_client_id_is_not_local_but_terminal_append_is(self):
        envelope = "【回信 · #42】同伴 向导\n原群聊回信"
        parent = self.task("chat-receipt-42", "turn-receipt", envelope, sender="peer", depth=1)
        self.native_item("turn-receipt", "receipt-envelope", envelope, client_id=None)
        self.native_item("turn-receipt", "terminal-append", "只给本机看的补充", client_id="owner-terminal")
        self.complete("turn-receipt", "不得回流的混合终答")

        rows = [row for row in self.space.history("owner") if row["turn"] == "turn-receipt"]
        self.assertEqual([row["body"] for row in rows], [envelope, "只给本机看的补充"])
        self.assertEqual(rows[1]["sender"], "user")
        self.assertEqual(rows[1]["depth"], 0)
        self.assertEqual(sum(bool(row.get("output")) for row in rows), 1)
        self.assertEqual(self.space.one("SELECT body FROM messages WHERE id=?", parent["id"])["body"], envelope)
        self.assertEqual(search_history(self.space, self.agent["sid"], "只给本机看的补充")["hits"][0]["question"][1],
                         "只给本机看的补充")
        peer_rows = self.space.action({"action": "read", "name": "owner", "limit": 100}, sender="peer")
        # Chat receipts belong to the recipient's inbox. A third party must
        # see neither the envelope nor the private addition or mixed final.
        self.assertFalse([row for row in peer_rows if row.get("turn") == "turn-receipt"])
        self.assertNotIn("只给本机看的补充", str(peer_rows))
        self.assertNotIn("不得回流的混合终答", str(peer_rows))

    def test_mixed_turn_final_is_not_recorded_as_private_memory(self):
        agent = self.space.action({"action": "create", "name": "memo", "memory": {"worker": False}})
        with self.space.db:
            self.space.db.execute("UPDATE agents SET thread=? WHERE sid=?", ("thread-memo", agent["sid"]))
        self.space.enqueue("memo-task", "memo", "user", "主人原始问题", None, 0)
        with self.space.db:
            self.space.db.execute("UPDATE messages SET state='running',turn=? WHERE id=?",
                                  ("turn-memo", "memo-task"))
        self.space.capture_native_input("thread-memo", "turn-memo", {
            "type": "userMessage", "id": "memo-original", "clientId": "owner-terminal",
            "content": [{"type": "inputText", "text": "主人原始问题"}],
        })
        self.space.capture_native_input("thread-memo", "turn-memo", {
            "type": "userMessage", "id": "memo-private", "clientId": "owner-terminal",
            "content": [{"type": "inputText", "text": "本机私下追加"}],
        })
        delivery.handle_event(self.space, {
            "method": "turn/completed",
            "params": {"threadId": "thread-memo", "turn": {
                "id": "turn-memo", "status": "completed",
                "items": [{"type": "agentMessage", "phase": "final_answer", "text": "混合轮最终答复"}],
            }},
        })
        with closing(sqlite3.connect(graph_path(self.space, agent["sid"]) / "graph.db")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM node").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
