"""Read-only projection of Codex v2 item/completed notifications already delivered to Space."""

import re
from collections import OrderedDict, defaultdict
from hashlib import sha256
from itertools import groupby
from typing import NamedTuple

MAX_TURNS, MAX_EVENTS, MAX_NODES = 64, 128, 24
STATUS = {
    "pendingInit": "pending",
    "running": "running",
    "interrupted": "interrupted",
    "completed": "completed",
    "errored": "failed",
    "shutdown": "closed",
    "notFound": "unknown",
}
ACTIVITY = {
    "started": "running",
    "completed": "completed",
    "interrupted": "interrupted",
    "interacted": "unknown",
}


def token(value):
    return sha256(value.encode("utf-8", "replace")).hexdigest()[:16]


class Fact(NamedTuple):
    at: int
    child: str
    state: str
    spawn: bool
    path: str = ""
    parent: str = ""


def project(item, thread, at):
    if not isinstance(item.get("id"), str) or not item["id"]:
        return
    if item["type"] == "subAgentActivity":
        path, kind = item.get("agentPath"), item.get("kind")
        if not (
            isinstance(path, str)
            and len(path) <= 512
            and re.fullmatch(r"/root(?:/[a-zA-Z0-9_-]+){1,8}", path)
            and isinstance(kind, str)
            and kind in ACTIVITY
        ):
            return
        parent = path.rsplit("/", 1)[0]
        yield Fact(
            at,
            item.get("agentThreadId"),
            ACTIVITY[kind],
            kind == "started",
            token(path),
            token(parent) if parent != "/root" else "",
        )
    elif item["type"] == "collabAgentToolCall" and item.get("senderThreadId") == thread:
        receivers, states = item.get("receiverThreadIds"), item.get("agentsStates")
        if not isinstance(receivers, list) or not isinstance(states, dict):
            return
        if item.get("tool") not in (
            "spawnAgent",
            "sendInput",
            "resumeAgent",
            "wait",
            "closeAgent",
            "sendMessage",
            "followupTask",
            "interruptAgent",
            "listAgents",
        ):
            return
        spawn = item.get("tool") == "spawnAgent"
        if spawn and (item.get("status") != "completed" or len(receivers) != 1):
            return
        for child in receivers[:MAX_NODES]:
            if not isinstance(child, str):
                continue
            evidence = states.get(child)
            if not spawn and not isinstance(evidence, dict):
                continue  # In particular, a successful wait with no states proves nothing.
            state = evidence.get("status") if isinstance(evidence, dict) else None
            yield Fact(
                at, child, STATUS.get(state, "unknown") if isinstance(state, str) else "unknown", spawn
            )


class NativeStars:
    def __init__(self):
        self.turns = OrderedDict()

    def observe(self, space, params):
        item = params["item"]
        thread, turn, at = params.get("threadId"), params.get("turnId"), params.get("completedAtMs")
        if (
            not isinstance(thread, str)
            or not isinstance(turn, str)
            or type(at) is not int
            or not 0 < at < 10**14
        ):
            return
        row = space.one(
            """SELECT a.sid FROM agents a JOIN messages m ON a.name=m.name
                           WHERE a.thread=? AND a.closed_at IS NULL AND m.turn=?""",
            thread,
            turn,
        )
        if not row:
            return
        key = (row["sid"], thread, turn)
        for fact in project(item, thread, at):
            if (
                not isinstance(fact.child, str)
                or fact.child == thread
                or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", fact.child)
            ):
                continue
            facts = self.turns.setdefault(key, set())
            self.turns.move_to_end(key)
            if len(self.turns) > MAX_TURNS:
                self.turns.popitem(last=False)
            if len(facts) <= MAX_EVENTS:
                facts.add(fact)

    def view(self, space, agent, agents):
        # Resolve the turn locally. Never accept a browser-supplied thread, turn or path.
        row = space.one(
            """SELECT turn,state FROM messages WHERE name=? AND turn IS NOT NULL
                           ORDER BY rowid DESC LIMIT 1""",
            agent["name"],
        )
        sid = agent["sid"]
        result = dict(sid=sid, nodes=[], changes=[], limited=False)
        if not row or agent["state"] == "sending":
            return result
        facts = self.turns.get((sid, agent["thread"], row["turn"]), ())
        reserved = {a["thread"] for a in agents}
        running = row["state"] == "running"
        return dict(result, running=running, **tree(facts, reserved, running))


def tree(facts, reserved, running):
    overflow = len(facts) > MAX_EVENTS
    limited = overflow
    history = defaultdict(list)
    paths, parents = defaultdict(set), defaultdict(set)
    for fact in sorted(facts):
        child = fact.child
        if child in reserved:
            continue
        history[child].append(fact)
        if fact.spawn:
            parents[child].add(fact.parent)
            if fact.path:
                paths[fact.path].add(child)

    # Resolve canonical paths only from explicit births in this turn. Drop orphans and cycles.
    nodes, changes, visible = [], [], set()
    for _ in range(8):
        before = len(nodes)
        for child, events in history.items():
            if child in visible or len(parents[child]) != 1:
                continue
            births = {e.path for e in events if e.spawn and e.path}
            if len(births) > 1:
                continue
            path = next(iter(parents[child]))
            if path and (len(paths[path]) != 1 or not paths[path] <= visible):
                continue
            if len(nodes) >= MAX_NODES:
                limited = True
                break
            parent = token(next(iter(paths[path]))) if path else ""
            visible.add(child)
            first = next(e.at for e in events if e.spawn)
            state = None
            matched = (e for e in events if not e.path or e.path in births)
            for at, group in groupby(matched, key=lambda e: e.at):
                same_time = list(group)
                if at < first:
                    continue
                # A status update outranks the birth snapshot. Don't break ties by arrival order.
                updates = {e.state for e in same_time if not e.spawn}
                if not updates and state not in (None, "unknown", "pending"):
                    continue
                evidence = updates or {e.state for e in same_time}
                if evidence == {"pending", "running"} and not updates:
                    evidence = {"running"}
                current = next(iter(evidence)) if len(evidence) == 1 else "unknown"
                if current != state:
                    state = current
                    changes.append(dict(id=token(child), at=at, state=state))
            if overflow or (not running and state in ("running", "pending")):
                state = "unknown"
            nodes.append(dict(id=token(child), parent=parent, state=state))
        if len(nodes) == before:
            break
    return dict(
        nodes=nodes,
        changes=sorted(changes, key=lambda e: e["at"], reverse=True)[:12],
        limited=limited or len(visible) < sum(bool(p) for p in parents.values()),
    )
