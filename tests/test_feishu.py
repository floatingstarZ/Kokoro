"""Offline Feishu checks. No SDK, credentials or running project required."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr
from dataclasses import replace
import io
import json
import os
from pathlib import Path
from queue import SimpleQueue
import socket
import sqlite3
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from kokoro import feishu
from kokoro.core.space import Space
from kokoro.web.server import Handler, WebServer

CONFIG = feishu.Config("cli_fixture", "private-test-secret", "ou_owner", "a" * 32)


def event(text="任务 测试", number=1):
    return NS(schema="2.0", header=NS(app_id=CONFIG.app_id, tenant_key="tenant", event_id=f"event-{number}",
                                     event_type="im.message.receive_v1"), event=NS(
        sender=NS(sender_id=NS(open_id=CONFIG.open_id), sender_type="user", tenant_key="tenant"),
        message=NS(chat_type="p2p", message_type="text", chat_id="oc_private", message_id=f"om_{number}",
                   content=json.dumps(dict(text=text)))))


class Isolated(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        empty = str(self.home / "empty")
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), KOKORO_SPACES=str(self.home / "spaces"),
                                     KOKORO_NATIVE_HOME=empty, CODEX_HOME=empty))
        self.folder = self.home / ".config/kokoro/feishu"
        self.folder.mkdir(mode=0o700, parents=True)
        self.path = self.folder / "config.toml"
        self.db_path = self.folder / "inbox.sqlite3"
        self.config = CONFIG
        self.write_config()
        self.posts = []
        self.api = Mock()
        self.machine = "machine"
        self.restart()

        resolve, connect, connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex
        blocked = []

        def local(fn, host, *args):
            if host != "127.0.0.1":
                blocked.append(True)
                raise AssertionError("outbound network blocked")
            return fn(*args)

        self.addCleanup(self.assertFalse, blocked)
        self.enterContext(patch.object(socket, "getaddrinfo", lambda host, *a: local(resolve, host, host, *a)))
        self.enterContext(patch.object(socket.socket, "connect",
                                       lambda sock, address: local(connect, address[0], sock, address)))
        self.enterContext(patch.object(socket.socket, "connect_ex",
                                       lambda sock, address: local(connect_ex, address[0], sock, address)))

    def write_config(self):
        self.path.write_text("".join(f'{key} = "{value}"\n' for key, value in vars(self.config).items()))
        self.path.chmod(0o600)

    def restart(self):
        if hasattr(self, "db"):
            self.db.close()
        with feishu.settings() as (config, path):
            self.db = self.enterContext(closing(sqlite3.connect(path, check_same_thread=False)))
            self.bot = feishu.Bot(config, self.db, self.machine, self.api)

    def post(self, text, token):
        self.posts.append((text, token))

    def flush(self):
        for _ in range(100):
            if not self.bot.step(self.post):
                return
        self.fail("queue failed to yield")

    def advance(self):
        self.bot.sql("UPDATE jobs SET due=0 WHERE due IS NOT NULL")
        self.flush()


class Offline(Isolated):
    def test_reject_before_storage(self):
        self.bot.receive(None)
        self.bot.receive(NS())
        for field, values in {
            "schema": ["1.0", None], "header.app_id": ["cli_other", None], "header.event_id": ["", {}],
            "header.event_type": ["another"], "header.tenant_key": ["other", None],
            "event.sender.sender_id.open_id": ["ou_other", "ou_owner ", "", None, []],
            "event.sender.sender_type": ["bot", "app", "USER", None], "event.sender": [None],
            "event.message.chat_type": ["group", None], "event.message.message_type": ["file", None],
            "event.message.chat_id": [None, " "], "event.message.lark_agent_context": [NS()],
            "event.message.message_id": ["", None, "bad id", []],
            "event.message.content": ["null", "[]", "{}", "?", '{"text":42}', {}, None,
                                      '{"text":"进度","text":"任务 派发"}', '{"text":"任务 派发","sid":"x"}'],
        }.items():
            for value in values:
                data = parent = event()
                keys = field.split(".")
                for name in keys[:-1]:
                    parent = getattr(parent, name)
                setattr(parent, keys[-1], value)
                self.bot.receive(data)
        for text in ("", "  ", "任务 \x00", "任务 \ud800"):
            self.bot.receive(event(text))
        self.assertFalse(self.bot.sql("SELECT 1 FROM jobs"))
        self.api.assert_not_called()

    def test_no_implicit_dispatch_and_limits(self):
        for n, cmd in enumerate(("帮助", "", "普通消息", "/send", "/status 他人", "任务", "任务 " + "好"*40001)):
            self.bot.receive(event(cmd, n))
        self.flush()
        self.api.assert_not_called()
        self.assertEqual(len(self.posts), 6)
        self.assertIn("40000", self.posts[-1][0])
        self.assertEqual(feishu.command(CONFIG, event("/send " + "😀"*40000))[1], "task")

    def test_private_config_lock_and_storage(self):
        with feishu.settings():
            with self.assertRaises(BlockingIOError), feishu.settings():
                pass
        self.assertEqual(self.db_path.stat().st_mode & 0o777, 0o600)
        for path in (self.path, self.folder, self.db_path):
            mode = path.stat().st_mode
            path.chmod(mode | 0o004)
            with self.assertRaises(ValueError), feishu.settings():
                pass
            path.chmod(mode)
        for path in (self.path, self.db_path):
            dest = path.with_suffix(".old")
            path.rename(dest)
            path.symlink_to(dest)
            with self.assertRaises(OSError), feishu.settings():
                pass
            path.unlink()
            path.hardlink_to(dest)
            with self.assertRaises(ValueError), feishu.settings():
                pass
            path.unlink()
            dest.rename(path)
        self.path.unlink()
        with self.assertRaises(FileNotFoundError), feishu.settings():
            pass
        for field in vars(CONFIG):
            for bad in ("", " ", None, True, []):
                with self.assertRaises(ValueError):
                    replace(CONFIG, **{field: bad})
        self.assertNotIn(CONFIG.app_secret, repr(CONFIG))

    def test_concurrent_redelivery_restart_and_scope(self):
        data = [event() for _ in range(50)]
        for n, item in enumerate(data):
            item.header.event_id = f"event-{n}"
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(self.bot.receive, data))
        self.assertEqual(self.bot.sql("SELECT count(*) FROM jobs")[0], 1)
        self.api.assert_not_called()
        for field, value in (("sid", "b"*32), ("open_id", "ou_other"), ("app_id", "cli_other")):
            self.config = replace(CONFIG, **{field: value})
            self.write_config()
            self.restart()
            self.flush()
        self.config = CONFIG
        self.write_config()
        self.machine = "other-space"
        self.restart()
        self.flush()
        self.api.assert_not_called()
        self.assertFalse(self.posts)
        self.machine = "machine"
        self.restart()
        key = feishu.command(CONFIG, data[0])[0]
        self.api.side_effect = [dict(state="idle", queued=0, target_sid=CONFIG.sid), dict(id=key)]
        self.bot.step(self.post)
        self.assertEqual(self.api.call_args.args, ("send",))
        self.assertEqual(self.api.call_args.kwargs["sid"], CONFIG.sid)
        self.assertEqual(self.api.call_args.kwargs["text"], "测试")
        self.assertEqual(self.api.call_args.kwargs["request_id"], key)
        self.assertFalse(self.bot.sql("SELECT body FROM jobs")[0])

    def test_slow_backend_does_not_block_receive(self):
        entered, release = threading.Event(), threading.Event()

        def slow(*args, **kwargs):
            entered.set()
            release.wait(5)
            raise TimeoutError("private-test-secret")

        self.api.side_effect = slow
        self.bot.receive(event("进度"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            worker = pool.submit(self.bot.step, self.post)
            try:
                self.assertTrue(entered.wait(1))
                pool.submit(self.bot.receive, event("帮助", 2)).result(1)
            finally:
                release.set()
            worker.result(1)
        self.flush()
        self.assertEqual(len(self.posts), 2)
        self.assertNotIn(CONFIG.app_secret, str(self.posts))

    def test_untrusted_status_and_failure_never_forward_output(self):
        for n, change in enumerate((dict(target_sid="another"), dict(id="another"),
                                    dict(state="failed"), dict(state="interrupted"),
                                    dict(state="unknown"), dict(state="cancelled"), dict(answer=None))):
            data = event(number=n)
            key = feishu.command(CONFIG, data)[0]
            self.bot.receive(data)
            self.api.side_effect = [dict(target_sid=CONFIG.sid, state="idle", queued=0), dict(id=key),
                                    dict(id=key, state="completed", target_sid=CONFIG.sid,
                                         answer="PRIVATE", output="PRIVATE") | change]
            self.flush()
            self.assertNotIn("PRIVATE", str(self.posts))
            self.assertEqual(len(self.posts), 2 * (n+1))

    def test_secret_is_not_queued_echoed_or_logged(self):
        self.bot.receive(event("任务 " + CONFIG.app_secret))
        self.assertNotIn(CONFIG.app_secret, self.bot.sql("SELECT body FROM jobs")[0])
        self.flush()
        self.api.assert_not_called()
        task = event(number=2)
        key = feishu.command(CONFIG, task)[0]
        self.bot.receive(task)
        self.api.side_effect = [dict(target_sid=CONFIG.sid, state="idle", queued=0), dict(id=key),
                                dict(target_sid=CONFIG.sid, id=key, state="completed", answer=CONFIG.app_secret)]
        self.flush()
        self.assertNotIn(CONFIG.app_secret, str(self.posts))
        self.path.write_text("invalid = " + CONFIG.app_secret)
        with patch.object(sys, "argv", ["bot", "-C", str(self.home)]), patch("logging.disable"), \
                patch("os.umask"), patch.object(feishu, "sdk") as sdk, self.assertRaises(SystemExit) as exc:
            feishu.main()
        sdk.assert_not_called()
        self.assertNotIn(CONFIG.app_secret, str(exc.exception))

    def test_uncertain_send_window_and_error_redaction(self):
        self.bot.receive(event("帮助"))
        with redirect_stderr(io.StringIO()) as errors:
            def fail(text, token):
                self.post(text, token)
                raise TimeoutError(CONFIG.app_secret)

            self.bot.step(fail)
            self.restart()
            self.assertFalse(self.bot.step(fail))
            self.bot.sql("UPDATE jobs SET due=0")
            self.bot.step(fail)
            self.assertEqual(self.posts[0], self.posts[1])
            self.bot.sql("UPDATE jobs SET due=0,first_try=?", time.time()-3601)
            self.flush()
            self.assertEqual(len(self.posts), 2)
            self.assertEqual(tuple(self.bot.sql("SELECT stage,body FROM jobs")), ("uncertain", ""))
        self.assertNotIn(CONFIG.app_secret, errors.getvalue())


class LocalSpace(Isolated):
    """Real control, HTTP API, Space, SQLite queue and runner with a fake Codex transport."""

    def setUp(self):
        super().setUp()
        self.cwd = self.home / "project"
        self.cwd.mkdir()
        http = self.http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.space = s = self.space = Space(self.cwd, http.server_port)
        self.addCleanup(s.close)
        s.connect = s.terminal = lambda *a: self.fail("unexpected native access")
        s.load = lambda name: "isolated-thread"
        s.client = NS(connected=True, process=NS(pid=1), disconnect=lambda: None, drain=lambda: None,
                      events=SimpleQueue(), request=Mock(return_value={"turn": {"id": "turn1"}}))
        http.key, http.access = "fake-control", "fake-web-access"
        http.worker = threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True)
        http.worker.start()
        self.addCleanup(http.worker.join)
        self.addCleanup(http.shutdown)
        self.machine, self.api = feishu.local_api(self.cwd)
        (Path(self.machine) / "service.json").write_text(json.dumps(dict(port=http.server_port, key=http.key)))
        sid = self.api("create", name="专用")["sid"]
        self.config = replace(CONFIG, sid=sid)
        self.write_config()
        self.restart()

    def complete(self, answer, turn_id="turn1"):
        s = self.space
        s.tick()
        turn = dict(id=turn_id, status="completed", items=[
            dict(type="agentMessage", phase="commentary", text="PRIVATE-DELTA"),
            dict(type="agentMessage", phase="final_answer", text=answer)])
        s.client.events.put(dict(method="turn/completed", params=dict(threadId="isolated-thread", turn=turn)))
        s.tick()
        self.bot.sql("UPDATE jobs SET due=0 WHERE due IS NOT NULL")


class Backend(LocalSpace):
    def test_sid_routing_progress_and_final_only(self):
        sid = self.config.sid
        data = event("任务 第一行\n第二行")
        self.bot.receive(data)
        self.api("rename", name="专用", new_name="改名", sid=sid)
        self.api("create", name="专用")
        self.restart()
        self.flush()
        self.bot.receive(event("进度", 2))
        self.flush()
        self.assertIn("排队 1 条", self.posts[-1][0])
        self.assertEqual([tuple(row) for row in self.space.db.execute("SELECT name,body,target_sid FROM messages")],
                         [("改名", "第一行\n第二行", sid)])
        self.complete("本次答复")
        self.assertEqual(self.space.client.request.call_count, 1)
        with self.space.db:
            for name in ("改名", "专用"):
                self.space.enqueue(name, name, "user", "PRIVATE", None, 0)
                self.space.db.execute("UPDATE messages SET state='completed',output='PRIVATE' WHERE id=?", (name,))
                self.space.replies.add(name, time.time(), "PRIVATE")
        self.restart()
        self.bot.receive(data)
        self.flush()
        self.assertEqual(len(self.posts), 3)
        self.assertTrue(self.posts[-1][0].endswith("已完成\n本次答复"))
        self.assertNotIn("PRIVATE", str(self.posts))
        self.assertFalse(self.bot.sql("SELECT 1 FROM jobs WHERE body!='' OR due IS NOT NULL"))

    def test_rejected_id_never_reads_preexisting_result(self):
        key = feishu.command(self.config, event())[0]
        self.api("send", sid=self.config.sid, text="不同任务", request_id=key)
        self.complete("PRIVATE")
        self.bot.receive(event())
        self.flush()
        self.assertEqual(len(self.posts), 1)
        self.assertIn(feishu.UNKNOWN, self.posts[0][0])
        self.assertNotIn("PRIVATE", str(self.posts))

    def test_concurrent_tasks_and_web_recovery(self):
        self.space.client.request.side_effect = [dict(turn=dict(id="turn1")), dict(turn=dict(id="turn2"))]
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self.bot.receive, [event(number=n) for n in (1, 2, 2, 1)]))
        self.flush()
        self.assertEqual(len(self.posts), 2)
        self.complete("第一份")
        record = Path(self.machine) / "service.json"
        saved = record.read_bytes()
        record.unlink()
        self.bot.receive(event("进度", 3))
        self.advance()
        self.assertIn("不可用", self.posts[-1][0])
        self.restart()
        record.write_bytes(saved)
        self.advance()
        self.complete("第二份", "turn2")
        self.flush()
        self.assertEqual(len(self.posts), 5)
        for i, text in enumerate(("第一份", "第二份")):
            self.assertTrue(self.posts[3+i][0].endswith(text))
            self.assertEqual(self.posts[i][0].split()[0], self.posts[3+i][0].split()[0])
        self.assertEqual(self.space.client.request.call_count, 2)

    def test_lost_receipt_uses_status_without_resending(self):
        def lose(action, **kwargs):
            result = self.api(action, **kwargs)
            if action == "send":
                raise TimeoutError(CONFIG.app_secret)
            return result

        self.bot.api = Mock(side_effect=lose)
        with redirect_stderr(io.StringIO()) as errors:
            self.bot.receive(event())
            self.flush()
        self.assertNotIn(CONFIG.app_secret, errors.getvalue())
        self.assertFalse(self.posts)
        self.assertEqual([c.args[0] for c in self.bot.api.call_args_list], ["status", "send", "status"])
        self.restart()
        self.complete("OK")
        self.flush()
        self.assertEqual(len(self.posts), 1)
        self.assertTrue(self.posts[0][0].endswith("OK"))
        self.assertEqual(self.space.one("SELECT count(*) FROM messages")[0], 1)

    def test_multipart_resume(self):
        self.bot.receive(event())
        self.flush()
        answer = ("中文😄abc\\\"\n" * 20000) + "end"
        self.complete(answer)
        self.bot.step(self.post)
        self.bot.step(self.post)
        self.restart()
        self.flush()
        parts = self.posts[1:]
        self.assertGreater(len(parts), 2)
        self.assertEqual(len(set(t for _, t in parts)), len(parts))
        self.assertEqual("".join(x.split("\n", 1)[1] for x, _ in parts).split("\n", 1)[1], answer)

    def test_unavailable_and_closed_agent(self):
        self.api("close", sid=self.config.sid)
        self.bot.receive(event())
        self.flush()
        self.assertIn("未派发", self.posts[-1][0])
        self.api("delete", name="专用", sid=self.config.sid)
        self.api("create", name="专用")
        self.bot.receive(event(number=2))
        self.flush()
        self.assertIn("未派发", self.posts[-1][0])
        self.assertFalse(self.space.one("SELECT 1 FROM messages"))

    def test_check_is_local_and_sdk_is_optional(self):
        with patch.dict(sys.modules, lark_oapi=None), patch.object(sys, "argv", ["bot", "-C", str(self.cwd)]), \
                patch("logging.disable"), patch("os.umask"):
            with self.assertRaisesRegex(SystemExit, "SDK"):
                feishu.main()
            sys.argv.append("--check")
            feishu.main()


if __name__ == "__main__":
    unittest.main()
