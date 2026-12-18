"""Run with PYTHONPATH=src. Only synthetic messages and a disposable loopback Web."""
import os
import secrets
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kokoro.core.space import Space
from kokoro.runtime import uid
from kokoro.web.server import Handler, WebServer


def add(space, name, number, body=None):
    agent = space.agent(name)
    title = ["核对退款金额", "核对跨日订单", "检查导出列", "复查手续费", "确认扣款日期"][number % 5]
    answer = (f"第 {number:02d} 组已核对，共 {20+number} 笔。订单号、结算时间和实收金额均与原表一致。\n"
              "已把这组的核对结果写入清单，下一组可以继续。")
    if name == "结算-对账" and number == 76:
        title = "确认蓝桥批次的尾差"
        answer = "蓝桥批次差 0.03 元，来自三笔分摊。\n先按订单汇总，再四舍五入到分。下次导出时保留原始精度。"
    mid, now = uid(), time.time()
    space.db.execute("""
        INSERT INTO messages(id,name,sender,body,ts,state,turn,output,depth,target_sid)
        VALUES(?,?,'user',?,?,'completed',?,?,1,?)
    """, (mid, name, body or f"第 {number:02d} 组 · {title}", now, uid(), answer, agent["sid"]))
    space.replies.add(mid, now, answer)


class Reading(unittest.TestCase):
    def run_case(self, size):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home = str(root / "empty")
        self.enterContext(patch.dict(os.environ, KOKORO_SPACES=str(root / "spaces"),
                                     KOKORO_NATIVE_HOME=home, CODEX_HOME=home))
        http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.stopping = threading.Event()
        http.stats = SimpleNamespace(latest=None)
        http.access = secrets.token_urlsafe(32)
        space = http.space = Space(root, http.server_port)
        self.addCleanup(space.close)
        space.skills = root / "skills"
        def no_native(*args):
            self.fail("unexpected native access")

        space.terminal = space.connect = no_native
        with space.db:
            for name in "总览 首页 积分 通知 文案 导购 支付 验收 组件 移动端 商品 运营 分析 客服 版本 结算-导出 结算-对账 结算-退款 结算-回归 结算-旧版".split():
                space.db.execute("INSERT INTO agents(name,sid,thread,closed_at) VALUES(?,?,?,?)",
                                 (name, uid(), uid(), time.time() if name == "结算-旧版" else None))
                for i in range(1, 101 if name == "结算-对账" else 5):
                    add(space, name, i)

        # Simulate completion synchronously, without launching a model or a worker.
        def send(data, **kwargs):
            self.assertEqual(data["action"], "send")
            name = space.by_sid(data["sid"])["name"]
            self.assertEqual(name, data["name"])
            with space.db:
                add(space, name, space.one("SELECT count(*) FROM messages WHERE name=?", name)[0]+1,
                    data["text"])
            return {}

        space.action = send
        threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(http.shutdown)
        env = {k: os.environ[k] for k in ("PATH", "NODE_PATH", "READING_SHOTS", "PLAYWRIGHT_BROWSERS_PATH")
               if k in os.environ}
        cache = "Library/Caches" if os.uname().sysname == "Darwin" else ".cache"
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / cache / "ms-playwright"))
        env.update(HOME=str(root), TMPDIR=str(root), TAB_KEY=http.access)
        subprocess.run(["node", Path(__file__).with_suffix(".cjs"),
                        f"http://127.0.0.1:{http.server_port}", size], env=env, check=True, timeout=75)

    def test_desktop(self):
        self.run_case("desktop")

    def test_narrow(self):
        self.run_case("narrow")


if __name__ == "__main__":
    unittest.main(verbosity=2)
