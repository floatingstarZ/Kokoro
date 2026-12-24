"""Owner-only, on-demand view of a memory sidecar. Never attach it as a session."""

import json
import re
import sqlite3
from contextlib import closing

from kokoro.core.archive import Rollout
from kokoro.core.long_memory import HOOK_SECONDS, graph_path
from kokoro.errors import RequestError


def native_history(home, tid, events):
    """Recover older selections and usage from the linked Luna thread only."""
    if not tid or not re.fullmatch(r"[0-9a-f-]{36}", tid):
        return {}, {}
    log = Rollout()
    selections = {}
    try:
        path = next(home.glob(f"sessions/*/*/*/rollout-*-{tid}.jsonl"))
        if not path.resolve().is_relative_to(home.resolve()) or path.stat().st_size > 16 * 1024 * 1024:
            return {}, {}
        log.read(path, tid)
        for row in log.rows():
            if row["status"] != "completed":
                continue
            # Match the original input too: a candidate can itself quote a prompt.
            for key in re.findall(r"\n当前刺激 #(\d{1,16})：\n", row["user"]):
                event = events.get(int(key))
                if event and row["user"].rstrip().endswith(f"\n当前刺激 #{key}：\n{event['body']}".rstrip()):
                    answer = json.loads(row["assistant"] or "{}")
                    if isinstance(answer, dict) and isinstance(answer.get("ids"), list):
                        selections[int(key)] = dict(status="ok", ids=answer["ids"])
                    break
    except (StopIteration, OSError, RequestError, ValueError, TypeError, KeyError):
        return {}, {}
    return selections, {k: log.stats[k] for k in ("model", "usage_groups", "usage") if k in log.stats}


def snapshot(space, sid):
    if not isinstance(sid, str) or not re.fullmatch("[0-9a-f]{32}", sid):
        raise RequestError("请选择记忆助手所属的 KoKoRo")
    with space.lock:
        if not space.by_sid(sid)["memory"]:
            raise RequestError("此会话没有记忆助手")
    graph = graph_path(space, sid) / "graph.db"
    if graph.is_symlink() or graph.parent.is_symlink():
        raise RequestError("请检查记忆库路径")
    try:
        with closing(sqlite3.connect(graph.as_uri() + "?mode=ro", uri=True, timeout=0.3)) as db:
            db.row_factory = sqlite3.Row
            meta = dict(db.execute("SELECT key,value FROM meta WHERE key IN ('last','luna','current')"))
            counts = dict(db.execute("SELECT kind,count(*) FROM node GROUP BY kind"))
            events = {
                r["id"]: dict(r)
                for r in db.execute("""
                SELECT id,substr(body,1,2500) body,length(body)>2500 clipped,unixepoch(at) ts,
                    unixepoch()-unixepoch(at) age FROM node
                WHERE source='当前输入' ORDER BY id DESC LIMIT 20""")
            }
            last = json.loads(meta.get("last", "{}"))
            selections, usage = native_history(space.home.parent / "luna" / sid, meta.get("luna"), events)
            for i, event in events.items():
                row = db.execute("SELECT value FROM meta WHERE key=?", (f"recall:{i}",)).fetchone()
                info = json.loads(row[0]) if row else selections.get(i)
                if i == last.get("event"):
                    info = last
                if not info:
                    active = str(i) == meta.get("current") and 0 <= event["age"] < HOOK_SECONDS
                    event.update(status="running" if active else "unknown", hits=[])
                    continue
                ids = list(dict.fromkeys(v for v in info["ids"] if type(v) is int and 0 < v < i))[:4]
                hits = [
                    dict(r)
                    for k in ids
                    for r in db.execute(
                        "SELECT id,kind,source,substr(body,1,600) body,length(body)>600 clipped FROM node WHERE id=?",
                        (k,),
                    )
                ]
                event.update(status=info["status"], ms=info.get("ms"), hits=hits)
            return dict(counts=counts, events=list(events.values()), usage=usage)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError) as exc:
        raise RequestError("记忆记录暂不可用，请稍后刷新") from exc
