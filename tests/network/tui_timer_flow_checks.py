"""Exercise Textual against a temporary Space, without a scheduler or native sessions."""

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.containers import VerticalScroll
from textual.widgets import Button, Input, Static

from kokoro.core.space import Space
from kokoro.tui.attach import ApiError
from kokoro.tui.dashboard import Dashboard
from kokoro.tui.timers import TimerDetails, TimerForm


class TimerFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                KOKORO_SPACES=str(work / "spaces"),
                KOKORO_NATIVE_HOME=str(work),
            )
        )
        self.space = Space(work)
        self.addCleanup(self.space.close)
        self.names = ["回归验收-移动端", "回归验收-窄屏终端"]
        self.sids = [self.space.sessions.create(name)["sid"] for name in self.names]
        self.writes = []
        self.app = Dashboard("http://127.0.0.1:0", work)
        self.app.api = self.api
        self.pilot = await self.enterAsyncContext(self.app.run_test(size=(40, 16)))
        await self.press()

    def api(self, action, **fields):
        if action != "list":
            self.writes.append((action, fields))
        with self.space.lock:
            return self.space.action(
                dict(action=action, **fields), key=fields.get("request_id")
            )

    async def press(self, *keys):
        await self.pilot.press(*keys)
        await self.pilot.pause()
        await self.app.workers.wait_for_complete()
        await self.pilot.pause()

    def note(self):
        return str(self.app.screen.query_one("#timer-note", Static).content)

    async def test_correct_only_invalid_fields(self):
        await self.press(
            "down", "t", "0", "m", "enter", *"1001", "enter", *"复核报告", "enter"
        )
        form = self.app.screen
        self.assertIsInstance(form, TimerForm)
        delay, count, body = form.query(Input)
        self.assertIs(self.app.focused, delay)
        self.assertIn("间隔范围", self.note())
        self.assertIn(
            self.names[1], str(form.query_one("#timer-target", Static).content)
        )
        self.assertEqual(
            [delay.value, count.value, body.value], ["0m", "1001", "复核报告"]
        )
        await self.pilot.resize_terminal(80, 24)
        await self.press(*"10m", "enter", "enter", "enter")
        self.assertIs(self.app.focused, count)
        self.assertIn("次数", self.note())
        self.assertEqual(self.writes, [])
        await self.pilot.resize_terminal(40, 16)
        await self.press("3", "enter", "enter")
        await self.press("tab")
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.writes[0][1]["sid"], self.sids[1])
        row = self.app.current
        self.assertEqual(row["id"], self.writes[0][1]["request_id"])
        self.assertEqual(
            (row["seconds"], row["remaining"], row["body"]), (600, 3, "复核报告")
        )

    async def test_button_and_blank_body(self):
        await self.press("t", "tab", "tab", "space", "tab", "enter")
        self.assertIn("正文", self.note())
        self.assertEqual(self.writes, [])
        await self.press("好", "tab", "enter")
        self.assertEqual(self.space.schedules()[0]["body"], "好")
        self.assertEqual(len(self.writes), 1)

    async def test_duplicate_submit(self):
        gate = threading.Event()

        def slow(action, **fields):
            if action == "timer":
                gate.wait(5)
            return self.api(action, **fields)

        self.app.api = slow
        await self.press("t", "enter", "enter", "测")
        try:
            await self.pilot.press("enter", "enter", "escape", "enter")
            self.assertTrue(self.app.screen.sending)
        finally:
            gate.set()
        await self.press()
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(len(self.space.schedules()), 1)

    async def test_error_receipts(self):
        for code in (
            "invalid_request",
            "conflict",
            "session_missing",
            "internal_error",
            "codex_rpc",
            "bad",
        ):
            with self.subTest(code=code):

                def reject(action, code=code, **fields):
                    if action == "timer":
                        if code == "bad":
                            return {}
                        raise ApiError({"code": code, "error": "服务拒绝 [原文]"})
                    return self.api(action, **fields)

                self.app.api = reject
                await self.press("t", "enter", "enter", *"保留", "enter")
                self.assertIsInstance(self.app.screen, TimerForm)
                self.assertEqual(list(self.app.screen.query(Input))[-1].value, "保留")
                self.assertIsNone(self.app.selected["timers"])
                if code != "bad":
                    self.assertIn("服务拒绝 [原文]", self.note())
                if code in ("internal_error", "codex_rpc", "bad"):
                    self.assertIn("待核对", self.note())
                    self.assertTrue(self.app.screen.query_one(Button).disabled)
                await self.press("escape")

    async def test_disconnect_after_commit(self):
        def lost(action, **fields):
            result = self.api(action, **fields)
            if action == "timer":
                raise OSError("模拟断连")
            return result

        self.app.api = lost
        await self.press("t", "enter", "enter", "测", "enter")
        self.assertIn("待核对", self.note())
        self.assertIsNone(self.app.selected["timers"])
        await self.press("enter", "escape", "tab")
        self.assertEqual(self.app.current["body"], "测")
        self.assertEqual(len(self.writes), 1)

    async def test_inspect_reorder_and_cancel_by_id(self):
        text = "核对发布清单与最新回归报告。" * 24 + "\n末行 [demo]"
        for sid in self.sids:
            self.space.action(
                {
                    "action": "timer",
                    "sid": sid,
                    "seconds": 900,
                    "count": 4,
                    "text": text,
                }
            )
        self.app.poll()
        await self.press()
        await self.press("tab", "down", "enter")
        view = self.app.screen
        self.assertIsInstance(view, TimerDetails)
        self.assertFalse(view.cancel)
        row = view.timer
        self.assertEqual(row["name"], self.names[1])
        scroll = view.query_one(VerticalScroll)
        content = str(scroll.query_one(Static).content)
        for value in (
            row["name"],
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row["due"])),
            "15分",
            "4 次",
            text,
        ):
            self.assertIn(value, content)
        await self.press("x", "end")
        self.assertIs(self.app.screen, view)
        self.assertGreater(scroll.scroll_y, 0)
        await self.pilot.resize_terminal(80, 24)
        with self.space.db:
            self.space.db.execute(
                "UPDATE timers SET due=due-60 WHERE id=?", (row["id"],)
            )
        await self.press("enter")
        self.assertEqual(self.app.rows.highlighted, 0)
        self.assertEqual(self.app.current["id"], row["id"])
        await self.pilot.resize_terminal(40, 16)
        await self.press("x")
        self.assertTrue(self.app.screen.cancel)
        await self.press("escape")
        self.assertEqual(self.writes, [])
        await self.press("x", "enter")
        self.assertEqual(self.writes, [("cancel", {"timer_id": row["id"]})])
        self.assertEqual([t["name"] for t in self.space.schedules()], [self.names[0]])
        self.assertIsNone(self.app.rows.highlighted)
        await self.press("x", "enter")
        self.assertIsNone(self.app.current)
        await self.press("down")
        self.assertEqual(self.app.current["name"], self.names[0])


if __name__ == "__main__":
    unittest.main()
