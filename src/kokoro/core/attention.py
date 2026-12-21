"""Approvals and uncertain deliveries. Validate the same identities on display and action."""

from hashlib import sha256

from kokoro.errors import Conflict


def approval_turns(space, pending=None):
    # The Codex client answers by request id. Ambiguous routes must fail closed.
    requests = space.approvals.values()
    if any(len({r[field] for r in requests}) != len(requests) for field in ("id", "token")):
        raise Conflict("审批请求标识冲突，请重新核实")
    if pending is None:  # A write must check current turns, never the displayed snapshot.
        pending = space.db.execute("SELECT id,name,target_sid,turn,state FROM messages WHERE state='running'")
    return {r["turn"]: r for r in pending if r["state"] == "running"}


def approval_task(agent, approval, running):
    """The request, active turn and stable session must agree at read AND write time."""
    details = approval["details"]
    turn = details.get("turnId")
    task = running.get(turn)
    if (not agent or agent["closed_at"] or not agent["thread"] or not turn or not task or task["name"] != agent["name"]
            or task["target_sid"] not in (None, agent["sid"]) or details.get("threadId") != agent["thread"]):
        raise Conflict("审批与原任务的会话不一致，请重新核实")
    return task


def check_review(agent, row):
    # Native turns predate target_sid. A conflicting stored identity is never valid.
    if not agent or row["target_sid"] not in (None, agent["sid"]):
        raise Conflict("待核对记录与会话不一致，请重新核实")


def annotate(space, state, selected, pending, request):
    """Populate the requested detail without exposing tokens on the global list."""
    try:
        if request.get("attention") is True:
            state["attention"] = _items(space, state, pending, request)
        elif state["approval"]:
            approval_task(selected, state["approval"], approval_turns(space, pending))
    except Conflict as exc:
        state.update(approval=None, attention=None, attention_error=str(exc))


def _items(space, state, pending, request):
    blocked = [row for row in pending if row["state"] == "unknown"]
    if not blocked and not space.approvals:
        return []
    agents = {a["name"]: a for a in state["agents"]}
    items = []
    messages = state["messages"]

    def add(sid, key, approval=None):
        kind = "approval" if approval else "review"
        mid = approval["message_id"] if approval else key
        item = dict(sid=sid, kind=kind, id=key)
        detail = request.get("attention_item") == item
        if approval:
            item["method"] = approval["kind"]
        focus = request.get("approval_key" if approval else "review_id")
        earlier = (key == focus and sid == request.get("sid") and not request.get("reply")
                   and messages is not None and not any(m.get("id") == mid and not m.get("inherited") for m in messages))
        if detail or earlier:
            # Both paths use the verified primary key. Ordinary history stays at 100.
            record = dict(space.one("""SELECT id,name,sender,body,ts,state,timer_id,reply_to,depth,turn,
                                       CASE WHEN state='unknown' THEN output END AS output
                                       FROM messages WHERE id=?""", mid))
            if earlier:
                messages.insert(0, dict(record, earlier=True))
            if detail:
                item["detail"] = dict(record=record)
                if approval:
                    item["detail"]["approval"] = approval
        items.append(item)
        return item

    if space.approvals:
        running = approval_turns(space, pending)
        state["approval"] = None
        for name, approval in space.approvals.items():
            agent = agents.get(name)
            if agent and agent["closed_at"]:
                continue
            task = approval_task(agent, approval, running)
            # Track replacement even within the same turn, without sharing the action token.
            key = sha256(approval["token"].encode()).hexdigest()[:24]
            req = dict(approval, key=key, message_id=task["id"])
            add(agent["sid"], key, req)
            if state["selected"] == name:
                state["approval"] = req
    for row in blocked:
        agent = agents.get(row["name"])
        check_review(agent, row)
        item = add(agent["sid"], row["id"])
        item["ts"] = row["ts"]
        if row["preview"] is not None:
            item["preview"] = row["preview"]
    return items
