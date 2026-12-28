"""PYTHONPATH=src python tests/network/history_search_checks.py. Synthetic local Web only."""

import json
import os
import secrets
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kokoro.core.space import Space
from kokoro.errors import RequestError, SessionMissing
from kokoro.web.server import Handler, WebServer

MAIN, OTHER, FORK, CLOSED, EMPTY = (c * 32 for c in "abcde")
TOTAL, CUT, STAMP = 3347, 141, 1797588000
SPECIAL = """%_.*[x](/)?+^$|\\'&" <img src=x onerror=alert(9)>"""


def message(i, sid=MAIN):
    name = {MAIN: "订单核对", OTHER: "异会话", FORK: "分支核对", CLOSED: "结算归档"}[sid]
    body, output = f"第 {i:04d} 批 · 请核对导出清单", f"已复核 {20+i%31} 笔订单，实收金额与清单一致。"
    if i <= 324 and i % 4 == 0:
        if i % 12 != 4:
            body += "，蓝桥门店的记录齐全吗？"
        if i % 12 != 8:
            output = "蓝桥门店有两笔跨日，已保留原始入账时间。"
    if i == 19:
        body, output = "第 0019 批 · 结算单为何多出三分钱？", "老码头有三笔分摊尾差。\n请按订单汇总，再舍入到分。"
    if i in (33, 34):
        body = output = "同刻同文"
    if i == 45:
        body, output = "字面查询 " + SPECIAL, "只显示文本 <script>alert(2)</script> " + SPECIAL
    if i == 46:
        body = "【KoKoRo · 首次对齐】" + "历史记录。" * 160 + "折叠关键词"
    if i == 47:
        output = "订单核验明细。" * 1400 + "😀末尾唯一位置✦" + "已核对。" * 60
    if i == 50:
        body, output = "Straße 和中文", "附件 Repo/CaSe.AA 已存档"
    if i == TOTAL - 48:
        output += "\n本批的补充说明。" * 45
    if i == CUT:
        body = "分叉界线"
    if i == CUT + 1:
        output = "分叉之后的私有内容"
    if sid == OTHER:
        body, output = "异会话独有", "退款复查"
    if sid == FORK:
        body, output = f"分支第 {i} 问", "分支独有答复"
    if sid == CLOSED:
        body, output = "已归档清单", "旧版导出"
    mid = f"{sid[0]}-{i}"
    return dict(id=mid, name=name, sender="user", body=body, output=output, ts=STAMP, state="completed",
                turn="turn-" + mid, depth=1, target_sid=sid)


def insert(s, start, stop, sid=MAIN):
    s.db.executemany("""INSERT INTO messages(id,name,sender,body,output,ts,state,turn,depth,target_sid)
        VALUES(:id,:name,:sender,:body,:output,:ts,:state,:turn,:depth,:target_sid)""",
        (message(n, sid) for n in range(start, stop + 1)))


class Search(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = {k: os.environ[k] for k in ("PATH", "NODE_PATH", "PLAYWRIGHT_BROWSERS_PATH", "SEARCH_SHOTS")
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
            for sid in (MAIN, OTHER, FORK, CLOSED, EMPTY):
                name = message(1, sid)["name"] if sid != EMPTY else "空白"
                s.db.execute("INSERT INTO agents(name,sid,thread,parent_sid,closed_at) VALUES(?,?,?,?,?)",
                             (name, sid, "thread-" + sid, MAIN if sid == FORK else None, STAMP if sid == CLOSED else None))
            insert(s, 1, 50)
            insert(s, 1, 3, OTHER)
            insert(s, 51, TOTAL)
            insert(s, 1, 128, FORK)
            insert(s, 1, 1, CLOSED)
            s.replies.add("a-19", STAMP, "仅这一段最终答复")
        # Two real byte boundaries in entirely synthetic rollouts. Both files
        # contain later turns that the child must never see.
        folder = (s.home / "sessions").resolve() / "2026/12/18"
        self.assertTrue(folder.is_relative_to(root.resolve()))
        folder.mkdir(parents=True)
        base = None
        for lo, hi in [(1, 79), (80, CUT)]:
            tid = f"00000000-0000-0000-0000-{lo:012d}"
            with (folder / f"rollout-2026-12-18T00-00-00-{tid}.jsonl").open("wb") as f:
                def emit(kind, **payload):
                    row = dict(type=kind, payload=payload, timestamp="2026-12-18T10:00:00Z")
                    f.write((json.dumps(row, ensure_ascii=False) + "\n").encode())

                emit("session_meta", id=tid, history_base=base)
                for i in range(lo, hi+2):
                    m = message(i)
                    if i == 34:
                        continue
                    emit("event_msg", type="task_started", turn_id=m["turn"])
                    emit("event_msg", type="user_message", message=m["body"])
                    if i == 33:
                        emit("event_msg", type="user_message", message=m["body"])
                    emit("event_msg", type="task_complete", turn_id=m["turn"], last_agent_message=m["output"])
                    if i == hi:
                        base = dict(thread_id=tid, end_byte_offset=f.tell())
        prefix = s.archive.inherited["thread-" + FORK] = s.archive.base_messages(dict(history_base=base))
        self.assertEqual(len(prefix), CUT)
        self.assertEqual(prefix[32], prefix[33])

    def test_search(self):
        from kokoro.core.history import search_history

        s = self.space
        before = s.snapshot("订单核对")
        writes = s.db.total_changes
        self.assertEqual(len(before["messages"]), 100)
        for word, sid in [("蓝桥", MAIN), ("第", FORK), ("同刻同文", FORK), (SPECIAL, MAIN),
                          ("strasse", MAIN), ("repo/CASE.aa", MAIN), ("末尾唯一位置✦", MAIN),
                          ("折叠关键词", MAIN), ("异会话独有", MAIN), ("分叉之后的私有内容", FORK),
                          ("分支独有", MAIN), ("旧版导出", CLOSED), ("答复", EMPTY)]:
            rows = s.history(s.by_sid(sid)["name"], 10000)
            expected, keys, start, distance = [], [], None, 0
            for row in reversed(rows):
                distance += bool(row.get("inherited"))
                if any(word.casefold() in row[k].casefold() for k in ("body", "output")):
                    expected.append(f"base:{sid}:{distance}" if distance else "msg:" + row["id"])
            while True:
                hits = search_history(s, sid, word, start)
                for hit in hits["hits"]:
                    keys.append(hit["record"])
                    for fragment in (hit["question"], hit["answer"]):
                        if fragment:
                            self.assertEqual(fragment[1].casefold(), word.casefold())
                            self.assertLessEqual(len("".join(fragment)), 86 + len(word))
                self.assertLessEqual(len(keys), len(expected))
                start = hits["next"]
                if start is None:
                    break
                self.assertEqual(len(hits["hits"]), 20)
            self.assertEqual(keys, expected, word)
        self.assertEqual(s.db.total_changes, writes)
        self.assertIsNone(s.snapshot("订单核对", history_version=before["history_version"])["messages"])

    def test_windows(self):
        from kokoro.core.history import history_page, search_history

        s = self.space
        records = [f"base:{FORK}:{i}" for i in range(CUT, 0, -1)] + [f"msg:c-{i}" for i in range(1, 129)]
        for i in [0, 1, 29, CUT-11, CUT-1, CUT, CUT+1, len(records)-1]:
            for direction in ("before", "after", "around"):
                for limit in (1, 2, 21, 100):
                    args = dict(before=None, limit=limit)
                    args[direction] = records[i]
                    result = history_page(s, FORK, **args)
                    lo = {"before": i-limit, "after": i+1, "around": i-limit//2}[direction]
                    hi = lo + limit
                    self.assertEqual([r["record"] for r in result["messages"]], records[max(0,lo):hi])
                    self.assertEqual(result["has_more"], lo > 0)
                    if direction != "before":
                        self.assertEqual(result["has_newer"], hi < len(records))
        # With no inherited prefix, a one-row view must still probe both sides.
        for i in (1, 2, TOTAL):
            key = f"msg:a-{i}"
            page = history_page(s, MAIN, None, 1, around=key)
            self.assertEqual([m["record"] for m in page["messages"]], [key])
            self.assertEqual(page["has_more"], i > 1)
            self.assertEqual(page["has_newer"], i < TOTAL)
        self.assertNotIn("record", s.archive.inherited["thread-" + FORK][0])
        for bad in ("msg:b-1", f"base:{MAIN}:1", f"base:{FORK}:0", f"base:{FORK}:142", {}, "\udcff"):
            with self.assertRaises(RequestError):
                search_history(s, FORK, "蓝桥", bad)
            with self.assertRaises(RequestError):
                history_page(s, FORK, None, around=bad)
        with self.assertRaises(RequestError):
            history_page(s, MAIN, "msg:a-1", after="msg:a-2")
        for q in (None, "", "  ", 1, [], "x"*161, "\ud800"):
            with self.assertRaises(RequestError):
                search_history(s, MAIN, q)
        with self.assertRaises(SessionMissing):
            search_history(s, "removed", "蓝桥")

    def test_arrivals(self):
        from kokoro.core.history import history_page, search_history

        s = self.space
        page = search_history(s, MAIN, "蓝桥")
        with s.db:
            insert(s, TOTAL+1, TOTAL+1)
            s.db.execute("UPDATE messages SET state='running' WHERE id=?", (f"a-{TOTAL+1}",))
        s.live[f"turn-a-{TOTAL+1}"] = dict(output="蓝桥实时答复", final="不可见", activity="额外工具")
        keys = []
        while True:
            keys.extend(hit["record"] for hit in page["hits"])
            if not page["next"]:
                break
            page = search_history(s, MAIN, "蓝桥", page["next"])
        self.assertEqual(keys, [f"msg:a-{i}" for i in range(324, 0, -4)])
        self.assertFalse(search_history(s, MAIN, "不可见")["hits"])
        self.assertFalse(search_history(s, MAIN, "额外工具")["hits"])
        key = search_history(s, MAIN, "蓝桥")["hits"][0]["record"]
        row = history_page(s, MAIN, None, 21, around=key)["messages"][-1]
        self.assertEqual(row["output"], "蓝桥实时答复")
        self.assertNotIn("final", row)

    def serve(self):
        http = WebServer(("127.0.0.1", 0), Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.terminal.shutdown)
        http.stopping = threading.Event()
        http.stats = SimpleNamespace(latest=None)
        http.access = secrets.token_urlsafe(32)
        s = http.space = self.space

        # Synthetic arrivals only. State, history and search use the production Handler.
        def send(data, **kwargs):
            self.assertEqual((data["action"], data["sid"]), ("send", MAIN))
            op = data["text"]
            n = s.one("SELECT count(*) FROM messages WHERE name='订单核对'")[0]
            with s.db:
                if op == "start":
                    insert(s, n+1, n+1)
                    s.db.execute("UPDATE messages SET state='running',output='' WHERE id=?", (f"a-{n+1}",))
                    s.live[f"turn-a-{n+1}"] = dict(output="正在复核流水", activity="读取清单", final="不可见")
                elif op == "queue":
                    insert(s, n+1, n+1)
                    s.db.execute("UPDATE messages SET state='queued',body='松涛问笺，下一轮请看这里',output='' WHERE id=?",
                                 (f"a-{n+1}",))
                elif op.startswith("lines:"):
                    count = int(op.split(":")[1])
                    self.assertIn(count, (1, 6, 34, 40))
                    view, = s.live.values()
                    first = view["output"].count("\n") + 1
                    view["output"] += "".join(f"\n观测点 {i:02}，水位与记录相符。" for i in range(first, first+count))
                elif op == "complete":
                    (turn, view), = s.live.items()
                    s.db.execute("UPDATE messages SET state='completed',output=? WHERE turn=?", (view["output"], turn))
                    s.live.clear()
                elif op == "dequeue":
                    turn = f"turn-a-{n}"
                    s.db.execute("UPDATE messages SET state='running' WHERE turn=?", (turn,))
                    s.live[turn] = dict(output="开始核对下一轮", activity="核对中")
                elif op == "delta":
                    s.live[f"turn-a-{n}"]["output"] += "，新增两笔"
                elif op in ("finish", "finish_burst"):
                    s.live.clear()
                    s.db.execute("UPDATE messages SET state='completed',output='结算已核定' WHERE state='running'")
                    if op == "finish_burst":
                        insert(s, n+1, n+112)
                else:
                    self.assertIn(op, ("1", "3", "99", "100", "112", "137"))
                    insert(s, n+1, n+int(op))
                    s.db.execute("UPDATE messages SET body='新增蓝桥记录' WHERE id=?", (f"a-{n+int(op)}",))
            return {}

        s.action = send
        threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(http.shutdown)
        return http

    def browser(self, size, scenario="search"):
        http = self.serve()
        subprocess.run(["node", Path(__file__).with_suffix(".cjs"), f"http://127.0.0.1:{http.server_port}", size, scenario],
                       env=dict(os.environ, TAB_KEY=http.access, TOTAL=str(TOTAL), SPECIAL=SPECIAL), check=True, timeout=100)

    def test_stream_desktop(self):
        self.browser("desktop", "stream")

    def test_stream_narrow(self):
        self.browser("narrow", "stream")

    def test_desktop(self):
        self.browser("desktop")

    def test_narrow(self):
        self.browser("narrow")

    def test_native_input_record_browser(self):
        with self.space.db:
            self.space.db.execute(
                "INSERT INTO native_inputs(id,message_id,item_id,body,ts,primary_input) VALUES(?,?,?,?,?,0)",
                ("input-browser", "a-19", "native-item", "原生追加词", STAMP + 1),
            )
        self.browser("desktop", "native")


if __name__ == "__main__":
    unittest.main(verbosity=2)
