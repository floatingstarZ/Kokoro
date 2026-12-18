"""End-to-end checks. All homes, PTYs, history and timers live in a temporary root."""

from pathlib import Path
import os
import pty
import time
import json
import select
import signal
import subprocess
import sys
import tempfile
import termios
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from session_store import SessionStore  # noqa: E402
from runner_rules import RuleStore  # noqa: E402


class TerminalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.sessions = self.work / "state"
        self.env = dict(
            os.environ,
            KOKORO_BACKEND="cli",
            KOKORO_CODEX=str(ROOT / "tests/mock_codex.py"),
            KOKORO_NATIVE_HOME=str(self.work / "home"),
            KOKORO_SESSION_ROOT=str(self.sessions),
            TERM="xterm-256color",
        )
        self.store = SessionStore(self.sessions)
        self.children = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for p, fd in self.children:
            os.close(fd)
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
        if (self.sessions / ".runner/service.json").exists():
            self.cli("stop", check=False)

    def cli(self, *args, check=True):
        run = subprocess.run(
            [str(ROOT / "runner.sh"), *args],
            env=self.env,
            cwd=self.work,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if check and run.returncode:
            self.fail(run.stderr)
        return json.loads(run.stdout) if run.stdout else None

    def start(self, *args):
        master, slave = pty.openpty()
        termios.tcsetwinsize(slave, (32, 125))
        process = subprocess.Popen(
            [str(ROOT.parent / "nightly.sh"), *args],
            cwd=self.work,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            env=self.env,
        )
        os.close(slave)
        self.children.append((process, master))
        self.proc, self.fd, self.buf = process, master, b""

    def send(self, data):
        os.write(self.fd, data if isinstance(data, bytes) else data.encode())

    def expect(self, what, timeout=9):
        needle = what.encode()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if needle in self.buf:
                self.buf = self.buf.split(needle, 1)[1]
                return
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    data = os.read(self.fd, 65536)
                except OSError:
                    break
                if not data:
                    break
                self.buf += data
        log = self.sessions / ".runner/service.log"
        tail = log.read_text()[-1500:] if log.exists() else ""
        self.fail(f"Missing {what!r}: {self.buf[-1400:].decode(errors='replace')!r} {tail}")

    def wait_for(self, fn, timeout=7):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            value = fn()
            if value:
                return value
            time.sleep(0.05)
        self.fail("condition timed out")

    def menu(self, action):
        self.send(b"\x1b[C")
        self.expect("命令 › ")
        self.send(action + "\r")

    def detach(self):
        self.menu("detach")
        self.wait_exit()

    def wait_exit(self):
        deadline = time.monotonic() + 8
        while self.proc.poll() is None and time.monotonic() < deadline:
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    self.buf += os.read(self.fd, 65536)
                except OSError:
                    break
        self.assertEqual(self.proc.wait(timeout=2), 0, self.buf[-800:])

    def test_app_startup_empty_and_aliases_never_create_on_quit(self):
        for arguments in (("--app-server",), ("app-server",), ("app", "server")):
            with self.subTest(arguments=arguments):
                self.start(*arguments)
                self.expect("App Server  ·  选择会话")
                self.expect("暂无 App Server 会话")
                self.expect("选择 > ")
                self.send("q\r")
                self.wait_exit()
                self.assertEqual(self.store.list(), [])
                self.assertFalse((self.sessions / ".runner/service.json").exists())

    def test_app_startup_inspect_rename_and_refresh_without_launch(self):
        parent = self.store.create(self.work, "work")
        child = self.store.upper_agent(parent.sid)
        self.start("--app-server")
        self.expect("[1] work")
        self.expect("[2] work_Upper")
        self.expect("选择 > ")
        self.send("i 2\r")
        self.expect("会话详情")
        self.expect(child.sid)
        self.expect("尚未绑定")
        self.expect("选择 > ")
        self.send("r 1\r")
        self.expect("新名称")
        self.send("renamed\r")
        self.expect("已改名为 renamed")
        self.send("l\r")
        self.expect("[1] renamed")
        self.send("i renamed\r")
        self.expect("会话详情")
        self.expect(parent.sid)
        self.send("q\r")
        self.wait_exit()
        self.assertEqual(self.store.get("renamed").sid, parent.sid)
        self.assertEqual(parent.info()["launch_count"], 0)

    def test_picker_protects_attached_and_resumes_detached(self):
        self.start("--new-session", "active")
        self.expect("MOCK_TUI_READY")
        first = self.proc, self.fd, self.buf
        self.start("--cli")
        self.expect("选择 > ")
        self.send("1\r")
        self.expect("该会话正在使用中")
        self.send("q\r")
        self.wait_exit()
        self.proc, self.fd, self.buf = first
        self.detach()
        self.start("--cli")
        self.expect("选择 > ")
        self.send("1\r")
        self.expect("MOCK_TUI_READY")
        self.detach()
        self.assertEqual(self.store.get("active").info()["launch_count"], 1)

    def test_command_mode_and_normal_upper(self):
        self.start("--new-session", "typing")
        self.expect("MOCK_TUI_READY")
        self.send("upper\r")
        self.expect("reply:upper;")
        self.send("upper:\r")
        self.expect("reply:upper:; previous:upper")
        self.menu("bad")
        self.expect("未知命令")
        self.send(b"\x1b")
        self.expect("→ 命令")
        self.send("hello\r")
        self.expect("reply:hello; previous:upper:")
        self.menu("menu")
        self.expect("打开 Upper Agent")
        self.send(b"\x1b")
        self.expect("\x1b[?1049l")
        self.send(b"\x1b[Cupper\r")
        self.expect("MOCK_TUI_READY")
        self.send("management\r")
        self.expect("reply:management; previous:none")
        self.send(b"\x03")
        self.expect("typing  ·")
        self.send("back\r")
        self.expect("reply:back; previous:hello")
        self.assertEqual(len(self.store.list()), 2)
        self.detach()

    def test_session(self):
        self.start("--new-session", "alpha")
        self.expect("MOCK_TUI_READY")
        self.send("hello\r")
        self.expect("reply:hello")
        self.menu("rename")
        self.expect("新名称")
        self.send("beta\r")
        self.expect("beta")
        self.menu("agent")
        self.expect("MOCK_TUI_READY")
        child = self.store.get("beta_Upper")
        self.assertEqual(child.manifest["upper_parent_sid"], self.store.get("beta").sid)
        self.assertTrue((child.home / "upper-context.json").is_file())
        self.menu("agent")
        self.expect("beta")
        self.detach()
        before = self.cli("status")
        self.assertEqual(len(before["sessions"]), 2)
        pid = before["sessions"][0]["pid"]
        self.start("--resume-session", "beta")
        self.expect("MOCK_TUI_READY")
        self.assertEqual(self.cli("status")["sessions"][0]["pid"], pid)
        self.detach()

    def test_timer(self):
        self.start("--new-session", "timer-work")
        self.expect("MOCK_TUI_READY")
        self.menu("timer")
        self.expect("暂无规则")
        self.send("1s 2 检查进度\r")
        self.expect("已保存")
        self.send(b"\x1b")
        self.expect("\x1b[?1049l")
        sid = self.store.get("timer-work").sid
        events = RuleStore(self.sessions)
        self.expect("timer-")
        try:
            self.wait_for(lambda: len([r for r in events.receipts(sid) if r["status"] == "completed"]) == 2)
        except AssertionError:
            self.fail(str(events.receipts(sid)) + str(self.cli("status")))
        self.assertEqual(len({r["native_turn"] for r in events.receipts(sid)}), 2)
        time.sleep(1.25)
        self.assertEqual(len(events.receipts(sid)), 2)
        self.detach()
        self.assertTrue(self.cli("stop"))
        self.start("--resume-session", "timer-work")
        self.expect("resumed=True")
        self.detach()

    def test_cancel_waiting_last_event_and_preserve_draft(self):
        self.start("--new-session", "draft")
        self.expect("MOCK_TUI_READY")
        managed = self.store.get("draft")
        events = RuleStore(self.sessions)
        self.send("unfinished")
        self.expect("› unfinished")
        rule = self.cli("timer", "draft", "1s", "1", "not sent")["rule"]["id"]
        self.wait_for(lambda: events.receipts() and "draft" in (events.receipts()[0]["reason"] or ""))
        self.cli("cancel", "draft", rule)
        self.send("\r")
        self.expect("reply:unfinished")
        self.assertEqual(events.receipts()[0]["status"], "cancelled")
        self.assertFalse((managed.home / "queue-calls.jsonl").exists())
        self.detach()

    def test_erasing_draft_unblocks_timer_and_commands(self):
        self.start("--new-session", "erase")
        self.expect("MOCK_TUI_READY")
        events = RuleStore(self.sessions)
        self.send("abc")
        self.expect("› abc")
        self.cli("timer", "erase", "1s", "1", "after erase")
        self.wait_for(lambda: events.receipts() and "draft" in (events.receipts()[0]["reason"] or ""))
        self.send(b"\x7f\x7f\x7f")
        self.wait_for(lambda: events.receipts()[0]["status"] == "completed")
        self.detach()

    def test_cancel_from_menu_then_detach(self):
        self.start("--new-session", "cancel")
        self.expect("MOCK_TUI_READY")
        events = RuleStore(self.sessions)
        rule = self.cli("timer", "cancel", "2s", "5", "only once")["rule"]["id"]
        self.expect(rule)
        self.wait_for(lambda: events.receipts() and events.receipts()[0]["status"] == "completed")
        self.menu("timer")
        self.expect("only once")
        self.send("cancel\r")
        self.expect(rule + " · cancel")
        self.send(b"\x1b")
        self.expect("\x1b[?1049l")
        self.detach()
        time.sleep(2.2)
        self.assertEqual(len(events.receipts()), 1)
        self.assertEqual(events.rules(), [])

    def test_queue_rejected_never_resubmitted(self):
        self.start("--new-session", "reject")
        self.expect("MOCK_TUI_READY")
        home = self.store.get("reject").home
        (home / "reject-queue").touch()
        events = RuleStore(self.sessions)
        self.cli("timer", "reject", "1s", "3", "hello")
        self.wait_for(lambda: events.receipts() and events.receipts()[0]["status"] == "unknown")
        time.sleep(1.5)
        self.assertEqual(len((home / "queue-calls.jsonl").read_text().splitlines()), 1)
        self.assertEqual(len(events.receipts()), 1)
        self.detach()

    def test_bounded_recovery(self):
        import psutil

        self.start("--new-session", "recover")
        self.expect("MOCK_TUI_READY")
        managed = self.store.get("recover")
        self.send("seed\r")
        self.expect("reply:seed")
        self.wait_for(lambda: managed.manifest.get("native_id"))
        native = managed.manifest["native_id"]

        def kill_fixture():
            child = psutil.Process(managed.manifest["native_identity"]["pid"])
            self.assertEqual(child.cwd(), str(self.work))
            self.assertIn(str(ROOT / "tests/mock_codex.py"), child.cmdline())
            child.kill()

        self.cli("recovery", managed.sid, "1")
        kill_fixture()
        self.expect("resumed=True")
        self.assertEqual(managed.manifest["native_id"], native)
        self.send("next\r")
        self.expect("reply:next; previous:seed")
        kill_fixture()
        self.wait_for(lambda: self.cli("status")["sessions"][0]["closed"])
        self.assertEqual(RuleStore(self.sessions).rules(managed.sid)[0]["count"], 1)
        self.wait_exit()

    def test_normal_exit_never_restarts(self):
        self.start("--new-session", "normal")
        self.expect("MOCK_TUI_READY")
        self.cli("recovery", "normal", "1")
        self.send(b"\x04")
        self.wait_exit()
        self.assertEqual(RuleStore(self.sessions).rules()[0]["count"], 0)
        self.assertTrue(self.cli("status")["sessions"][0]["closed"])

    def test_direct(self):
        self.start("--no-runner", "--new-session", "plain")
        self.expect("MOCK_TUI_READY")
        self.send("pass upper: through\r")
        self.expect("reply:pass upper: through")
        self.send(b"\x1b[200~upper: demo\x1b[201~\r")
        self.expect("reply:upper: demo")
        self.menu("note")
        self.expect("Enter / Ctrl+S")
        self.send("备忘录\r")
        self.expect("备忘已保存")
        self.assertEqual(next((self.store.get("plain").root / "upper").glob("*.md")).read_text(), "备忘录\n")
        self.send(b"\x04")
        self.wait_exit()

    def test_switch_resize_close_and_export(self):
        self.start("--new-session", "one")
        self.expect("MOCK_TUI_READY")
        self.send("evidence\r")
        self.expect("reply:evidence")
        self.menu("new")
        self.expect("MOCK_TUI_READY")
        termios.tcsetwinsize(self.fd, (25, 75))
        self.proc.send_signal(signal.SIGWINCH)
        self.menu("saved")
        self.expect("会话列表")
        self.send("one\r")
        self.expect("one  ·")
        self.menu("close")
        self.expect("确认关闭")
        self.send("yes\r")
        self.wait_for(lambda: len([s for s in self.cli("status")["sessions"] if not s["closed"]]) == 1)
        self.send("second\r")
        self.expect("reply:second")
        self.detach()
        result = subprocess.run(
            [str(ROOT.parent / "nightly.sh"), "--export-session", "one", "--export-format", "md"],
            cwd=self.work,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("reply:evidence", result.stdout)
        self.assertNotIn("reply:second", result.stdout)

    def test_input_lease_and_epoch(self):
        self.start("--new-session", "lease")
        self.expect("MOCK_TUI_READY")
        from runner_protocol import Endpoint
        from kokoro_config import Config
        from unittest.mock import patch

        with patch.dict(os.environ, self.env, clear=True):
            ep = Endpoint(Config())
            ep.ensure()
            session = self.store.get("lease")
            with self.assertRaisesRegex(ValueError, "owned"):
                ep.call("open", sid=session.sid, arguments=[], width=80, rows=24)
            with self.assertRaisesRegex(ValueError, "epoch"):
                ep.call("input", sid=session.sid, epoch="old", data="")
            with self.assertRaisesRegex(ValueError, "ownership"):
                ep.call("input", sid=session.sid, lease="other", data="")
        self.detach()

    def test_no_completion_loop(self):
        self.start("--new-session", "safe")
        self.expect("MOCK_TUI_READY")
        sid = self.store.get("safe").sid
        events = RuleStore(self.sessions)
        events.apply(
            sid,
            {
                "id": "once",
                "trigger": {"type": "turn_completed"},
                "message": "check",
                "cooldown_seconds": 0,
                "coalesce": False,
            },
        )
        self.wait_for(lambda: events.rules(sid)[0]["signal"])
        self.send("run\r")
        self.expect("reply:run")
        self.detach()
        self.wait_for(lambda: any(r["status"] == "completed" for r in events.receipts(sid)))
        time.sleep(1.4)
        self.assertEqual(len(events.receipts(sid)), 1)
