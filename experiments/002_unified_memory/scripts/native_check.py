"""Run with the repository's Python from anywhere. Never contacts a remote model."""

import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[1]
if __name__ == "__main__" and sys.argv[1:] != ["--child"]:
    sys.path.insert(0, str(ROOT))
    from scripts.verify import environment

    with tempfile.TemporaryDirectory() as home:
        env = environment(home)
        env["PYTHONPATH"] += os.pathsep + str(ROOT / "tests/network")
        sys.exit(
            subprocess.call(
                [sys.executable, "-Bu", __file__, "--child"], env=env, cwd=ROOT
            )
        )

sys.path.insert(0, str(LAB))
from native import configure
from web_checks import SlowResponses, WebLab, peer_responses

from kokoro.core import long_memory


def model_reply(handler):
    """Let Codex execute the tool in the actual turn, not via a manual RPC after completion."""
    data = handler.rfile.read(int(handler.headers["Content-Length"]))
    request = json.loads(data)
    last = (request.get("input") or [{}])[-1]
    question = "《潮汐》和《山风》都是橙标，各先查什么？"
    incoming = last
    if last.get("role") == "developer" and "记忆候选" in str(last):
        incoming = request["input"][-2]
    message = str(incoming) if incoming.get("role") == "user" else ""
    if question in message:
        tool, payload = "recall", {"query": question}
    elif "橙标书稿，默认先查插图" in message or "从今天起，所有橙标" in message:
        summary = (
            "橙标书稿默认先查插图。" if "默认" in message else "所有橙标书稿先查页码。"
        )
        tool, payload = (
            "remember",
            {"topic": "橙标", "visibility": "shared", "text": summary},
        )
    else:
        stream = handler.rfile
        handler.rfile = io.BytesIO(data)
        try:
            return peer_responses(handler)
        finally:
            handler.rfile = stream
    handler.server.inputs.append(data.decode())
    args = json.dumps(payload)
    key = str(len(handler.server.inputs))
    item = {
        "type": "function_call",
        "namespace": "mcp__kokoro_memory",
        "name": tool,
        "arguments": args,
        "id": "fc_" + key,
        "call_id": "call_" + key,
        "status": "completed",
    }
    response = {
        "id": "resp_" + key,
        "object": "response",
        "model": "gpt-5.4",
        "output": [item],
        "status": "completed",
    }
    events = [
        (
            "response.created",
            {"response": {**response, "output": [], "status": "in_progress"}},
        ),
        (
            "response.output_item.added",
            {
                "output_index": 0,
                "item": {**item, "arguments": "", "status": "in_progress"},
            },
        ),
        ("response.output_item.done", {"output_index": 0, "item": item}),
        ("response.completed", {"response": response}),
    ]
    payload = "".join(
        f"event: {event}\ndata: {json.dumps(dict(type=event, **params))}\n\n"
        for event, params in events
    ).encode()
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


class Trial(WebLab):
    def send(self, name, text, count):
        self.s.action({"action": "send", "name": name, "text": text})
        self.until(lambda: self.done(name, count), 16)

    def tool(self, name, tool, **args):
        response = self.s.client.request(
            "mcpServer/tool/call",
            {
                "threadId": self.s.agent(name)["thread"],
                "server": "kokoro_memory",
                "tool": tool,
                "arguments": args,
            },
        )
        self.assertFalse(response.get("isError"), response)
        return response["content"][0]["text"]

    def run_trial(self, all_books):
        self.enterContext(patch.object(long_memory, "configure", configure))
        self.enterContext(patch.object(SlowResponses, "do_POST", model_reply))
        self.server.release.set()
        self.server.final = lambda body: "offline-ok"
        agent = self.s.action(
            {"action": "create", "name": "author", "memory": {"worker": False}}
        )
        self.s.action(
            {"action": "create", "name": "reader", "memory": {"worker": False}}
        )
        self.send("author", "橙标书稿，默认先查插图。私有代号雪鹭。", 1)
        self.assertIn("已共享", str(json.loads(self.server.inputs[-1])["input"][-1]))
        edit = (
            "从今天起，所有橙标书稿都先查页码。"
            if all_books
            else "只这本《潮汐》先查页码，别改默认。"
        )
        self.send("author", edit, 2)
        if all_books:
            self.assertIn(
                "已共享", str(json.loads(self.server.inputs[-1])["input"][-1])
            )
        self.s.close()
        self.start_space()
        question = "《潮汐》和《山风》都是橙标，各先查什么？"
        self.send("author", question, 3)
        self.assertIn("记忆候选", str(json.loads(self.server.inputs[-2])["input"]))
        own = str(json.loads(self.server.inputs[-1])["input"][-1])
        self.assertIn(edit, own)
        self.assertIn("共享", own)
        if all_books:
            self.assertNotIn("插图", own)
            self.assertIn("插图", self.tool("author", "recall", query="#1"))
        self.send("reader", question, 1)
        for item in json.loads(self.server.inputs[-2])["input"]:
            self.assertNotIn("雪鹭", str(item))
            self.assertNotIn("先查插图", str(item))
            self.assertNotIn("先查页码", str(item))
        peer = str(json.loads(self.server.inputs[-1])["input"][-1])
        self.assertIn("页码" if all_books else "插图", peer)
        self.assertNotIn("插图" if all_books else "页码", peer)
        self.assertNotIn("雪鹭", peer)
        self.assertEqual(len(self.server.inputs), 8 if all_books else 7)
        path = long_memory.graph_path(self.s, agent["sid"]) / "graph.db"
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM node WHERE source='本体终答'"
                ).fetchone()[0],
                3,
            )
        print(
            "all_books",
            all_books,
            "main requests",
            len(self.server.inputs),
            "recalls in turns",
            2,
        )

    def test_one(self):
        self.run_trial(False)

    def test_all(self):
        self.run_trial(True)


if __name__ == "__main__":
    unittest.main(
        argv=[sys.argv[0]],
        defaultTest=["Trial.test_one", "Trial.test_all"],
        verbosity=2,
    )
