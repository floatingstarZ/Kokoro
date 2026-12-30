"""Synthetic, authorized transcripts only. No running Web instance required."""
import sqlite3
import unittest
from unittest.mock import Mock

from kokoro.core.delivery import handle_event
from kokoro.web.phone import encode
from kokoro.web.phone_sync import PhoneSync


class Sync(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.agents = [dict(name="A", sid="a", closed_at=None)]
        self.rows = []
        self.extend(35)
        self.sync = PhoneSync(self.db, self.api)

    def extend(self, count):
        for i in range(len(self.rows), len(self.rows) + count):
            self.rows.append(dict(id=str(i), sender="user", body="same private text", state="completed",
                                  output="example answer", turn="private"))

    def api(self, action, **args):
        if action == "state":
            return dict(selected="A", agents=self.agents, messages=self.rows[-100:])
        self.assertEqual(action, "history")
        anchor = int(args["around"].split(":")[1])
        end = anchor + args["limit"] // 2
        return dict(messages=self.rows[max(0, anchor-30):end], has_newer=end<len(self.rows))

    def pull(self, prev=None):
        return self.sync.pull(dict(sid="a", cursor=prev["cursor"] if prev else "", foreground=True,
                                   view_version=prev.get("view_version") if prev else None))

    def test_unchanged_restart_new_and_edited(self):
        initial = self.pull()
        self.assertTrue(initial["full_page"] and initial["has_more"])
        self.assertEqual(len(initial["messages"]), 30)
        self.sync = PhoneSync(self.db, self.api)
        self.assertEqual(self.pull(initial), {"unchanged": True})
        self.rows[-2]["state"] = "failed"
        self.extend(2)
        patch = self.pull(initial)
        self.assertEqual([m["record"] for m in patch["messages"]], ["msg:33", "msg:35", "msg:36"])
        self.assertNotIn("agents", patch)
        self.assertEqual(self.pull(initial), patch)  # dropped response
        self.assertNotIn("private text", str(list(self.db.iterdump())))
        self.assertNotIn("example answer", str(list(self.db.iterdump())))
        self.agents[0]["closed_at"] = 1
        with self.assertRaises(ValueError):
            self.pull(initial)

    def test_live_replacement_and_short_suffix(self):
        row = self.rows[-1]
        row.update(state="running", output="手机😃" * 4000, activity="rg PRIVATE_TOKEN")
        initial = self.pull()
        self.assertNotIn(b"PRIVATE_TOKEN", encode(initial))
        self.assertIn("查找文件和内容", initial["messages"][-1]["steps"])
        row.update(output=row["output"] + "🧭 后续", activity="fileChange")
        result = self.pull(initial)
        message, = result["messages"]
        self.assertEqual(message["append_output"], "🧭 后续")
        self.assertNotIn("body", message)
        self.assertNotIn("output", message)
        self.assertEqual(message["steps"], ["查找文件和内容", "修改文件"])
        self.assertLess(len(encode(result)), 1024)
        row.update(state="completed", output="修正后的终答", activity="")
        final, = self.pull(result)["messages"]
        self.assertNotIn("append_output", final)
        self.assertEqual(final["output"], "修正后的终答")

    def test_long_gap_and_expired_cursor(self):
        first = last = self.pull()
        self.extend(213)
        seen = []
        for _ in range(12):
            last = self.pull(last)
            seen.extend(m["id"] for m in last["messages"])
            if not last.get("catch_up"):
                break
        self.assertEqual(seen, [str(i) for i in range(35, 248)])
        self.assertTrue(self.pull(first)["full_page"])
        self.assertLessEqual(self.db.execute("SELECT count(*) FROM phone_sync").fetchone()[0], 4)

    def test_short_tool_between_two_polls(self):
        space = Mock(live={})
        for method in ["item/started", "item/completed"]:
            handle_event(space, dict(method=method, params=dict(turnId="t",
                         item=dict(type="commandExecution", command="python -m pytest example"))))
        self.assertEqual(space.live["t"]["steps"], ["运行检查"])
        self.assertEqual(space.live["t"]["activity"], "")
