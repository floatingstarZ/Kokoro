"""Owner-only, on-demand view of a memory sidecar. Never attach it as a session."""

import json
import re
import sqlite3
import time
from contextlib import closing

from kokoro.core.archive import Rollout
from kokoro.core.long_memory import HOOK_SECONDS, graph_path
from kokoro.errors import RequestError
from kokoro.memory import hindsight, library, workspace
from kokoro.memory.native import TTL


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


def sample(db, event):
    row = db.execute(
        """SELECT status,engine,fast_ms,review_ms,error,version,created
                       FROM luna_sample WHERE event=?""",
        (event,),
    ).fetchone()
    if not row:
        return None
    info = dict(row)
    if info["status"] in ("ready", "pending") and time.time() - info["created"] > TTL:
        info["status"] = "expired"
    packets = []
    for rev, data, trace, offered in db.execute(
        "SELECT revision,packet,trace,offered FROM luna_packet WHERE event=? ORDER BY revision", (event,)
    ):
        sources = json.loads(trace)
        reviews = {}
        for slot, rating, note, phase in db.execute(
            "SELECT slot,rating,note,phase FROM luna_review WHERE event=? AND revision=? ORDER BY id",
            (event, rev),
        ):
            prev = reviews.get(slot, {})
            reviews[slot] = dict(rating=rating or prev.get("rating"), note=note, phase=phase)
        items = [
            dict(slot=k, **v, **sources[k], review=reviews.get(k))
            for k, v in json.loads(data)["candidates"].items()
        ]
        packets.append(dict(revision=rev, offered=offered is not None, items=items))
    hints = db.execute("SELECT value FROM meta WHERE key=?", (f"library:{event}",)).fetchone()
    if hints:
        info["library"] = json.loads(hints[0])
    info.update(packets=packets, hits=[])
    return info


def catalogue_counts():
    """Match the two sources read by library.lookup. Count paper files, not chunks."""
    root = library.PROJECT / "research/memory"
    journal = root / "Notes/ToolMemory/decisions.jsonl"
    cache = root / "Tools/artifacts/memory.sqlite"
    result = {"journal": None, "papers": None, "repos": None, "code": None}
    if journal.resolve() == journal and journal.is_file():
        try:
            rows = library.journal(journal.read_text().splitlines())
            result["journal"] = sum(not retired for _, retired in rows)
        except (ValueError, OSError, TypeError, KeyError):
            pass
    if cache.resolve() == cache and cache.is_file():
        try:
            with closing(sqlite3.connect(cache.as_uri() + "?mode=ro", uri=True, timeout=0.05)) as db:
                papers, repos, code = db.execute("""
                    SELECT count(DISTINCT CASE WHEN kind='paper' THEN ref END),
                           count(DISTINCT CASE WHEN kind='repo' THEN label END),
                           count(CASE WHEN kind IN ('symbol','code') THEN 1 END) FROM docs
                """).fetchone()
                result.update(papers=papers, repos=repos, code=code)
        except sqlite3.Error:
            pass
    return result


def inventory(db, folder, mode):
    sources = dict(db.execute("SELECT source,count(*) FROM node WHERE kind='E' GROUP BY source"))
    inputs = sum(sources.get(k, 0) for k in ("当前输入", "原生补录", "历史用户"))
    answers = sum(sources.get(k, 0) for k in ("本体终答", "历史答复"))
    result = {"inputs": inputs, "answers": answers, "retired": 0, "catalogue": None}
    allow = True
    if mode == "workspace":
        _, program = workspace.release(db)
        result.update(pool=workspace.pool_mode(program), adviser=program["adviser"], sources=program["sources"])
        allow = program["sources"] == "all"
    config = library.profile(folder)
    if config:
        ids = [int(k) for k in config["retired"] if isinstance(k, str) and re.fullmatch("[0-9]{1,18}", k)]
        result["retired"] = len(ids) - len(library.active_ids(db, config, ids))
        result["catalogue"] = {"automatic": allow, **catalogue_counts()}
    return result


def snapshot(space, sid):
    if not isinstance(sid, str) or not re.fullmatch("[0-9a-f]{32}", sid):
        raise RequestError("请选择记忆助手所属的 KoKoRo")
    with space.lock:
        owner = space.by_sid(sid)
        can_switch = not (space.scope or owner["profile"] or owner["closed_at"] or owner["owner_sid"])
        if not owner["memory"]:
            raise RequestError("此会话没有记忆助手")
    graph = graph_path(space, sid) / "graph.db"
    if graph.is_symlink() or graph.parent.is_symlink():
        raise RequestError("请检查记忆库路径")
    enabled = hindsight.binding(graph.parent) is not None
    engine = None
    if enabled:
        engine = hindsight.request(graph.parent, "status", timeout=.4) or {"offline": True}
    try:
        with closing(sqlite3.connect(graph.as_uri() + "?mode=ro", uri=True, timeout=0.3)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            mode = workspace.meta(db, "luna_mode", "classic")
            version = workspace.meta(db, "luna_release")
            meta = dict(
                db.execute("SELECT key,value FROM meta WHERE key IN ('last','luna','luna_v2','current')")
            )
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
            if mode == "workspace":
                _, usage = native_history(space.home.parent / "luna" / sid, meta.get("luna_v2"), {})
            for i, event in events.items():
                counts_row = db.execute("SELECT value FROM meta WHERE key=?", (f"reads:{i}",)).fetchone()
                if counts_row:
                    event["reads"] = json.loads(counts_row[0])
                if version and (details := sample(db, i)):
                    event.update(details)
                    continue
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
                if info.get("hindsight"):
                    event["hindsight"] = info["hindsight"]
                if info.get("library"):
                    event["library"] = info["library"]
                event.update(status=info["status"], ms=info.get("ms"), hits=hits)
            return dict(
                counts=counts,
                inventory=inventory(db, graph.parent, mode),
                events=list(events.values()),
                usage=usage,
                mode=mode,
                version=version,
                can_switch=can_switch and not enabled,
                hindsight=engine,
            )
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError) as exc:
        raise RequestError("记忆记录暂不可用，请稍后刷新") from exc
