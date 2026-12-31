"""Personal, turn-scoped inbox for official Hindsight session thoughts."""

import hashlib
import json
import re
import socket
import sqlite3
import subprocess
import time
from collections import Counter
from contextlib import contextmanager

from . import hindsight as hs
from . import recall_feedback, workspace

STATUS = "hindsight_thoughts"
VERSION = "thoughts-v1"
LEGACY_MODEL = "qwen2.5vl:7b"
MODELS = (LEGACY_MODEL, "qwen3.5:0.8b", "qwen3.5:2b", "qwen3.5:4b")


def local_model():
    path = hs.HOME / "thoughts-model.json"
    if path.is_symlink():
        raise ValueError("unsafe model configuration")
    if not path.exists():
        return LEGACY_MODEL
    spec = json.loads(path.read_text())
    if (not isinstance(spec, dict) or spec.get("space") != (hs.SPACE / "id").read_text().strip()
            or spec.get("model") not in MODELS):
        raise ValueError("invalid Thoughts model selection")
    return spec["model"]


def enabled(folder):
    path = hs.HOME / "thoughts.json"
    try:
        return (
            folder.parent == hs.SPACE / "state/memory"
            and hs.binding(folder) is not None
            and not path.is_symlink()
            and json.loads(path.read_text())
            == dict(space=(hs.SPACE / "id").read_text().strip(), autoInject="thoughts")
        )
    except (OSError, ValueError):
        return False


def signal_worker(message):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(0.08)
        sock.connect(str(hs.HOME / "thoughts.sock"))
        sock.sendall(json.dumps(message).encode() + b"\n")
        return sock.recv(32).decode().strip()


def launch():
    subprocess.Popen(
        [hs.HOME / "env/bin/python", "-I", "-B", hs.PROJECT / "scripts/hindsight/live.py"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=hs.HOME,
        start_new_session=True,
    )


def enqueue(folder, event):
    try:
        return signal_worker([folder.name, event]) == "ok"
    except (ConnectionRefusedError, FileNotFoundError):
        try:
            launch()  # Reconciles the current event when ready.
            return True
        except OSError:
            pass
    except OSError:
        pass
    return False


def current(db, event):
    return (
        workspace.meta(db, "current") == str(event)
        and not db.execute("SELECT 1 FROM node WHERE ref=? AND source='本体终答'", (event,)).fetchone()
    )


def store(db, info):
    raw = json.dumps(info, ensure_ascii=False)
    event = info["event"]
    db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (f"recall:{event}", raw))
    if workspace.meta(db, "current") == str(event):
        db.execute("INSERT OR REPLACE INTO meta VALUES('last',?)", (raw,))


@contextmanager
def edit(db, event):
    with db:
        db.execute("BEGIN IMMEDIATE")
        info = json.loads(workspace.meta(db, f"recall:{event}", "{}"))
        if info.get("status") != STATUS or info.get("event") != event:
            yield None
            return
        yield info["hindsight"]
        store(db, info)


def start(db, folder, event, data):
    from .native import payload

    thread, turn = data.get("session_id") or data.get("thread_id"), data["turn_id"]
    session = hashlib.sha256(json.dumps([thread, turn, event]).encode()).hexdigest()
    packet = dict(
        protocol=VERSION,
        thread=thread,
        turn=turn,
        session="kk-" + session,
        model=local_model(),
        started=time.time(),
        actions=[],
        done=0,
        outcomes={},
        state="queued",
        items=[],
        searches=[],
        reviews=[],
    )
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not current(db, event):
            return
        store(db, dict(event=event, status=STATUS, ids=[], hindsight=packet))
    hs.notify(db)
    if not enqueue(folder, event):
        failure(db, event, "unavailable")
    if workspace.meta(db, recall_feedback.START):
        # Works on already-open Codex threads without the newly registered post-tool hook.
        return payload(
            "UserPromptSubmit",
            f"本轮 Hindsight Thoughts #{event}。仅供参考，按需主动检索。终答前用 "
            f"python3 -B benchmarks/thoughts.py take {event} 查看本轮提醒，随后按提示做本机评价。"
            "不等待后台，不要向用户复述评价。",
        )


def job(db, event):
    with edit(db, event) as p:
        if not p or not current(db, event):
            return
        (text,) = db.execute("SELECT body FROM node WHERE id=? AND source='当前输入'", (event,)).fetchone()
        messages = [dict(role="user", id="input", content=text[:24000])]
        for item in p["actions"]:
            call = dict(id=item["id"], function=dict(name=item["name"], arguments={}))
            messages.append(dict(id=item["id"], role="assistant", tool_calls=[call]))
        batch = messages[p["done"] :]
        if batch:
            p["state"] = "checking"
            return text, batch, p["session"]


def finish(db, event, notes, outcomes, count):
    with edit(db, event) as p:
        if not p:
            return
        p["done"] += count
        p["outcomes"] = outcomes
        p["state"] = "error" if outcomes.get("error") else "checked"
        p["finished"] = time.time()
        for note in notes:
            if any(i["seq"] == note["seq"] for i in p["items"]):
                continue
            source = note.get("source") or {}
            match = re.fullmatch(r"node-(\d+)", source.get("document_id", ""))
            item = dict(
                kind="thought",
                number=note["number"],
                seq=note["seq"],
                text=note["text"],
                ready=time.time(),
                offered=None,
            )
            if match:
                item["source"] = int(match[1])
            p["items"].append(item)


def failure(db, event, error):
    with edit(db, event) as p:
        if p:
            p.update(state="error", error=error)


def collect(db, event, hook=None):
    from .native import payload

    folder = hs.owner(db)
    if not enabled(folder):
        return
    changed = False
    with edit(db, event) as p:
        if not p or not current(db, event):
            return
        if hook is not None:
            if not p["thread"] or hook.get("session_id") != p["thread"] or hook.get("turn_id") != p["turn"]:
                return
            name = hook.get("tool_name")
            uid = hook.get("tool_use_id") or hook.get("tool_call_id")
            if (
                isinstance(name, str)
                and re.fullmatch(r"[\w.-]{1,128}", name)
                and isinstance(uid, str)
                and uid
                and len(p["actions"]) < 100
            ):
                key = hashlib.sha256(uid.encode()).hexdigest()
                if not any(a["id"] == key for a in p["actions"]):
                    p["actions"].append(dict(id=key, name=name))
                    changed = True
        new = [item for item in p["items"] if not item["offered"]]
        for item in new:
            item["offered"] = time.time()
    if changed and not enqueue(folder, event):
        failure(db, event, "unavailable")
    if new:
        body = hs.describe({"items": new})
        return payload("PostToolUse", body) if hook is not None else body


def search(db, event, op, query, timeout):
    start_at = time.monotonic()
    reply = hs.request(hs.owner(db), op, query, timeout=timeout)
    try:
        if not db.in_transaction and enabled(hs.owner(db)):
            with edit(db, event) as p:
                if p:
                    p["searches"].append(
                        dict(
                            op=op,
                            ms=round(1000 * (time.monotonic() - start_at)),
                            state="error"
                            if reply is None
                            else "hit"
                            if reply.get("items") or reply.get("text")
                            else "empty",
                        )
                    )
    except (sqlite3.Error, ValueError):
        pass
    return reply


def review(db, event, ratings, need, note, revision=0):
    """One append-only review of the notes actually offered before this decision."""
    with edit(db, event) as p:
        if (
            not p
            or event < int(workspace.meta(db, recall_feedback.START, "0"))
            or not workspace.meta(db, recall_feedback.START)
            or not workspace.meta(db, "current")
        ):
            raise ValueError("private study required")
        visible = [item["seq"] for item in p["items"] if item["offered"]]
        if (
            (visible and (len(ratings) != len(visible) or set(ratings) - recall_feedback.LABELS.keys()))
            or (not visible and ratings != "-")
            or need not in ("enough", "missing", "unknown")
            or not 0 < len(note.strip()) <= 300
        ):
            raise ValueError("check visible ratings, need and note")
        reviews = p["reviews"]
        fields = dict(ratings=ratings, need=need, note=note.strip(), visible=visible)
        if 0 <= revision < len(reviews) and all(reviews[revision][k] == v for k, v in fields.items()):
            return
        if revision != len(reviews):
            raise ValueError(f"expected revision {len(reviews)}")
        reviews.append(dict(**fields, revision=revision + 1, at=time.time(), state=p["state"]))


def rows(db):
    for event, at, raw, reads, final in db.execute("""
        SELECT n.id,n.at,m.value,r.value,EXISTS(SELECT 1 FROM node a WHERE a.ref=n.id AND a.source='本体终答')
        FROM node n JOIN meta m ON m.key='recall:'||n.id LEFT JOIN meta r ON r.key='reads:'||n.id
        WHERE n.source='当前输入' ORDER BY n.id"""):
        info = json.loads(raw)
        if info.get("status") != STATUS:
            continue
        p = info["hindsight"]
        if p["protocol"] != VERSION or info["event"] != event:
            raise ValueError("inconsistent thought event")
        closed = bool(final) or not current(db, event)
        offered = [x for x in p["items"] if x["offered"]]
        yield dict(
            event=event,
            at=at,
            closed=closed,
            final=bool(final),
            state=p["state"],
            outcomes=p["outcomes"],
            model=p["model"],
            offered=len(offered),
            late=len(p["items"]) - len(offered) if closed else 0,
            started=p["started"],
            finished=p.get("finished"),
            error=p.get("error"),
            actions=len(p["actions"]),
            notes=p["items"],
            reviews=p["reviews"],
            searches=p["searches"],
            successful_reads=json.loads(reads or "{}"),
        )


def metrics(records):
    reviews = [r["reviews"][-1] for r in records if r["reviews"]]
    delays = sorted(
        round((n["offered"] - r["started"]) * 1000) for r in records for n in r["notes"] if n["offered"]
    )
    return dict(
        protocol=VERSION,
        events=len(records),
        closed=sum(r["closed"] for r in records),
        states=dict(Counter(r["state"] for r in records)),
        outcomes=dict(sum((Counter(r["outcomes"]) for r in records), Counter())),
        offered=sum(r["offered"] for r in records),
        late=sum(r["late"] for r in records),
        offer_p50_ms=delays[(len(delays) - 1) // 2] if delays else None,
        offered_events=sum(bool(r["offered"]) for r in records),
        helpful_events=sum("H" in x["ratings"] for x in reviews),
        pending_reviews=sum(
            not r["reviews"] or len(r["reviews"][-1]["visible"]) != r["offered"] for r in records
        ),
        attempts=dict(Counter(x["op"] + "." + x["state"] for r in records for x in r["searches"])),
        successful_reads=dict(sum((Counter(r["successful_reads"]) for r in records), Counter())),
        reviewed=len(reviews),
        need=dict(Counter(x["need"] for x in reviews)),
        ratings=dict(Counter(c for x in reviews for c in x["ratings"] if c != "-")),
    )
