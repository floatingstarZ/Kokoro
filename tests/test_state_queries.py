"""Exercise state polling and switches on a disposable Space without a runner."""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kokoro.core.space import Space
from kokoro.errors import RequestError
from kokoro.runtime import space_dir
from kokoro.web.server import Handler, WebServer


class StateQueries(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(root), KOKORO_SPACES=str(root / "spaces"),
                                     CODEX_HOME=str(root / "empty"), KOKORO_NATIVE_HOME=str(root / "empty")))
        self.s = Space(root)
        self.addCleanup(self.s.close)
        self.s.connect = self.s.terminal = lambda *args: self.fail("unexpected native access")
        self.sid = self.s.sessions.create("甲")["sid"]
        self.other = self.s.sessions.create("乙")["sid"]

    def web(self):
        server = WebServer(("127.0.0.1", 0), Handler)
        server.space = self.s
        server.stats = SimpleNamespace(latest=None)
        server.stopping = threading.Event()
        self.addCleanup(server.server_close)
        self.addCleanup(server.terminal.shutdown)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

        def state(status=200, **fields):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                conn.request("POST", "/api", json.dumps(dict(action="state", **fields)),
                             {"X-KoKoRo": "1", "X-Space-Key": server.access, "Content-Type": "application/json"})
                response = conn.getresponse()
                result = json.loads(response.read())
                self.assertEqual(response.status, status, result)
                return result
            finally:
                conn.close()

        return state

    def test_switch_queue_update_and_cancel(self):
        s = self.s
        empty = s.snapshot("甲", panel="")
        self.assertEqual(empty["messages"], [])
        version = empty["history_version"]
        with patch.object(s, "_agent_rows", wraps=s._agent_rows) as query:
            self.assertIsNone(s.snapshot("甲", history_version=version)["messages"])
            self.assertEqual(s.snapshot("乙", history_version=version)["messages"], [])
            query.assert_not_called()
        mid = s.action(dict(action="send", sid=self.sid, text="任务"))["id"]
        queued = s.snapshot("甲", history_version=version)
        self.assertEqual(queued["agents"][0]["queued"], 1)
        self.assertEqual(queued["messages"][0]["id"], mid)
        s.action(dict(action="drop", sid=self.sid, id=mid))
        cancelled = s.snapshot("甲", history_version=queued["history_version"])
        self.assertEqual(cancelled["messages"][0]["state"], "cancelled")
        self.assertEqual(cancelled["agents"][0]["queued"], 0)
        with s.db:
            s.db.execute("UPDATE messages SET state='failed', output='新结果' WHERE id=?", (mid,))
        updated = s.snapshot("甲", history_version=cancelled["history_version"])
        self.assertEqual(updated["agents"][0]["state"], "failed")
        self.assertEqual(updated["messages"][0]["output"], "新结果")
        self.assertEqual(s.action(dict(action="list"))["agents"], s.agents())

    def test_scoped_status_only_returns_indexed_final_answers(self):
        s = self.s
        query = dict(action="status", sid=self.sid, final_only=True)
        mid = s.action(dict(action="send", sid=self.sid, text="私密问题"))["id"]
        self.assertEqual(s.action(query), dict(target_sid=self.sid, state="queued", queued=1))
        with self.assertRaises(RequestError):
            s.action(dict(query, sid=None, id=mid))
        with self.assertRaises(RequestError):
            s.action(dict(query, sid=self.other, id=mid))
        with s.db:
            s.enqueue("peer", "甲", "乙", "委托", None, 1)
            s.enqueue("timer", "甲", "user", "定时", "timer", 1)
        for key in ("peer", "timer", "missing"):
            with self.assertRaises(RequestError):
                s.action(dict(query, id=key))
        for state in ("running", "failed", "unknown", "completed"):
            with s.db:
                s.db.execute("UPDATE messages SET state=?,output='过程或报错' WHERE id=?", (state, mid))
            self.assertEqual(s.action(dict(query, id=mid)),
                             dict(target_sid=self.sid, id=mid, state=state, answer=None))
        with s.db:
            s.replies.add(mid, 1, "最终答复")
        self.assertEqual(s.action(dict(query, id=mid))["answer"], "最终答复")
        self.assertEqual(s.action(dict(action="status", id=mid))["output"], "过程或报错")

    def test_local_additions_are_batched_and_hidden_from_peers(self):
        with self.s.db:
            self.s.db.executemany(
                """INSERT INTO messages(id,name,sender,body,ts,state,depth)
                   VALUES(?,'甲','user','【群聊 · 群】主人',?,'completed',1)""",
                [(f"chat-job-{i}", i) for i in range(100)],
            )
            self.s.db.executemany(
                """INSERT INTO native_inputs(id,message_id,item_id,body,ts)
                   VALUES(?,?,?,'本机私下追加',?)""",
                [(str(i), f"chat-job-{i}", str(i), i) for i in range(100)],
            )
        queries = []
        self.s.db.set_trace_callback(queries.append)
        try:
            rows = self.s.history("甲", limit=100)
            self.assertEqual(sum(r["body"] == "本机私下追加" for r in rows), 100)
            self.assertEqual(sum("FROM native_inputs" in q for q in queries), 1)
            queries.clear()
            self.assertEqual(self.s.action(dict(action="read", name="甲", limit=100), sender="乙"), [])
            self.assertLessEqual(len(queries), 2)
            self.assertTrue(all("SELECT 1 FROM native_inputs" in q for q in queries if "native_inputs" in q))
        finally:
            self.s.db.set_trace_callback(None)

    def test_read_does_not_query_agent_for_each_message(self):
        with self.s.db:
            self.s.db.executemany("INSERT INTO messages(id,name,ts,state) VALUES(?,'甲',?,'completed')",
                                  ((str(i), i) for i in range(100)))
        queries = []
        self.s.db.set_trace_callback(queries.append)
        try:
            for limit in (1, 100):
                queries.clear()
                rows = self.s.action(dict(action="read", name="甲", limit=limit), sender="乙")
                self.assertEqual(len(rows), limit)
                self.assertLessEqual(len(queries), 2)
        finally:
            self.s.db.set_trace_callback(None)

    def test_order_limit_pin_and_early_reply(self):
        s = self.s
        with s.db:
            s.db.executemany("""INSERT INTO messages(id,name,ts,state,output) VALUES(?,'甲',?,'completed',?)""",
                             ((str(i), 42 if i < 101 else 1, str(i)) for i in range(102)))
            s.replies.add("0", 42, "最终回复")
        view = s.snapshot("甲")
        self.assertEqual([m["id"] for m in view["messages"]], [str(i) for i in range(2, 102)])
        self.assertEqual(view["agents"][0]["updated"], 42)
        self.assertEqual(s.history("甲", 1)[0]["id"], "101")
        early = s.snapshot("甲", reply=1, history_version=view["history_version"])
        self.assertTrue(early["messages"][0]["earlier"])
        self.assertEqual(early["messages"][0]["output"], "最终回复")
        self.assertEqual(len(early["messages"]), 101)
        s.action(dict(action="pin", sid=self.other, pinned=True))
        self.assertEqual(s.snapshot(None)["agents"][0]["sid"], self.other)
        s.action(dict(action="pin", sid=self.sid, pinned=True))
        self.assertEqual([a["sid"] for a in s.snapshot(None)["agents"]], [self.sid, self.other])

    def test_dynamic_state_and_fork_do_not_leak_between_responses(self):
        s = self.s
        goal = dict(accepted=[], count=2, paused=False, objective="检查")
        with s.db:
            s.db.execute("UPDATE agents SET thread='child', parent_sid=?, goal=? WHERE name='甲'",
                         (self.other, json.dumps(goal)))
            s.db.execute("INSERT INTO messages(id,name,turn,state,ts) VALUES('m','甲','t','running',2)")
        s.archive.inherited["child"] = [dict(source_thread="root", body="来源", inherited=True)]
        s.live["t"] = dict(output="一", final="内部")
        first = s.snapshot("甲")
        self.assertIsNone(first["history_version"])
        self.assertEqual(first["messages"][0]["body"], "来源")
        self.assertEqual(first["messages"][1]["output"], "一")
        self.assertNotIn("final", first["messages"][1])
        first["agents"][0]["goal"]["done"] = 2
        first["agents"][0]["name"] = "改动"
        s.approvals["甲"] = dict(token="test")
        s.live["t"]["output"] += "二"
        tty = SimpleNamespace(process=SimpleNamespace(poll=lambda: None), viewer=True, close=lambda: None)
        s.terminals["甲"] = tty
        second = s.snapshot("甲")
        agent = second["agents"][0]
        self.assertEqual((agent["name"], agent["state"], agent["terminal"]), ("甲", "waiting", "attached"))
        self.assertEqual((agent["fork_root"], agent["goal"]["done"], second["goal"]), ("root", 0, goal))
        self.assertEqual(second["messages"][1]["output"], "一二")
        self.assertEqual(second["running_count"], 1)

    def test_rollback_does_not_publish_uncommitted_rows(self):
        s = self.s
        s.snapshot("甲")
        s.db.execute("INSERT INTO messages(id,name,state) VALUES('x','甲','queued')")
        pending = s.snapshot("甲")
        self.assertEqual(pending["agents"][0]["queued"], 1)
        self.assertIsNone(pending["history_version"])
        self.assertTrue(s.db.in_transaction)
        s.db.rollback()
        current = s.snapshot("甲")
        self.assertEqual(current["agents"][0]["queued"], 0)
        self.assertEqual(current["messages"], [])

    def test_external_commit_during_http_read_and_reply_refresh(self):
        s, state = self.s, self.web()
        with s.db:
            s.db.execute("INSERT INTO messages(id,name,state,output) VALUES('m','甲','completed','旧')")
            s.replies.add("m", 1, "旧")
        other = sqlite3.connect(space_dir(s.cwd) / "space.sqlite", check_same_thread=False)
        self.addCleanup(other.close)
        history = s._history

        def write_during_read(*args):
            with other:
                other.execute("UPDATE messages SET output='新' WHERE id='m'")
                other.execute("INSERT INTO messages(id,name,state) VALUES('n','甲','queued')")
            return history(*args)

        with patch.object(s, "_history", side_effect=write_during_read):
            before = state(sid=self.sid, name="乙", reply_version=None)
        self.assertEqual(before["selected"], "甲")
        self.assertEqual(before["agents"][0]["queued"], 0)
        self.assertEqual([m["output"] for m in before["messages"]], ["旧"])
        self.assertEqual(before["replies"]["items"][0]["preview"], "旧")
        after = state(sid=self.sid, history_version=before["history_version"],
                      reply_version=before["replies"]["version"])
        self.assertEqual(after["agents"][0]["queued"], 1)
        self.assertEqual([m["id"] for m in after["messages"]], ["m", "n"])
        self.assertEqual(after["messages"][0]["output"], "新")
        self.assertEqual(after["replies"]["items"][0]["preview"], "新")
        self.assertNotIn("items", state(reply_version=after["replies"]["version"])["replies"])

    def test_network_window_and_old_clients(self):
        s, state = self.s, self.web()
        with s.db:
            s.db.executemany("""INSERT INTO messages(id,name,sender,ts,state,body) VALUES(?,'甲','乙',5,?,'消息')""",
                             ((str(i), "queued" if i == 0 else "completed") for i in range(43)))
            s.db.execute("UPDATE messages SET sender_sid=?,target_sid='old',reply_to='0' WHERE id='42'", (self.sid,))
            s.db.execute("INSERT INTO messages(id,name,sender,state) VALUES('u','甲','user','queued')")
            s.db.execute("INSERT INTO messages(id,name,sender,timer_id,state) VALUES('t','甲','乙','test','queued')")
        flow = state(panel="network")["flow"]
        self.assertEqual([m["id"] for m in flow], [str(i) for i in range(42, 2, -1)] + ["0"])
        self.assertTrue(flow[-1]["answered"])
        # Never infer an old endpoint from the current holder of its name.
        self.assertEqual((flow[0]["sender_sid"], flow[0]["target_sid"]), (self.sid, "old"))
        self.assertIsNone(flow[-1]["sender_sid"])
        self.assertEqual(len(state(name="甲", flow=True)["flow"]), 20)
        self.assertEqual(state(name="甲")["messages"][-1]["id"], "t")
        self.assertEqual(state(sid="missing", status=404)["code"], "session_missing")
        self.assertEqual(state(name="甲", reply=1, status=400)["code"], "invalid_request")
        self.assertFalse(s.db.in_transaction)
        self.assertEqual(state()["messages"], [])
        self.assertEqual(state(name="")["selected"], "")

    def test_rename_then_reuse_old_name(self):
        s, state = self.s, self.web()
        s.action(dict(action="send", sid=self.sid, text="原消息"))
        before = state(name="甲")
        s.sessions.rename(self.sid, "丙")
        new_sid = s.sessions.create("甲")["sid"]
        renamed = state(sid=self.sid, history_version=before["history_version"])
        self.assertEqual((renamed["selected"], renamed["messages"][0]["body"]), ("丙", "原消息"))
        self.assertEqual(state(sid=new_sid, history_version=before["history_version"])["messages"], [])


if __name__ == "__main__":
    unittest.main()
