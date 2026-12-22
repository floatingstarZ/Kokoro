"""Watch previews on a temporary loopback server, with no native sessions."""
import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kokoro.core.space import Space
from kokoro.core.watch import add_watch
from kokoro.errors import RequestError
from kokoro.web.server import Handler, WebServer, state_response


class Watch(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cache = "Library/Caches" if os.uname().sysname == "Darwin" else ".cache"
        env = {k: os.environ[k] for k in ("PATH", "NODE_PATH", "PLAYWRIGHT_BROWSERS_PATH",
                                         "WATCH_SHOTS") if k in os.environ}
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / cache / "ms-playwright"))
        env.update(HOME=str(root), TMPDIR=str(root), CFFIXED_USER_HOME=str(root),
                   KOKORO_SPACES=str(root / "spaces"), KOKORO_NATIVE_HOME=str(root / "empty"),
                   CODEX_HOME=str(root / "empty"), TAB_KEY=secrets.token_urlsafe(32))
        self.enterContext(patch.dict(os.environ, env, clear=True))
        http = self.http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.stopping = threading.Event()
        http.stats = SimpleNamespace(latest=None)
        http.access = env["TAB_KEY"]
        s = self.s = http.space = Space(root, http.server_port)
        self.addCleanup(s.close)
        s.connect = s.terminal = Mock(side_effect=AssertionError("unexpected native access"))
        names = dict(a="向导", b="安装检查", c="文档校对", d="体验复核", e="发布助手")
        now = int(time.time()) - 80
        with s.db:
            s.db.executemany("INSERT INTO agents(name,sid,thread) VALUES(?,?,?)",
                             [(name, sid, "thread-" + sid) for sid, name in names.items()])
            for mid, sid, state, body, output in [
                ("check", "b", "running", "在全新环境检查首次安装。", ""),
                ("later", "b", "queued", "下一项排队任务", ""),
                ("guide", "c", "completed", "补充新手教程。", "已写好首次启动流程，增加两张窄屏截图。"),
                ("test", "d", "completed", "检查多标签并行查看。", "桌面与手机视口已通过，三个标签可独立切换。"),
                ("release", "e", "queued", "整理本周发布说明。", ""),
            ]:
                s.db.execute("""INSERT INTO messages(id,name,sender,ts,state,body,target_sid,turn,started,output)
                    VALUES(?,?,'user',?,?,?,?,?,?,?)""", (mid, names[sid], now, state, body, sid,
                    mid if state != "queued" else None, now if state == "running" else None, output))
        s.live["check"] = dict(output="已完成依赖安装，正在核对启动入口。", activity="运行命令", final="private")

    def test_preview(self):
        s = self.s
        result = s.snapshot(None)
        sql = []
        s.db.set_trace_callback(sql.append)
        add_watch(s, result, {})
        self.assertNotIn("watch", result)
        self.assertFalse(sql)
        for ids in (None, "a", [None], list("abcde")):
            with self.assertRaises(RequestError):
                add_watch(s, result, dict(watch=ids))
        add_watch(s, result, dict(watch=["a", "b", "missing", "b"]))
        self.assertEqual(len(sql), 2)
        self.assertEqual(set(result["watch"]), {"a", "b"})
        self.assertIsNone(result["watch"]["a"])
        card = result["watch"]["b"]
        self.assertEqual(card["state"], "running")
        self.assertEqual(card["output"], s.live["check"]["output"])
        self.assertNotIn("final", card)
        self.assertNotIn("turn", card)
        s.db.execute("UPDATE messages SET body=?,output=? WHERE id='test'", ("问"*500, "答"*2000))
        s.db.execute("UPDATE messages SET target_sid='stale' WHERE id='guide'")
        add_watch(s, result, dict(watch=["c", "d"]))
        self.assertIsNone(result["watch"]["c"])
        self.assertEqual(result["watch"]["d"]["body"], "问"*160 + "…")
        self.assertEqual(result["watch"]["d"]["output"], "…" + "答"*480)

    def test_state_version(self):
        def read(version=None):
            data = dict(watch=["b"], state_version=version)
            with self.s.state_view(None) as state:
                add_watch(self.s, state, data)
            result = state_response("local", data, state, None)
            return json.loads(result) if isinstance(result, bytes) else result

        version = read()["state_version"]
        self.assertTrue(read(version)["unchanged"])
        self.s.live["check"]["output"] = "📝"*550 + "完成"
        update = read(version)
        self.assertNotEqual(update["state_version"], version)
        self.assertEqual(update["watch"]["b"]["output"], "…" + "📝"*478 + "完成")

    def test_browser(self):
        changes = self.s.db.total_changes
        threading.Thread(target=self.http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.http.shutdown)
        subprocess.run(["node", Path(__file__).with_suffix(".cjs"),
                        f"http://127.0.0.1:{self.http.server_port}"], timeout=45, check=True)
        self.s.terminal.assert_not_called()
        self.assertEqual(self.s.db.total_changes, changes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
