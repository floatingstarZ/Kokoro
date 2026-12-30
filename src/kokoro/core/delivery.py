"""Deliver queued work and record native turn events, including uncertain delivery."""

import json
import sqlite3
import time
import traceback

from kokoro.core import chat, chat_activity, decision, experiment, heartbeat, long_memory, patrol, profiles, subscriptions
from kokoro.core.progress import step_label
from kokoro.errors import RequestError
from kokoro.infra.app_server import AppServerRpcError
from kokoro.runtime import uid


def timers(space):
    now = time.time()
    for watcher in space.rows("SELECT * FROM agents WHERE patrol_due<=?", now):
        patrol.check(space, watcher, now)
    with space.db:
        for t in space.rows(
            "SELECT t.* FROM timers t JOIN agents a ON a.name=t.name WHERE a.closed_at IS NULL AND remaining>0 AND t.id IN (SELECT id FROM definitions WHERE enabled=1) AND due<=?",
            now,
        ):
            if space.one("SELECT 1 FROM messages WHERE timer_id=? AND state='queued'", t["id"]):
                continue
            mid = uid()
            space.enqueue(mid, t["name"], t["sender"], t["body"], t["id"], 1)
            space.triggers.record(t["id"], t["name"], mid)
            seconds = t["seconds"]
            due = t["due"] + seconds * (1 + int((now - t["due"]) // seconds))
            space.db.execute("UPDATE timers SET due=?,remaining=remaining-1 WHERE id=?", (due, t["id"]))
        heartbeat.tick(space, now)


def worker_alert(space, row):
    """Once per failed delegated task. Never impersonate a successful return or retry it."""
    if not row["return_result"] or row["rework"]:
        return
    owner = space.one("""
        SELECT a.name,a.goal,w.name worker FROM agents a JOIN agents w ON w.owner_sid=a.sid
        WHERE a.sid=? AND w.sid=? AND a.closed_at IS NULL AND w.closed_at IS NULL
          AND NOT EXISTS(SELECT 1 FROM messages WHERE reply_to=? OR id=?)
        """, row["sender_sid"], row["target_sid"], row["id"], "worker-alert-" + row["id"])
    if not owner:
        return
    if owner["goal"]:
        goal = json.loads(owner["goal"])
        if goal["paused"] or len(goal["accepted"]) >= goal["count"]:
            return
    space.enqueue("worker-alert-" + row["id"], owner["name"], owner["worker"],
                  f"【委托失败】请用 status {row['id']} 核对，未自动重试。", None, row["depth"] + 1)


def dispatch(space, m):
    state, turn, error = "failed", None, ""
    try:
        tid = space.load(m["name"])
        agent = space.agent(m["name"])
        client = space.connection(agent)
        if agent["profile"]:
            experiment.record(space, m, client)
        text = chat.delivery_text(space, m)
        if (m["sender"] != "user" and profiles.peer_envelope(agent)
                and not m["id"].startswith("chat-") and not (m["timer_id"] or "").startswith("heartbeat-")):
            text = f"[KoKoRo peer: {m['sender']}]\n{text}"
            if m["return_result"]:
                text = "[KoKoRo 会将本轮最终答复回传给委托方，无需调用 reply]\n" + text
        goal = agent["goal"]
        if goal and m["body"] != decision.NAMING and not m["id"].startswith(chat_activity.PREFIX):
            text += "\n\n" + decision.guidance(json.loads(goal))
        if m["rework"] and not m["return_result"]:
            text = f"[KoKoRo 返工 id={m['rework']} decision={m['id']}，用 rework-status 查看额度]\n" + text
        with space.db:
            space.db.execute("UPDATE messages SET state='sending' WHERE id=?", (m["id"],))
            if m["id"].startswith(chat_activity.PREFIX):
                chat_activity.sending(space, m["id"])
        state = "unknown"
        if m["timer_id"] == "native-compact":
            # The RPC has no turn ID. Bind its subsequent turn/started event below.
            with space.db:
                space.db.execute("UPDATE messages SET started=? WHERE id=?", (time.time(), m["id"]))
            client.request("thread/compact/start", {"threadId": tid})
            return
        params = dict(threadId=tid, input=[dict(type="text", text=text)])
        if agent["profile"]:
            params.update(experiment.turn_options(profiles.config(agent)))
        elif agent["memory"]:
            params["effort"] = json.loads(agent["memory"])["effort"]
        elif agent["worker_model"]:
            params.update(model=agent["worker_model"], effort=agent["worker_effort"])
        reply = client.request("turn/start", params)
        turn = reply["turn"]["id"]
        state = "running"
    except AppServerRpcError as exc:
        if state == "unknown":
            space.loaded.discard(tid)
        state, error = "failed", str(exc)
    except RequestError as exc:
        error = str(exc)
    except Exception as exc:
        # A failed turn/start response is not proof that Codex rejected the turn.
        traceback.print_exc()
        error = f"{type(exc).__name__}: {exc}"
    with space.db:
        space.db.execute(
            "UPDATE messages SET state=?,turn=?,output=? WHERE id=?", (state, turn, error, m["id"])
        )
        if state == "failed":
            worker_alert(space, m)
            if not m["timer_id"] and not m["id"].startswith(chat_activity.PREFIX):
                subscriptions.agent(space, space.agent(m["name"])["sid"], m["name"], "turn.failed", m["id"])


def server_request(space, event, client):
    method, p, key = event["method"], event["params"], event["id"]
    m = space.one(
        """SELECT m.* FROM messages m JOIN agents a ON a.name=m.name
        WHERE a.thread=? AND m.state='running'""",
        p.get("threadId"),
    )
    if method == "item/tool/call" and p.get("tool") == "kokoro":
        # Codex persists the tool schema on pre-skill threads. Never execute it twice.
        msg = f"Retired. Nothing was sent. Read {space.skills}/kokoro-space/SKILL.md and use its script."
        client.answer(key, dict(success=False, contentItems=[dict(type="inputText", text=msg)]))
    elif m and method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
        name = m["name"]
        if name in space.approvals or p.get("turnId") != m["turn"]:
            client.answer(key, {"decision": "decline"})
            return
        space.approvals[name] = dict(id=key, token=uid(), kind=method, details=p)
    else:
        client._send_raw(dict(id=key, error=dict(code=-32601, message="Unsupported request")))

def handle_event(space, event, client=None):
    client = client or space.client
    if "id" in event:
        server_request(space, event, client)
        return
    method, p = event["method"], event["params"]
    if method == "thread/name/updated":
        space.sessions.native_name(p)
        return
    if method == "serverRequest/resolved":
        for name, approval in list(space.approvals.items()):
            if approval["id"] == p.get("requestId") and space.connection(space.agent(name)) is client:
                del space.approvals[name]
        return
    tid = p.get("turnId") or p.get("turn", {}).get("id")
    if not tid:
        return
    if method == "turn/started":
        with space.db:
            space.db.execute(
                """UPDATE messages SET turn=?,state='running' WHERE timer_id='native-compact' AND state='sending'
                   AND target_sid=(SELECT sid FROM agents WHERE thread=?)
                   AND NOT EXISTS (SELECT 1 FROM messages WHERE turn=?)""", (tid, p["threadId"], tid),
            )
            space.index_native(p["threadId"], tid)
            space.db.execute(
                "UPDATE messages SET started=? WHERE turn=?",
                (p["turn"].get("startedAt") or time.time(), tid),
            )
        current = space.one("SELECT name,sender,id,timer_id FROM messages WHERE turn=?", tid)
        if current:
            space.archive.emit(
                "turn.started",
                current["name"],
                turn_id=tid,
                message_id=current["id"],
                sender=current["sender"],
                trigger=current["timer_id"],
            )
        # A CLI submission may have crossed the close request.
        if space.one("SELECT 1 FROM agents WHERE thread=? AND closed_at IS NOT NULL", p["threadId"]):
            try:
                client.request("turn/interrupt", dict(threadId=p["threadId"], turnId=tid))
            except AppServerRpcError as exc:
                space.warning = f"关闭会话时未能中断任务 · {exc}"
    elif method == "item/started" and p["item"]["type"] == "userMessage":
        space.capture_native_input(p.get("threadId"), tid, p["item"])
    view = space.live.setdefault(tid, dict(output="", activity=""))
    if method == "item/agentMessage/delta":
        view["output"] += p["delta"]
    elif method.startswith("item/"):
        item = p["item"]
        if method == "item/completed" and item["type"] in ("collabAgentToolCall", "subAgentActivity"):
            space.native_stars.observe(space, p)
        if item["type"] == "agentMessage" and method == "item/started" and view["output"]:
            view["output"] += "\n\n"
        if (
            method == "item/completed"
            and item["type"] == "agentMessage"
            and item.get("phase") in (None, "final_answer")
        ):
            view["final"] = item.get("text", "")
        if method == "item/started":
            label = step_label(item["type"], str(item.get("command") or item.get("tool") or ""))
            if label and view.get("steps", [])[-1:] != [label]:
                view["steps"] = [*view.get("steps", []), label][-8:]
        view["activity"] = (
            str(item.get("command") or item.get("tool") or item["type"])[:140]
            if method == "item/started"
            else ""
        )
    elif method == "turn/completed":
        turn = p["turn"]
        text = (
            "\n\n".join(i["text"] for i in turn.get("items", []) if i["type"] == "agentMessage")
            or view["output"]
        )
        if turn.get("error"):
            text += "\n" + turn["error"]["message"]
        space.live.pop(tid, None)
        row = space.one("SELECT * FROM messages WHERE turn=?", tid)
        if row and (row["state"] == "completed" or (row["rework"] and row["state"] != "running")):
            return  # Replayed events cannot replace a recorded answer or decision.
        if row:
            space.approvals.pop(row["name"], None)
            space.archive.emit(
                "turn." + turn["status"],
                row["name"],
                turn_id=tid,
                message_id=row["id"],
                trigger=row["timer_id"],
            )
            if row["depth"] == 0:
                space.triggers.pending.append(("turn." + turn["status"], row["name"], tid))
            space.archive.next_sync = 0
            final = next(
                (i["text"] for i in reversed(turn.get("items", []))
                 if i["type"] == "agentMessage" and i.get("phase") in (None, "final_answer")),
                view.get("final", ""),
            )
            with space.db:
                space.db.execute(
                    "UPDATE messages SET state=?,output=? WHERE turn=?", (turn["status"], text or final, tid)
                )
                if turn["status"] == "completed":
                    space.replies.add(row["id"], time.time(), final)
                    if row["sender"] == "user" and row["timer_id"] is None and row["depth"] == 0:
                        try:
                            agent = space.agent(row["name"])
                            if (agent["memory"] and long_memory.private_input(row["body"])
                                    and not space.one("SELECT 1 FROM chat_mixed WHERE message=?", row["id"])
                                    and not space.one(
                                        "SELECT 1 FROM native_inputs WHERE message_id=? AND primary_input=0",
                                        row["id"],
                                    )):
                                from contextlib import closing
                                from kokoro.codex.memory_io import record_final

                                path = long_memory.graph_path(space, agent["sid"]) / "graph.db"
                                with closing(sqlite3.connect(path, timeout=0)) as memory_db:
                                    record_final(memory_db, tid, final)
                        except Exception:
                            # Memory storage is optional and must not delay task delivery.
                            pass
                    if row["timer_id"] == "patrol:" + str(row["target_sid"]):
                        patrol.report(space, row, final)

                if (
                    row["return_result"]
                    and turn["status"] == "completed"
                    # A late result must never go to a new session with the same name.
                    and space.one("SELECT 1 FROM agents WHERE sid=? AND name=?", row["sender_sid"], row["sender"])
                    and (not row["rework"] or space.one(
                        "SELECT 1 FROM reworks WHERE id=? AND stopped=0", row["rework"]
                    ))
                    and not space.one("SELECT 1 FROM messages WHERE reply_to=?", row["id"])
                ):
                    if final.strip():
                        space.enqueue(
                            uid(),
                            row["sender"],
                            row["name"],
                            final
                            if len(final) <= 50000
                            else final[:49900] + "\n[回信过长，完整内容见来源会话]",
                            None,
                            row["depth"] + 1,
                            row["id"],
                            rework=row["rework"],
                        )

                if turn["status"] == "failed" and row["state"] == "running":
                    worker_alert(space, row)
                if (turn["status"] in ("completed", "failed") and not row["timer_id"]
                        and not row["id"].startswith(chat_activity.PREFIX)):
                    subscriptions.agent(space, space.agent(row["name"])["sid"], row["name"],
                                        "turn." + turn["status"], row["id"])
                if row["retire"] and turn["status"] == "completed" and row["state"] == "running":
                    heartbeat.stop(space, row["target_sid"])
                    space.sessions.finish(row["target_sid"])

            with space.turn_finished:
                space.turn_finished.notify_all()
            if row["state"] == "running" and row["sender"] == "user" and row["depth"] == 1:
                decision.apply_name(space, row, view.get("final", text) if turn["status"] == "completed" else "")
