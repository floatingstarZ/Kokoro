"""PYTHONPATH=src python tests/network/history_page_checks.py. No native process or real Space."""

import os
import secrets
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kokoro.core.history import history_page
from kokoro.core.space import Space
from kokoro.errors import RequestError, SessionMissing
from kokoro.web.server import Handler, WebServer

MAIN, OTHER, FORK, CLOSED = (c * 32 for c in "abcd")
STAMP = 1797588000


def insert(space, sid, start, stop):
    name = space.by_sid(sid)["name"]
    for i in range(start, stop + 1):
        key = f"{i:032x}" if sid == MAIN else f"{sid[0]}-{1000-i}"
        body = f"第 {i:03d} 组 · 核对导出清单"
        answer = f"第 {i:03d} 组已核对，条目顺序和导出结果一致。"
        if i in (165, 166):
            body = answer = "同秒、同内容"
        if i == 198:
            answer = "逐项核对\n" * 100
        space.db.execute("""
            INSERT INTO messages(id,name,sender,body,ts,state,turn,output,depth,target_sid)
            VALUES(?,?,'user',?,?,'completed',?,?,1,?)
        """, (key, name, body, STAMP, "turn-" + key, answer, sid))


class History(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = {k: os.environ[k] for k in ("PATH", "NODE_PATH", "PLAYWRIGHT_BROWSERS_PATH", "HISTORY_SHOTS")
               if k in os.environ}
        cache = "Library/Caches" if os.uname().sysname == "Darwin" else ".cache"
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / cache / "ms-playwright"))
        env.update(HOME=str(root), TMPDIR=str(root), TZ="Asia/Shanghai")
        self.enterContext(patch.dict(os.environ, env, clear=True))
        s = self.space = Space(root)
        self.addCleanup(s.close)

        def forbidden(*args):
            self.fail("unexpected native access")

        s.connect = s.terminal = forbidden
        with s.db:
            for sid, name in [(MAIN, "长卷"), (OTHER, "短笺"), (FORK, "分叉"), (CLOSED, "存档")]:
                s.db.execute("INSERT INTO agents(name,sid,thread,parent_sid,closed_at) VALUES(?,?,?,?,?)",
                             (name, sid, "thread-" + sid, MAIN if sid == FORK else None, STAMP if sid == CLOSED else None))
            insert(s, MAIN, 1, 165)
            insert(s, OTHER, 1, 3)
            insert(s, MAIN, 166, 365)
            insert(s, FORK, 1, 37)
            insert(s, CLOSED, 1, 200)
            s.replies.add(f"{137:032x}", STAMP, "仅显示这一条最终回复")
        s.archive.inherited["thread-" + FORK] = [
            dict(inherited=True, source_thread="root" if i < 150 else "parent", turn="same",
                 sender="user", ts=STAMP, body="重复输入", output="同一轮回复", state="completed")
            for i in range(231)
        ]

    def test_pages(self):
        s = self.space
        state = s.snapshot("长卷")
        self.assertEqual(len(state["messages"]), 100)
        self.assertIsNone(s.snapshot("长卷", history_version=state["history_version"])["messages"])
        cursor = "msg:" + state["messages"][0]["id"]
        for end, count in [(265, 100), (165, 100), (65, 65)]:
            page = history_page(s, MAIN, cursor)
            self.assertEqual([m["record"] for m in page["messages"]],
                             [f"msg:{i:032x}" for i in range(end - count + 1, end + 1)])
            self.assertEqual(page["has_more"], end > count)
            cursor = page["messages"][0]["record"]
        self.assertEqual(history_page(s, MAIN, cursor), dict(messages=[], has_more=False))
        self.assertIsNone(s.snapshot("长卷", history_version=state["history_version"])["messages"])
        # A page can start in the queue, cross the fork boundary, then stay in the prefix.
        page = history_page(s, FORK, "msg:c-963")
        self.assertEqual([m["record"] for m in page["messages"]],
                         [f"base:{FORK}:{i}" for i in range(64, 0, -1)] + [f"msg:c-{1000-i}" for i in range(1, 37)])
        self.assertEqual(history_page(s, FORK, f"base:{FORK}:230", 1)["has_more"], False)
        self.assertNotIn("record", s.archive.inherited["thread-" + FORK][0])
        # In-memory activity may be newer than SQLite. Never expose internal final deltas.
        s.live["turn-b-999"] = dict(output="最新", final="private")
        item = history_page(s, OTHER, "msg:b-998", 1)["messages"][0]
        self.assertEqual(item["output"], "最新")
        self.assertNotIn("final", item)

    def test_invalid(self):
        for sid, before in [(None, "msg:x"), (MAIN, None), (MAIN, {}), (OTHER, "msg:" + f"{1:032x}"),
                            (FORK, f"base:{MAIN}:1"), (FORK, f"base:{FORK}:232"), (FORK, f"base:{FORK}:0")]:
            with self.assertRaises(RequestError):
                history_page(self.space, sid, before)
        for limit in [True, 0, -1, 101, "1", 1.5]:
            with self.assertRaises(RequestError):
                history_page(self.space, OTHER, "msg:b-998", limit)
        with self.assertRaises(SessionMissing):
            history_page(self.space, "missing", "msg:x")

    def browser(self, size, case="pages"):
        http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.stopping = threading.Event()
        http.stats = SimpleNamespace(latest=None)
        http.access = secrets.token_urlsafe(32)
        s = http.space = self.space

        def send(data, **kwargs):
            self.assertEqual((data["action"], data["sid"]), ("send", MAIN))
            if data["text"] == "queue":
                with s.db:
                    s.enqueue(f"{366:032x}", "长卷", "user", "排队核对清单", None, 0)
                return {}
            if data["text"] == "live":
                mid = f"{365:032x}"
                with s.db:
                    s.db.execute("UPDATE messages SET state='running',output='' WHERE id=?", (mid,))
                    s.live["turn-" + mid] = dict(output="正在核对第 365 组", activity="读取清单")
                return {}
            n = int(data["text"])
            self.assertIn(n, (1, 3, 61, 99, 100, 112, 137, 235))
            old = s.one("SELECT count(*) FROM messages WHERE name='长卷'")[0]
            with s.db:
                if s.live:
                    s.live.clear()
                    s.db.execute("UPDATE messages SET state='completed',output='第 365 组完成' WHERE state='running'")
                s.db.execute("UPDATE messages SET state='completed',output='已核对' WHERE state='queued'")
                insert(s, MAIN, old + 1, old + n)
            return {}

        s.action = send
        threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(http.shutdown)
        subprocess.run(["node", Path(__file__).with_suffix(".cjs"), f"http://127.0.0.1:{http.server_port}", size, case],
                       env=dict(os.environ, TAB_KEY=http.access), check=True, timeout=100)

    def test_first_window_desktop(self):
        self.browser("desktop", "first")

    def test_first_window_narrow(self):
        self.browser("narrow", "first")

    def test_desktop(self):
        self.browser("desktop")

    def test_narrow(self):
        self.browser("narrow")


if __name__ == "__main__":
    unittest.main(verbosity=2)
