"""Keyboard and history regressions using an isolated Space without a runner or native session."""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from rich.cells import cell_len
from textual.events import Key
from textual.widgets import Static

from kokoro.core.history import history_page
from kokoro.core.space import Space
from kokoro.runtime import space_dir
from kokoro.tui.dashboard import Dashboard
from kokoro.tui.reader import Reader, history
from kokoro.web.launcher import control
from kokoro.web.server import Handler


class ReaderFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.work = work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work)))
        self.space = Space(work)
        self.addCleanup(self.space.close)
        self.root = self.space.sessions.create("团队")["sid"]
        self.agent = self.space.sessions.create("验收v2", owner_sid=self.root)
        self.sid = self.agent["sid"]
        self.calls = []
        self.app = Dashboard("http://127.0.0.1:0", work)
        self.app.api = self.api
        self.join = self.enterContext(patch("kokoro.tui.dashboard.join"))

    def api(self, action, **fields):
        self.calls.append((action, fields))
        self.assertIn(action, {"list", "read", "history"})
        with self.space.lock:
            if action == "history":
                return history_page(self.space, **fields)
            return self.space.action(dict(action=action, **fields))

    def save(self, rows):
        with self.space.db:
            self.space.db.executemany("""
                INSERT INTO messages(id,name,body,output,sender,state,ts)
                VALUES(?,?,?,?,'user','completed',1)
            """, rows)

    async def start(self, size=(60, 18)):
        self.pilot = await self.enterAsyncContext(self.app.run_test(size=size))
        await self.press()

    async def press(self, *keys):
        await self.pilot.press(*keys)
        await self.pilot.pause()
        await self.app.workers.wait_for_complete()
        await self.pilot.pause()

    def burst(self, *keys):
        # The terminal can deliver all these keys before the first one bubbles.
        for key in keys:
            char = "/" if key == "slash" else key if len(key) == 1 else None
            self.app.post_message(Key(key, char))

    def visible(self):
        body = self.app.screen.body
        return "\n".join(body.render_line(y).text.rstrip() for y in range(body.size.height))

    async def test_past_window_search_and_continuous_scroll(self):
        answer = "段首" + "没有空格的混合中文ABC" * 3000
        answer += "\r\n上文\n\n中段 雪松\n下文\n" + "后半段" * 2000 + "段尾"
        rows = [(str(n), "验收v2", f"任务{n}", f"回复{n}") for n in range(1, 136)]
        rows[0] = ("1", "验收v2", "首条 雪松", "旧记录")
        rows[66] = ("67", "验收v2", "长回复", answer)
        rows[134] = ("135", "验收v2", "最新", "末条 雪松")
        self.save([("other", "团队", "雪松", "不要串入")] + rows)
        before = self.space.db.total_changes
        await self.start()
        await self.press("down", "v")
        view = self.app.screen
        self.assertIsInstance(view, Reader)
        self.assertIn("135 条", str(view.heading.content))
        self.assertIn("末条", self.visible())
        await self.press("home")
        self.assertIn("首条", self.visible())
        await self.press("end", "slash", "雪", "松", "enter")
        self.assertIn("命中 1/3", str(view.position.content))
        self.assertIn("首条", self.visible())
        await self.press("n")
        self.assertIn("上文\n\n中段 雪松\n下文", self.visible())
        pos = view.body.scroll_y
        await self.press("up")
        self.assertEqual(view.body.scroll_y, pos - 1)
        await self.press("down", "pageup")
        self.assertLess(view.body.scroll_y, pos - 1)
        self.assertIn("混合中文", self.visible())
        await self.press("pagedown", "pagedown")
        self.assertIn("后半段", self.visible())
        await self.press("pagedown", "n")
        self.assertIn("末条", self.visible())
        await self.press("n")
        self.assertIn("首条", self.visible())
        await self.press("N", "N")
        self.assertEqual(view.body.scroll_y, pos)
        await self.press("slash", *"找不到", "enter", "n", "N")
        self.assertIn("无结果", str(view.position.content))
        self.assertEqual(view.body.scroll_y, pos)
        await self.press("escape")
        self.assertIs(self.app.focused, self.app.rows)
        self.assertEqual(self.app.current["sid"], self.sid)
        self.assertEqual([c for c in self.calls if c[0] != "list"], [
            ("read", {"sid": self.sid, "limit": 100}),
            ("history", {"sid": self.sid, "before": "msg:36"}),
        ])
        self.assertEqual(self.space.db.total_changes, before)
        self.join.assert_not_called()

    async def test_wrapped_match_and_resize(self):
        long = "前" * 4500 + "\n" + "a" * 33 + "中文[Ab]中文[ab]" + "\n" + "后" * 4500
        self.save([("a", "验收v2", long, "结束")])
        await self.start((40, 16))
        await self.press("down", "v", "slash", *"中文[ab]", "enter")
        view = self.app.screen
        body = view.body
        self.assertEqual(len(body.hits), 2)
        self.assertIn("中\n文[Ab]", self.visible())
        for row in (body.row_at(body.hits[0]), body.row_at(body.hits[0]) + 1):
            strip = body.render_line(row - body.scroll_offset.y)
            self.assertTrue(any(seg.style and seg.style.bgcolor for seg in strip if seg.text.strip()))
        await self.press("n")
        self.assertIn("命中 2/2", str(view.position.content))
        for width, height in [(100, 28), (40, 16), (32, 14)]:
            await self.pilot.resize_terminal(width, height)
            await self.press()
            self.assertIn("中文[ab]", self.visible().replace("\n", ""))
            self.assertEqual(body.index, 1)
            self.assertTrue(all(cell_len(line) <= width - 4 for line in str(view.keys.content).splitlines()))
            self.assertTrue(all(cell_len(part) <= width - 5 for _, _, part in body.rows))

    async def test_name_search_and_burst_editing(self):
        self.save([("a", "验收v2", "雪松 雪松", "雪松")])
        await self.start((40, 16))
        await self.press("left", "slash", "v", "2", "ctrl+r")
        view = self.app.screen
        self.assertIsInstance(view, Reader)
        await self.press("slash")
        self.burst(*"qxdnpvrftwkN", "slash", "left", "backspace", "Z")
        await self.pilot.pause()
        self.assertEqual(view.field.value, "qxdnpvrftwkZ/")
        await self.press("home", "delete", "end", "backspace")
        self.assertEqual(view.field.value, "xdnpvrftwkZ")
        self.burst("ctrl+u", "雪", "松", "enter", "n", "n")
        await self.pilot.pause()
        self.assertIn("命中 3/3", str(view.position.content))
        await self.press("slash", "q", "escape")
        self.assertFalse(view.field.display)
        self.assertEqual(view.body.term, "雪松")
        await self.press("slash", "backspace", "enter")
        self.assertFalse(view.body.hits)
        await self.press(*"qxdnpvrftw", "tab", "enter")
        self.assertIs(self.app.screen, view)
        await self.press("escape")
        self.assertIs(self.app.focused, self.app.search)
        self.assertEqual(self.app.search.value, "v2")
        self.assertEqual(self.app.current["sid"], self.sid)
        await self.press("escape")
        self.assertEqual(self.app.folded, {self.root})
        self.assertEqual(self.app.current["sid"], self.root)
        self.join.assert_not_called()

    async def test_cursor_open_and_search_in_one_terminal_read(self):
        self.save([("a", "验收v2", "首条 雪松", "答案")])
        await self.start()
        self.burst("down", "v", "slash", "雪", "松", "enter")
        await self.press()
        view = self.app.screen
        self.assertIsInstance(view, Reader)
        self.assertEqual(view.agent["sid"], self.sid)
        self.assertIn("命中 1/1", str(view.position.content))
        await self.press("escape")
        self.assertEqual(self.app.current["sid"], self.sid)
        self.join.assert_not_called()

    async def test_closed_empty_and_read_failure(self):
        self.space.action(dict(action="close", sid=self.sid))
        await self.start()
        await self.press("down", "v")
        self.assertIn("暂无记录", str(self.app.screen.position.content))
        await self.press("escape")
        self.assertTrue(self.app.current["closed_at"])
        self.save([("archived", "验收v2", "关闭前的正文", "关闭前的答复")])
        await self.press("v")
        self.assertIn("关闭前的答复", self.visible())
        await self.press("escape")
        self.assertTrue(self.app.current["closed_at"])
        with patch.object(self.app, "api", side_effect=OSError("断连")):
            await self.press("v")
            self.assertIn("读取失败", str(self.app.screen.heading.content))
        await self.press("escape", "tab", "v")
        self.assertEqual(self.app.page, "timers")
        self.assertNotIsInstance(self.app.screen, Reader)
        self.join.assert_not_called()

    @contextmanager
    def delayed_read(self):
        gate = threading.Event()

        def slow(action, **fields):
            if action == "read":
                gate.wait(4)
            return self.api(action, **fields)

        with patch.object(self.app, "api", slow):
            try:
                yield
            finally:
                gate.set()

    async def test_cancel_loading(self):
        await self.start()
        with self.delayed_read():
            await self.pilot.press("v", "escape", "down")
            self.assertIs(self.app.focused, self.app.rows)
        await self.press()
        self.assertEqual(self.app.current["sid"], self.sid)

    async def test_same_cwd_and_anchor_use_only_the_connected_space(self):
        self.save([(str(i), "验收v2", f"原文{i:03}", f"原答{i:03}") for i in range(1, 106)])
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.space, http.access, http.key = self.space, "test", "mock"
        http.bridge = {"url": "ws://127.0.0.1:0"}
        self.addCleanup(http.server_close)
        http.worker = threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True)
        http.worker.start()
        self.addCleanup(http.worker.join)
        self.addCleanup(http.shutdown)

        # A relocated copy retains the same SID, message IDs and original service address.
        source = space_dir(self.work)
        (source / "service.json").write_text(json.dumps(dict(port=http.server_port, key=http.key)))
        self.enterContext(patch.dict(os.environ, KOKORO_SPACES=str(self.work / "copy")))
        copy = space_dir(self.work)
        copy.mkdir(parents=True)
        (copy / "service.json").write_bytes((source / "service.json").read_bytes())
        with closing(sqlite3.connect(copy / "space.sqlite")) as db:
            self.space.db.backup(db)
            with db:
                db.execute("UPDATE messages SET body='副本独有' WHERE id='1'")
                db.execute("UPDATE messages SET output='副本末尾' WHERE id='105'")
        self.app = Dashboard(control(copy)[0], self.work)
        local = self.enterContext(patch("sqlite3.connect", side_effect=AssertionError("Client opened SQLite")))
        await self.start((40, 16))
        await self.press("down", "v")
        self.assertIn("原答105", self.visible())
        await self.press("home")
        self.assertIn("原文001", self.visible())
        await self.press("slash", *"副本独有", "enter")
        self.assertIn("无结果", str(self.app.screen.position.content))
        await self.press("slash", *"原文001", "enter")
        self.assertIn("命中 1/1", str(self.app.screen.position.content))
        await self.press("escape")
        self.assertEqual(self.app.current["sid"], self.sid)
        local.assert_not_called()
        self.join.assert_not_called()

    async def test_unavailable_pages_show_search_scope(self):
        self.save([(str(i), "验收v2", f"原文{i:03}", "") for i in range(1, 106)])

        def legacy(action, **fields):
            if action == "history":
                raise ValueError("旧版后台")
            return self.api(action, **fields)

        self.app.api = legacy
        await self.start((40, 16))
        await self.press("down", "v", "home")
        view = self.app.screen
        self.assertIn("原文006", self.visible())
        self.assertIn("仅最近 100 条", str(view.heading.content))
        self.assertLessEqual(cell_len(str(view.heading.content).split(" / ")[0]), 36)
        await self.press("slash", *"原文001", "enter")
        self.assertIn("无结果", str(view.position.content))
        await self.press("slash", *"原文006", "enter")
        self.assertIn("命中 1/1", str(view.position.content))
        self.join.assert_not_called()

    async def test_incomplete_pagination_discards_partial_prefix(self):
        recent = [{"id": str(n)} for n in range(101, 201)]
        older = dict(messages=[{"record": "msg:1"}], has_more=True)
        cycle = dict(messages=[{"record": "msg:101"}], has_more=True)
        for broken in (None, {}, dict(messages=[], has_more=True), cycle):
            api = Mock(side_effect=[recent, older, broken, AssertionError("Unexpected page")])
            self.assertEqual(await history(api, self.sid), (recent, "仅最近 100 条"))
            self.assertEqual(api.call_count, 3)

        recent[0].pop("id")
        api = Mock(return_value=recent)
        self.assertEqual(await history(api, self.sid), (recent, "仅最近 100 条"))
        api.assert_called_once_with("read", sid=self.sid, limit=100)

    def make_fork(self, parent_sid):
        with self.space.db:
            self.space.db.execute(
                "UPDATE agents SET parent_sid=?, owner_sid=NULL, thread='fork' WHERE sid=?", (parent_sid, self.sid)
            )

    def labels(self):
        return "\n".join(str(w.content) for w in self.app.screen.query(Static) if w.display)

    async def test_missing_fork_prefix_with_and_without_own_messages(self):
        self.make_fork("f" * 32)
        await self.start((40, 16))
        await self.press("slash", *"验收v2", "ctrl+r")
        self.assertIn("继承记录不可用", self.labels())
        self.assertIn("本支无记录", self.labels())
        self.assertNotIn("暂无记录", self.labels())
        await self.press("escape")
        self.save([("1", "验收v2", "本支甲", ""), ("2", "验收v2", "本支乙", "")])
        await self.pilot.resize_terminal(80, 24)
        await self.press("ctrl+r", "slash", *"本支", "enter", "n")
        self.assertIn("继承记录不可用", self.labels())
        self.assertIn("本支 2 条", self.labels())
        self.assertIn("命中 2/2", self.labels())
        await self.press("slash", *"继承记录", "enter")
        self.assertIn("无结果", self.labels())
        await self.press("escape")
        self.assertEqual(self.app.current["sid"], self.sid)
        self.join.assert_not_called()

    async def test_complete_fork_with_only_inherited_records(self):
        self.make_fork(self.root)
        self.space.archive.inherited["fork"] = [
            dict(body=f"源文{i}", inherited=True, sender="user", ts=1, state="completed", turn=None, output="")
            for i in (1, 2)
        ]
        await self.start((40, 16))
        await self.press("down", "v", "slash", *"源文", "enter")
        self.assertIn("继承", self.visible())
        self.assertIn("命中 1/2", str(self.app.screen.position.content))
        self.assertNotIn("继承记录不可用", self.labels())
        self.join.assert_not_called()

    async def test_pending_search_keeps_next_match(self):
        self.save([("a", "验收v2", "雪松 雪松", "雪松")])
        await self.start()
        with self.delayed_read():
            self.burst("down", "v", "slash", "雪", "松", "enter", "n")
            await self.pilot.pause()
            self.assertTrue(self.app.screen.pending)
        await self.press()
        self.assertIn("命中 2/3", str(self.app.screen.position.content))
        self.join.assert_not_called()

    async def test_older_prefix_stays_bound_to_snapshot(self):
        self.save([(str(i), "验收v2", str(i), "") for i in range(110)])
        with self.space.db:
            self.space.replies.add("0", 1, "最终答复")
        recent = self.api("read", sid=self.sid, limit=100)
        self.space.sessions.rename(self.sid, "新名字")
        self.space.sessions.create("验收v2")
        self.save([("new", "新名字", "新到达", ""), ("replacement", "验收v2", "同名会话", "")])

        def snapshot(action, **fields):
            return recent if action == "read" else self.api(action, **fields)

        messages, note = await history(snapshot, self.sid)
        self.assertFalse(note)
        self.assertEqual(messages[0]["output"], "最终答复")
        self.assertEqual([row["body"] for row in messages], [str(i) for i in range(110)])

        def offline(action, **fields):
            if action == "read":
                return recent
            raise ValueError("服务器不支持分页")

        messages, note = await history(offline, self.sid)
        self.assertEqual(messages, recent)
        self.assertIn("仅最近", note)

    async def test_inherited_across_pages(self):
        # Use the last 100 mixed rows as an anchor across identical fork inputs.
        base = [{"body": "重复", "inherited": True, "state": "completed", "turn": None, "output": str(i)}
                for i in range(215)]
        self.make_fork(self.root)
        self.space.archive.inherited["fork"] = base
        self.save([(str(i), "验收v2", str(i), "") for i in range(10)])
        messages, note = await history(self.api, self.sid)
        self.assertFalse(note)
        self.assertEqual([row["output"] for row in messages[:215]], [str(i) for i in range(215)])
        self.assertEqual([row["body"] for row in messages[215:]], [str(i) for i in range(10)])


if __name__ == "__main__":
    unittest.main()
