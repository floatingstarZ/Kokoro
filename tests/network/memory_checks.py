"""Use real local Codex hooks and MCP with two isolated loopback model clients."""

import json
import shutil
import sqlite3
import time
from contextlib import closing

from web_checks import WebLab

from kokoro.core.long_memory import graph_path


class MemoryLab(WebLab):
    def test_native_record_and_feedback(self):
        self.server.release.set()
        agent = self.s.action(
            {"action": "create", "name": "memo", "memory": {"worker": False}}
        )
        folder = graph_path(self.s, agent["sid"])
        luna = self.s.home.parent / "luna" / folder.name
        luna.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.s.home / "config.toml", luna / "config.toml")
        prompts = []

        def answer(body):
            items = body.get("input", [])
            if body.get("model") == "gpt-6-luna":
                if prompts:
                    # A successful response that exceeded the old nine-second cutoff.
                    time.sleep(10.6)
                prompts.append(json.dumps(items, ensure_ascii=False))
                return '{"ids":[]}'
            return "offline-ok"

        self.server.final = answer
        db = self.enterContext(closing(sqlite3.connect(folder / "graph.db")))
        self.s.action({"action": "send", "name": "memo", "text": "first question"})
        self.until(lambda: self.done("memo", 1), 22)
        self.assertEqual(
            db.execute("SELECT body FROM node ORDER BY id").fetchall(),
            [("first question",), ("offline-ok",)],
        )
        tid = self.s.agent("memo")["thread"]
        tools = self.s.client.request("mcpServerStatus/list", {"threadId": tid})["data"]
        self.assertIn(
            "feedback", next(a["tools"] for a in tools if a["name"] == "kokoro_memory")
        )
        self.s.client.request(
            "mcpServer/tool/call",
            {
                "threadId": tid,
                "server": "kokoro_memory",
                "tool": "feedback",
                "arguments": {"text": "focus on timing"},
            },
        )
        self.assertEqual(len(prompts), 1)
        self.assertEqual(
            db.execute("SELECT count(*) FROM node WHERE kind='F'").fetchone()[0], 1
        )
        self.s.close()
        # Simulate losing the graph write after a final was already in the native transcript.
        with db:
            db.execute("DELETE FROM node WHERE op LIKE '%:a'")
        self.start_space()
        self.s.action({"action": "send", "name": "memo", "text": "second question"})
        self.until(lambda: self.done("memo", 2), 30)
        self.assertEqual(self.s.agent("memo")["thread"], tid)
        last = json.loads(
            db.execute("SELECT value FROM meta WHERE key='last'").fetchone()[0]
        )
        self.assertEqual(last["status"], "ok")
        self.assertEqual(len(prompts), 2)
        self.assertIn("focus on timing", prompts[-1])
        self.assertIn("offline-ok", prompts[-1])
        self.assertEqual(prompts[-1].count("second question"), 1)
        self.assertEqual(
            db.execute("SELECT count(*) FROM node WHERE kind='E'").fetchone()[0], 4
        )
        self.assertEqual(
            db.execute(
                "SELECT q.body,a.body FROM node a JOIN node q ON a.ref=q.id "
                "WHERE a.op LIKE '%:a' ORDER BY q.id"
            ).fetchall(),
            [("first question", "offline-ok"), ("second question", "offline-ok")],
        )

    def test_incarnate_native_memory_isolation(self):
        """The first turn must use the new identity even before any server restart."""
        self.server.release.set()
        self.server.final = lambda body: '{"ids":[]}' if body.get("model") == "gpt-6-luna" else "done"
        original = self.s.action(dict(action="create", name="alpha", memory={"worker": False}))

        def send(agent, prompt):
            name = agent["name"]
            folder = graph_path(self.s, agent["sid"])
            luna = self.s.home.parent / "luna" / folder.name
            luna.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.s.home / "config.toml", luna / "config.toml")
            receipt = self.s.action(dict(action="send", name=name, text=prompt))
            self.until(lambda: self.s.one(
                "SELECT 1 FROM messages WHERE id=? AND state='completed'", receipt["id"]
            ), 22)
            return self.s.agent(name)["thread"]

        def note(tid, label):
            result = self.s.client.request("mcpServer/tool/call", {
                "threadId": tid, "server": "kokoro_memory", "tool": "remember",
                "arguments": {"kind": "B", "text": label},
            })
            self.assertFalse(result.get("isError"), result)

        first = send(original, "shared start")
        note(first, "parent only")
        branch = self.s.action(dict(action="incarnate", sid=original["sid"], name="alpha", new_name="beta"))
        second = send(branch, "new branch")
        self.assertNotEqual(first, second)
        note(second, "child only")
        self.s.close()
        self.start_space()
        self.assertEqual(send(branch, "resume branch"), second)
        note(second, "child after restart")
        for agent, expected in [(original, ["parent only"]), (branch, ["child only", "child after restart"])]:
            with closing(sqlite3.connect(graph_path(self.s, agent["sid"]) / "graph.db")) as db:
                self.assertEqual([r[0] for r in db.execute("SELECT body FROM node WHERE kind='B' ORDER BY id")],
                                 expected)
                self.assertEqual(db.execute("SELECT count(*) FROM node WHERE body='shared start'").fetchone()[0], 1)
