"""Run with PYTHONPATH=src. Real Web + SQLite, synthetic Codex requests, no worker or PTY."""
import json
import os
import queue
import secrets
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kokoro.core import delivery
from kokoro.core.space import Space
from kokoro.errors import Conflict
from kokoro.runtime import uid
from kokoro.web.server import Handler, WebServer


class NeedsAttention(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cache = "Library/Caches" if os.uname().sysname == "Darwin" else ".cache"
        self.env = {k: os.environ[k] for k in ("PATH", "NODE_PATH", "PLAYWRIGHT_BROWSERS_PATH",
                    "ATTENTION_SHOTS") if k in os.environ}
        self.env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / cache / "ms-playwright"))
        self.env.update(HOME=str(root), TMPDIR=str(root), XDG_CACHE_HOME=str(root / "cache"),
                        CFFIXED_USER_HOME=str(root))
        native = str(root / "empty")
        self.enterContext(patch.dict(os.environ, self.env, clear=True, KOKORO_SPACES=str(root / "spaces"),
                                     KOKORO_NATIVE_HOME=native, CODEX_HOME=native))
        http = self.http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.stopping = threading.Event()
        http.stats = SimpleNamespace(latest=None)
        http.access = secrets.token_urlsafe(32)
        self.s = http.space = Space(root, http.server_port)
        self.addCleanup(self.s.close)
        self.s.connect = self.s.terminal = Mock(side_effect=AssertionError("unexpected native access"))
        self.answer = Mock()
        self.s.client = SimpleNamespace(answer=self.answer, disconnect=lambda: None,
                                        connected=True, drain=lambda: None, events=queue.SimpleQueue())
        self.ids = {}
        self.start = int(time.time()) - 600
        self.agent("总览")
        self.agent("图标检查", owner="总览")
        self.agent("报表导出")
        self.message("总览", "prior", "unconfirmed")
        self.message("图标检查", "active", "running")
        self.message("报表导出", "old", "unknown", body="核对表头、编码和列序。" * 40 + "旧记录末尾")
        self.request("图标检查", 11)

    def agent(self, name, *, owner=None, closed=False):
        self.ids[name] = uid()
        with self.s.db:
            self.s.db.execute("INSERT INTO agents(name,sid,thread,owner_sid,closed_at) VALUES(?,?,?,?,?)",
                              (name, self.ids[name], uid(), self.ids.get(owner), time.time() if closed else None))

    def message(self, name, mid, state, *, body=None, native=False, timer=None):
        self.start += 1
        self.s.db.execute("""INSERT INTO messages(id,name,sender,ts,state,body,target_sid,turn,timer_id,depth)
            VALUES(?,?,'user',?,?,?,?,?,?,?)""", (mid, name, self.start, state, body or mid,
            None if native else self.ids[name], "turn-" + mid if state != "queued" else None, timer, int(not native)))

    def request(self, name, number, kind="commandExecution"):
        turn = self.s.one("SELECT turn FROM messages WHERE name=? AND state='running'", name)["turn"]
        details = dict(threadId=self.s.agent(name)["thread"], turnId=turn, itemId=uid(), reason="仅审批详情可见")
        delivery.handle_event(self.s, dict(id=number, method=f"item/{kind}/requestApproval", params=details))
        self.assertEqual(self.s.approvals[name]["id"], number)

    def resolve(self, number):
        delivery.handle_event(self.s, dict(method="serverRequest/resolved", params=dict(requestId=number)))

    def run_browser(self, case):
        self.s.db.commit()
        count = self.s.one("SELECT count(*) FROM messages")[0]
        queued = "SELECT rowid,* FROM messages WHERE state='queued' ORDER BY rowid"
        before = self.s.rows(queued)
        if case == "rename":
            for row in before:
                row["name"] = "报表复核"  # The other client renames the queue with its owner.
        self.env.update(TAB_KEY=self.http.access, ATTENTION_IDS=json.dumps(self.ids),
                        ATTENTION_TOKEN=self.s.approvals.get("图标检查", {}).get("token", ""))
        threading.Thread(target=self.http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.http.shutdown)
        result = subprocess.run(["node", Path(__file__).with_suffix(".cjs"),
                                 f"http://127.0.0.1:{self.http.server_port}", case], env=self.env, timeout=45)
        self.s.terminal.assert_not_called()
        self.assertEqual(self.s.rows(queued), before)
        self.assertEqual(result.returncode, 0, case)
        self.assertEqual(self.s.one("SELECT count(*) FROM messages")[0], count)
        return {m["id"]: m["state"] for m in self.s.rows("SELECT id,state FROM messages")}

    def test_scope(self):
        self.agent("已归档", closed=True)
        self.message("已归档", "archive", "unknown")
        self.message("图标检查", "terminal", "unknown", native=True, body="核对终端结果")
        self.message("图标检查", "clock", "unknown", timer="timer", body="核对定时结果")
        for i in range(105):
            self.message("图标检查", f"later{i}", "queued")
        for state in ("failed", "interrupted", "queued", "sending", "cancelled", "running"):
            self.agent(state)
            self.message(state, state, state, body="无关会话正文")
        self.request("running", 12, "fileChange")
        self.resolve(12)
        self.assertEqual(set(self.s.approvals), {"图标检查"})
        rows = self.run_browser("scope")
        self.answer.assert_called_once_with(11, {"decision": "decline"})
        self.assertEqual(rows["archive"], "unconfirmed")
        self.assertEqual(rows["clock"], "unconfirmed")
        self.assertTrue(self.s.agent("已归档")["closed_at"])
        self.assertEqual({mid for mid, state in rows.items() if state == "unknown"}, {"old", "terminal"})

    def test_narrow_queue(self):
        for i in range(25):
            self.message("总览", f"overview{i}", "completed", body=f"之前读到的第 {i} 组进展。")
        for i in range(105):
            self.message("报表导出", f"q{i}", "queued")
        self.assertFalse(any(m["id"] == "old" for m in self.s.history("报表导出")))
        rows = self.run_browser("narrow")
        self.answer.assert_called_once_with(11, {"decision": "accept"})
        self.assertEqual(rows["old"], "unconfirmed")
        self.assertEqual(list(rows.values()).count("queued"), 105)

    def test_replaced_approval(self):
        old = self.s.approvals["图标检查"]["token"]
        self.resolve(11)
        self.request("图标检查", 12, "fileChange")
        current = self.s.approvals["图标检查"]["token"]
        for name, token in (("图标检查", old), ("总览", current)):
            with self.assertRaises(Conflict):
                self.s.action(dict(action="approval", sid=self.ids[name], token=token, allow=True))
        self.answer.assert_not_called()
        self.assertEqual(self.s.approvals["图标检查"]["token"], current)

    def test_replacement_between_list_and_detail(self):
        snapshot = self.s.state_view
        listed = False

        def replace_request(name, **kwargs):
            nonlocal listed
            # Between showing the list and opening the item, the turn requests a new approval.
            if kwargs.get("panel") == "attention":
                listed = True
            elif listed and self.s.approvals.get("图标检查", {}).get("id") == 11:
                self.resolve(11)
                self.request("图标检查", 12, "fileChange")
            return snapshot(name, **kwargs)

        self.s.state_view = replace_request
        self.run_browser("replaced")
        self.answer.assert_called_once_with(12, {"decision": "decline"})

    def test_switch_during_detail_and_approval(self):
        rows = self.run_browser("switchItems")
        self.answer.assert_called_once_with(11, {"decision": "decline"})
        self.assertEqual(rows["old"], "unknown")

    def test_stale_approval(self):
        self.resolve(11)
        self.request("图标检查", 13, "fileChange")
        rows = self.run_browser("race")
        self.answer.assert_called_once_with(13, {"decision": "decline"})
        self.assertEqual(rows["old"], "unknown")

    def test_pending_approval(self):
        self.run_browser("heldApproval")
        self.answer.assert_called_once_with(11, {"decision": "accept"})

    def test_pending_review(self):
        self.assertEqual(self.run_browser("heldReview")["old"], "unconfirmed")
        self.answer.assert_not_called()

    def test_new_token_while_pending(self):
        snapshot = self.s.state_view

        def replace_request(name, **kwargs):
            if kwargs.get("sid") == self.ids["报表导出"] and self.s.approvals.get("图标检查", {}).get("id") == 11:
                self.resolve(11)
                self.request("图标检查", 12, "fileChange")
            return snapshot(name, **kwargs)

        self.s.state_view = replace_request
        self.run_browser("newToken")
        self.answer.assert_called_once_with(12, {"decision": "decline"})

    def test_retry_after_failed_write_and_read(self):
        self.run_browser("retry")
        self.answer.assert_called_once_with(11, {"decision": "decline"})

    def stale_review(self, change):
        if change == "rename":
            # Rename a synthetic, unstarted session without contacting a native thread.
            self.s.db.execute("UPDATE agents SET thread=NULL WHERE name='报表导出'")
            self.s.archive.bind(self.s.agent("报表导出"))
        if change == "reopen":
            self.s.db.execute("UPDATE agents SET closed_at=? WHERE name='报表导出'", (time.time(),))
        for i in range(105):
            self.message("报表导出", f"q{i}", "queued")
        trace = []
        self.s.db.set_trace_callback(trace.append)
        rows = self.run_browser(change)
        self.s.db.set_trace_callback(None)
        self.assertFalse(any("SET state='unconfirmed'" in q for q in trace))
        self.assertEqual(rows["old"], "unknown")
        self.assertEqual(bool(self.s.by_sid(self.ids["报表导出"])["closed_at"]), change == "close")
        self.answer.assert_not_called()

    def test_reopened_during_dialog(self):
        self.stale_review("reopen")

    def test_closed_during_dialog(self):
        self.stale_review("close")

    def test_renamed_during_dialog(self):
        self.stale_review("rename")

    def test_approval_outside_window(self):
        for i in range(105):
            self.message("图标检查", f"q{i}", "queued")
        self.run_browser("deepApproval")
        self.answer.assert_called_once_with(11, {"decision": "decline"})

    def test_approval_above_viewport(self):
        for i in range(30):
            self.message("图标检查", f"q{i}", "queued")
        self.run_browser("recentApproval")
        self.answer.assert_called_once_with(11, {"decision": "decline"})

    def test_conflicting_approval_source(self):
        self.s.db.execute("UPDATE messages SET target_sid=? WHERE id='active'", (self.ids["报表导出"],))
        self.run_browser("invalidApproval")
        self.answer.assert_not_called()

    def test_conflicting_request_ids(self):
        self.agent("素材")
        self.message("素材", "asset", "running")
        self.request("素材", 11, "fileChange")
        self.run_browser("duplicateRequest")
        self.answer.assert_not_called()

    def test_conflicting_request_thread(self):
        self.s.approvals["图标检查"]["details"]["threadId"] = self.s.agent("总览")["thread"]
        self.run_browser("wrongThread")
        self.answer.assert_not_called()

    def test_duplicate_and_conflicting_rows(self):
        self.run_browser("duplicate")
        self.answer.assert_not_called()

    def check_consistency(self, case):
        self.agent("素材")
        self.message("素材", "asset", "running")
        self.request("素材", 12, "fileChange")
        self.agent("档案")
        self.message("报表导出" if case == "atReview" else "档案", "archive", "unknown")
        self.agent("普通排队")
        self.message("普通排队", "queue", "queued")
        rows = self.run_browser(case)
        self.assertEqual({mid for mid, state in rows.items() if state == "unknown"}, {"archive", "old"})

    def test_consistency_of_list(self):
        self.check_consistency("inconsistent")
        self.answer.assert_not_called()

    def test_consistency_after_approval(self):
        self.check_consistency("afterApproval")
        self.answer.assert_called_once_with(11, {"decision": "decline"})
        self.assertEqual(set(self.s.approvals), {"素材"})

    def test_consistency_at_review(self):
        for i in range(105):
            self.message("报表导出", f"q{i}", "queued")
        self.check_consistency("atReview")
        self.answer.assert_not_called()

    def test_noop_review(self):
        rows = self.run_browser("noop")
        self.answer.assert_not_called()
        self.assertEqual(rows["old"], "unknown")
        self.assertEqual(rows["prior"], "unconfirmed")

    def test_empty_and_unavailable(self):
        self.resolve(11)
        self.s.action(dict(action="review", sid=self.ids["报表导出"], id="old"))
        rows = self.run_browser("empty")
        self.answer.assert_not_called()
        self.assertNotIn("unknown", rows.values())


if __name__ == "__main__":
    unittest.main(verbosity=2)
