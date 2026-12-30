"""Incremental Android reads over the same authorized desktop transcript as the Web UI."""

from collections import OrderedDict
import hashlib
import json

from kokoro.core.progress import STEPS, step_label
from kokoro.tui.attach import ApiError
from kokoro.web.phone import HISTORY_PAGE, encode, pick, transcript, visible_agents


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()[:32]


def stamp(item):
    output = item.get("output") or ""
    return [item["record"], digest(item), digest(item.get("body")), len(output), digest(output)]


def change(item, old):
    """Append only on exact prefix matches. Final answers can replace a draft."""
    patch = item.copy()
    if old[2] == digest(item.get("body")) and "body" in item:
        del patch["body"]
        patch["omit_body"] = True
    output = item.get("output")
    if isinstance(output, str) and old[3] and digest(output[:old[3]]) == old[4]:
        del patch["output"]
        patch["append_output"] = output[old[3]:]
    return patch


class PhoneSync:
    def __init__(self, db, api):
        self.db, self.api = db, api
        self.steps = OrderedDict()
        # Only record IDs, lengths and fingerprints survive a restart. Retain a
        # few acknowledgements so losing a response does not advance the phone.
        db.execute("""CREATE TABLE IF NOT EXISTS phone_sync(
            sid TEXT, cursor TEXT, manifest TEXT, PRIMARY KEY(sid,cursor))""")

    def clear(self):
        self.steps.clear()
        self.db.execute("DELETE FROM phone_sync")

    def progress(self, sid, item):
        # Older Web services only expose the current activity. Keep a bounded
        # sample until completion, without saving arguments in the phone DB.
        key = sid, item["record"]
        activity = item.pop("activity", "") or ""
        steps = item.get("steps") or self.steps.get(key, [])
        if activity and not item.get("steps"):
            kind = activity if activity in STEPS or activity in ("agentMessage", "reasoning", "userMessage") else "commandExecution"
            label = step_label(kind, activity)
            if label and steps[-1:] != [label]:
                steps = [*steps, label][-8:]
        if steps:
            item["steps"] = self.steps[key] = steps
            self.steps.move_to_end(key)
            if len(self.steps) > 64:
                self.steps.popitem(last=False)

    def pull(self, request):
        sid = request.get("sid")
        cursor = request.get("cursor") or ""
        if not isinstance(sid, str) or not 0 < len(sid) <= 128 or not isinstance(cursor, str) or len(cursor) > 128:
            raise ValueError("请重新选择会话")
        state = self.api("state", sid=sid, panel="")
        agents = visible_agents(state)
        if not any(a["sid"] == sid and a["name"] == state["selected"] for a in agents):
            raise ValueError("请重新选择会话")
        result = dict(history_sync=1, delta=1)
        if request.get("foreground"):
            view = dict(agents=agents, **pick(state, ["selected", "goal"]))
            version = digest(view)
            if request.get("view_version") != version:
                result.update(view, view_version=version)

        stored = self.db.execute("SELECT manifest FROM phone_sync WHERE sid=? AND cursor=?", (sid, cursor)).fetchone()
        prev = json.loads(stored[0]) if stored else []
        rows = state["messages"]
        # State includes 100 turns. Catch up from the previous anchor if the
        # device missed more than that, not from the head of the conversation.
        recent = transcript(sid, rows, limit=len(rows))["messages"]
        if prev and prev[-1][0] not in {m["record"] for m in recent}:
            try:
                window = self.api("history", sid=sid, around=prev[-1][0], limit=2 * HISTORY_PAGE)
            except ApiError as exc:
                if exc.code != "conflict":
                    raise
                result["reset"] = True
                prev = []
            else:
                rows = window["messages"]
                recent = transcript(sid, rows, limit=len(rows))["messages"]
                result["catch_up"] = bool(window["has_newer"])
        if prev:
            old = {entry[0]: entry for entry in prev}
            # The first common record bounds the part already on this phone.
            first = next((i for i, m in enumerate(recent) if m["record"] in old), None)
            if first is None:
                raise ValueError("找不到消息同步位置")
            current = recent[first:]
        else:
            page = transcript(sid, rows)
            current = page["messages"]
            old = {}
            result.update(full_page=True, has_more=page["has_more"])

        changes, manifest = [], []
        for item in current:
            self.progress(sid, item)
            entry = stamp(item)
            manifest.append(entry)
            prior = old.get(item["record"])
            if not prior:
                changes.append(item)
            elif prior[1] != entry[1]:
                changes.append(change(item, prior))
        # Retain a complete turn at the seam, including native follow-ups.
        start = max(0, len(manifest) - HISTORY_PAGE)
        while start and manifest[start][0].startswith("input:"):
            start -= 1
        manifest = manifest[start:]
        token = digest([sid, manifest])
        if stored and cursor == token and not changes:
            if "agents" not in result:
                return {"unchanged": True}
            return dict(result, messages=None)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO phone_sync VALUES(?,?,?)", (sid, token, json.dumps(manifest)))
            self.db.execute("""DELETE FROM phone_sync WHERE sid=? AND rowid NOT IN
                (SELECT rowid FROM phone_sync WHERE sid=? ORDER BY rowid DESC LIMIT 4)""", (sid, sid))
        return dict(result, cursor=token, base_cursor=cursor, messages=changes)
