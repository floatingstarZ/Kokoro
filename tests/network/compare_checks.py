"""Isolated Web + Chromium checks. Run from the repo root with nightly/.venv/bin/python."""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from uuid import uuid4

from kokoro.core.space import Space
from kokoro.runtime import public_dir
from kokoro.web.server import Handler, SystemStats, WebServer


def seed(work):
    def session(name, turns, parent=None):
        tid, sid = str(uuid4()), uuid4().hex
        path = public_dir(work) / "agents" / name
        path.mkdir(parents=True)
        log = path / f"rollout-2026-12-17T00-00-00-{tid}.jsonl"
        meta = dict(id=tid)
        manifest = dict(version=1, name=name, sid=sid, thread_id=tid, session=log.name)
        if parent:
            manifest["parent_sid"], meta["history_base"] = parent
        (path / "manifest.json").write_text(json.dumps(manifest))
        points = []
        with log.open("wb") as f:
            def emit(kind, **payload):
                f.write((json.dumps(dict(type=kind, payload=payload)) + "\n").encode())

            emit("session_meta", **meta)
            for turn, question, answer in turns:
                emit("event_msg", type="task_started", turn_id=turn)
                emit("event_msg", type="user_message", message=question)
                emit("event_msg", type="agent_message", phase="commentary", message="不可选的中间消息")
                emit("event_msg", type="task_complete", turn_id=turn, last_agent_message=answer)
                points.append((sid, dict(thread_id=tid, end_byte_offset=f.tell())))
        return points

    root = session("原案", [(f"base-{i}", "共同问题", "共同答复") for i in range(101)] + [
        ("launch-1", "何时发布？", "本周只开放内测，收集三天反馈。"),
        ("launch-2", "如何回退？", "保留旧入口。"),
    ])
    session("小步试点", [("pilot-01", "何时发布？", "先邀请 20 位用户试用，再按反馈扩大范围。")], root[100])
    session("分批开放", [("batch-02", "如何回退？", "保留旧入口。")], root[101])
    session("空分支", [], root[100])
    session("长文本", [("long-003", "x" * 9000, "<b>正文</b>" + "y" * 51000 + "尾部")], root[100])
    base = session("旧方案", [("old-base", "共同问题", "共同答复")])
    middle = session("过渡版", [("old-mid", "中间提问", "中间答复")], base[0])
    session("修订版", [("old-tip", "最后提问", "最后答复")], middle[0])
    session("相同提问", [("unrelated", "共同问题", "共同答复")])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, WebServer(("127.0.0.1", 0), Handler) as http:
        work = Path(tmp).resolve()
        os.environ.update(KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work / "empty"),
                          KOKORO_CODEX=str(work / "disabled"))
        seed(work)
        s = http.space = Space(work, http.server_port)
        mid = s.agent("过渡版")["sid"]
        s.action(dict(action="close", sid=mid))
        s.action(dict(action="delete", name="过渡版", sid=mid))
        s.action(dict(action="close", sid=s.agent("原案")["sid"]))
        http.stats = SystemStats(work)
        http.stopping = threading.Event()
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            env = dict(os.environ, TEST_PORT=str(http.server_port), TEST_KEY=http.access, TEST_CWD=str(work),
                       TEST_ROOT=s.agent("原案")["sid"])
            subprocess.run(["node", "--test", Path(__file__).with_suffix(".cjs")], cwd=Path.cwd(),
                           env=env, check=True, timeout=90)
            assert not s.terminals and not s.client
        finally:
            http.shutdown()
            http.terminal.shutdown()
            s.close()
