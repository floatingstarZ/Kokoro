import unittest
import fixtures
from native_controls import TerminalInput
from upper_requests import RequestInterceptor
from timer_menu import periodic, timers
from runner_rules import RuleStore
from runner_delivery import DraftEvidence
from native_terminal import OutputBoundary, cell_text


class InputTests(unittest.TestCase):
    def stream(self, data, split):
        out = bytearray()
        actions = []

        def finish(action, body):
            actions.append(action)
            return True

        gate = RequestInterceptor(out.extend, lambda editor: None, finish, after_agent=out.extend)
        reader = TerminalInput(gate.feed, lambda active: gate.begin_paste() if active else gate.end_paste())
        reader.feed(data[:split])
        reader.feed(data[split:])
        reader.feed(flush=True)
        return bytes(out), actions

    def test_native_upper_and_arrow_editing_never_become_commands(self):
        for data in (
            b"upper\r",
            b"UPPER:\r",
            b"uppr\x1b[De\r",
            b"hi\x1b[D\x1b[Cupper\r",
            b"\x1b[A\x1b[C",
            b"\x1b[1;5C",
            b"\x1b[57351;2u",
            b"\x1bOR",
            b"\x1b[200~\x1b[Cupper\r\x1b[201~",
        ):
            for split in range(len(data) + 1):
                self.assertEqual(self.stream(data, split), (data, []))

    def test_right_arrow_requires_confirmed_empty_draft(self):
        for draft in (
            b" ",
            b"  ",
            "内容".encode(),
            b"a",
            b"ab\x7f",
            b"abc\x01",
            b"a\x1b[D",
            b"ab\x1b[D\x15",
            b"foo\x1b[D\x0b",
            b"abc\x1b[H\x15",
            b"\x1b[A",
            b"\x1b[200~text\x1b[201~",
            b"\x1b[200~line1\nline2\x1b[201~\x15",
            b"text\x1b[13;2u",
            b"x\n",
            b"\x16",
            b"\t",
            b"\x1b[200~  \x1b[201~",
        ):
            for arrow in (b"\x1b[C", b"\x1bOC", b"\x1b[57351u"):
                data = draft + arrow + b"upper\r"
                for split in range(len(data) + 1):
                    self.assertEqual(self.stream(data, split), (data, []), repr(draft))

    def test_only_local_right_arrow_upper_switches(self):
        for arrow in (b"\x1b[C", b"\x1bOC", b"\x1b[57351u", b"\x1b[1;1C"):
            for command in (b"upper\r", b"uppr\x1b[De\n", b"UPPER\x1b[13u", b"\x1b[200~upper\x1b[201~\r"):
                data = arrow + command
                for split in range(len(data) + 1):
                    self.assertEqual(self.stream(data, split), (b"", ["upper"]))

    def test_runner_and_frontend_agree_on_edits(self):
        for keys, empty in (
            (b"\x1b[D", True),
            (b"\r", True),
            (b"abc\x7f\x7f\x7f", True),
            ("中文".encode() + b"\x7f\x7f", True),
            (b"abc\x1b[D\x15", False),
            (b"abc\x1b[D\x15\x1b[3~", True),
            (b"abc\x01\x0b", True),
            (b"\x1b[200~abc\x1b[201~\x15", False),
            (b"\x1b[200~a\rb\x03\x1b[201~", False),
            (b"\x1b[A", False),
            (b" ", False),
        ):
            for split in range(len(keys) + 1):
                runner = DraftEvidence()
                runner.feed(keys[:split])
                runner.feed(keys[split:])
                self.assertEqual(runner.empty, empty, keys)
                _, actions = self.stream(keys + b"\x1b[Cupper\r", split)
                self.assertEqual(actions, ["upper"] if empty else [], keys)

    def test_invalid_command_and_cancel_never_reach_agent(self):
        for data in (
            b"\x1b[Cunknown\r\x03",
            b"\x1b[Cupper\x1b",
            b"\x1b[C\r",
            b"\x1b[C\x1b[200~upper\r\x1b[201~\x03",
        ):
            for split in range(len(data) + 1):
                self.assertEqual(self.stream(data, split), (b"", ["cancel"]))

    def test_no_interception_on_insert_paste_or_function_keys(self):
        for data in (
            b"upper?\r",
            b"upper: test\r",
            b"upper agent\r",
            b"upper\x1b\rnext line\r",
            b"\x1b[200~upper\x1b[201~\r",
            b"\x1b[Aupper\r",
            b"\x1b[13~\x1bOS\x1b[15~\x1b[20~\x1b[24~",
            b"\x1b[200~upper:\nnew\x1b[201~\r",
            "正文 upper: 日常".encode(),
            b"\x1b[Aupper:",
        ):
            for split in range(len(data) + 1):
                self.assertEqual(self.stream(data, split), (data, []))

    def test_rearm_and_terminal_negotiation(self):
        for prefix in (
            b"abc\x15",
            b"abc\x03",
            b"abc\x7f\x7f\x7f",
            b"\x1b[2;10R",
            b"\x1b]11;rgb:0000/0000/0000\x1b\\",
        ):
            data = prefix + b"\x1b[Cupper"
            for split in range(len(data) + 1):
                self.assertEqual(self.stream(data + b"\r", split), (prefix, ["upper"]))

    def test_panel_scopes_events_and_never_creates_a_store(self):
        from runner_panel import panel_lines

        fixture = fixtures.Sandbox()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root = fixture.store.root
        one = fixture.store.create(fixture.work, "one")
        two = fixture.store.create(fixture.work, "two")
        panel_lines(root, one.sid)
        self.assertFalse((root / ".runner/events.sqlite3").exists())
        store = RuleStore(root)
        store.apply(one.sid, periodic("10s", "first", "5", "tick"), now=0)
        store.apply(two.sid, periodic("10s", "other", "5", "private"), now=0)
        store.tick_rules({}, now=10)
        lines = " ".join(panel_lines(root, one.sid))
        self.assertIn("tick", lines)
        self.assertIn("1/5", lines)
        self.assertIn("queued", lines)
        self.assertNotIn("private", lines)
        self.assertNotIn("other", lines)

    def test_frame_integrity(self):
        boundary = OutputBoundary(21)
        boundary.feed(b"\x1b[?2026h")
        self.assertFalse(boundary.safe)
        boundary.feed(b"\x1b[?2026l")
        self.assertTrue(boundary.safe)
        self.assertEqual(boundary.feed(b"\x1b[1;50r"), b"\x1b[1;21r")
        self.assertEqual(cell_text("中文abc", 5), "中文a")

    def test_timer_pause_and_late_status(self):
        fixture = fixtures.Sandbox()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        sid = fixture.store.create(fixture.work).sid
        store = RuleStore(fixture.store.root)
        store.apply(sid, periodic("20m", "progress", "3", "timer"), now=0)
        self.assertIn("每20m  工作会话", " ".join(timers(fixture.store.get(sid))))
        event = store.tick_rules({}, now=1200)[0]
        store.tick_rules({}, now=2400)
        self.assertEqual(store.rules()[0]["next_due"], 3600)
        store.change(sid, "timer", "pause")
        store.update_delivery(event["id"], "queued", reason="late")
        self.assertEqual(store.receipts()[0]["status"], "cancelled")
        self.assertFalse(store.claim(event["id"], "epoch", "progress"))
