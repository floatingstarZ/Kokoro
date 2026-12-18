"""Keyboard and history regressions using an isolated Space without a runner or native session."""

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from rich.cells import cell_len
from textual.events import Key

from kokoro.core.history import history_page
from kokoro.core.space import Space
from kokoro.tui.dashboard import Dashboard
from kokoro.tui.reader import Reader, history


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

    async def test_cancel_loading(self):
        await self.start()
        gate = threading.Event()

        def slow(action, **fields):
            if action == "read":
                gate.wait(4)
            return self.api(action, **fields)

        self.app.api = slow
        try:
            await self.pilot.press("v", "escape", "down")
            self.assertIs(self.app.focused, self.app.rows)
        finally:
            gate.set()
        await self.press()
        self.assertEqual(self.app.current["sid"], self.sid)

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
        with self.space.db:
            self.space.db.execute("UPDATE agents SET parent_sid=?,thread='demo' WHERE sid=?", (self.root,self.sid))
        self.space.archive.inherited["demo"] = base
        self.save([(str(i), "验收v2", str(i), "") for i in range(10)])
        messages, note = await history(self.api, self.sid)
        self.assertFalse(note)
        self.assertEqual([row["output"] for row in messages[:215]], [str(i) for i in range(215)])
        self.assertEqual([row["body"] for row in messages[215:]], [str(i) for i in range(10)])


if __name__ == "__main__":
    unittest.main()
