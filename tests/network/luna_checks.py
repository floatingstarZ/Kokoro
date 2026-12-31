"""Exercise actual Codex hook dispatch and MCP with an isolated loopback model."""

import fcntl
import json
import shutil
import sqlite3
import threading
from contextlib import closing

from web_checks import WebLab

from kokoro.core.long_memory import add, graph_path
from kokoro.memory import feedback, native


class LunaLab(WebLab):
    def create_workspace(self):
        self.server.release.set()
        self.server.wire_probe_model = "gpt-6.3-astra"
        agent = self.s.action(
            dict(action="create", name="memorytest", memory=dict(worker=False, workspace=True))
        )
        folder = graph_path(self.s, agent["sid"])
        home = self.s.home.parent / "luna" / folder.name
        home.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.s.home / "config.toml", home / "config.toml")
        db = self.enterContext(closing(sqlite3.connect(folder / "graph.db")))
        with db:
            add(db, "old", "E", "The Zephyr meeting uses room delta.", "历史用户")
            add(db, "new", "E", "New policy for Zephyr meetings: room blue.", "历史用户")
        return agent["sid"], folder, db

    def test_completed_main_does_not_receive_a_late_review(self):
        _, folder, db = self.create_workspace()
        waiting, release, returned = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def respond(body):
            if body.get("model") == "gpt-6-luna":
                waiting.set()
                release.wait(15)
                returned.set()
                return json.dumps(dict(slots=[dict(indices=[0], confidence=0.81, reason="late")]))
            # Ensure the reviewer is running before the simulated Main ends without tools.
            waiting.wait(7)
            return "short answer"

        self.server.final = respond
        self.s.action(dict(action="send", name="memorytest", text="Which room for Zephyr?"))
        self.until(lambda: self.done("memorytest", 1), 18)
        self.assertTrue(waiting.is_set())
        self.assertFalse(returned.is_set())
        event, status = db.execute("SELECT event,status FROM luna_sample").fetchone()
        self.assertEqual(status, "late")
        self.assertEqual(db.execute("SELECT count(*) FROM node WHERE source='本体终答'").fetchone()[0], 1)
        release.set()

        def reviewer_finished():
            if not db.execute("SELECT 1 FROM meta WHERE key='luna_v2'").fetchone():
                return False
            with (folder / "luna" / "review.lock").open() as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
            return True

        self.until(reviewer_finished, 8)
        self.assertTrue(returned.is_set())
        self.assertIsNone(native.collect(db))
        self.assertEqual(db.execute("SELECT count(*) FROM luna_packet WHERE revision=1").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            feedback.save(db, dict(sample=event, revision=1, feedback=dict(A=dict(rating="helpful"))))
        self.assertEqual(db.execute("SELECT status FROM luna_sample").fetchone()[0], "late")

    def test_workspace_native(self):
        sid, folder, db = self.create_workspace()
        called = threading.Event()

        def respond(body):
            if body.get("model") == "gpt-6-luna":
                called.set()
                return json.dumps(dict(slots=[dict(indices=[0], confidence=0.81, reason="scoped")]))
            return "main finished"

        self.server.final = respond
        # The simulated main uses its normal shell once. Hold only that tool until
        # Luna finishes. No actual messages are sent to peers in this test.
        self.server.script = self.work / "wait_for_review.py"
        self.server.script.write_text(f"""import time,sqlite3
db=sqlite3.connect({str(folder / "graph.db")!r})
end=time.monotonic()+7
while time.monotonic()<end:
    row=db.execute("SELECT status FROM luna_sample ORDER BY event DESC LIMIT 1").fetchone()
    if row and row[0]!='pending':break
    time.sleep(0.03)
print("tool finished")
""")
        self.s.action(dict(action="send", name="memorytest", text="peer-probe Which room for Zephyr?"))
        self.until(lambda: self.done("memorytest", 1), 25)
        tid = self.s.agent("memorytest")["thread"]
        self.until(
            lambda: (
                db.execute("SELECT status FROM luna_sample ORDER BY event DESC LIMIT 1").fetchone()[0]
                != "pending"
            ),
            10,
        )
        row = db.execute("SELECT status,event,error FROM luna_sample ORDER BY event DESC LIMIT 1").fetchone()
        self.assertIsNotNone(row)
        self.assertTrue(called.is_set(), row)
        self.assertEqual(row[0], "offered", row)
        self.assertTrue(any("room delta" in text for text in self.server.inputs))
        self.assertTrue(any("0.81" in text for text in self.server.inputs))

        def rate(rev, body):
            result = self.s.client.request(
                "mcpServer/tool/call",
                dict(
                    threadId=tid,
                    server="kokoro_memory",
                    tool="feedback",
                    arguments=dict(sample=row[1], revision=rev, **body),
                ),
            )
            self.assertFalse(result.get("isError"), result)

        rate(1, dict(feedback=dict(A=dict(rating="helpful"))))
        rate(1, dict(followup=dict(A=dict(rating="neutral", note="different meeting"))))
        self.assertEqual(db.execute("SELECT count(*) FROM luna_review").fetchone()[0], 2)
        self.s.action(dict(action="memory-mode", sid=sid, mode="classic"))
        self.server.final = lambda body: (
            '{"ids":[]}' if body.get("model") == "gpt-6-luna" else "after rollback"
        )
        self.s.action(dict(action="send", name="memorytest", text="classic after switch"))
        self.until(lambda: self.done("memorytest", 2), 22)
        self.assertEqual(tid, self.s.agent("memorytest")["thread"])
        self.assertEqual(db.execute("SELECT count(*) FROM luna_sample").fetchone()[0], 1)
        self.assertIsNotNone(db.execute("SELECT value FROM meta WHERE key='last'").fetchone())
