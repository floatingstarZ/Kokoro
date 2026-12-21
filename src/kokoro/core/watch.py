"""Small, opt-in previews for the Web side-by-side view."""

from kokoro.errors import RequestError


def add_watch(space, result, data):
    """Read selected agents under the same lock as the surrounding state snapshot."""
    if "watch" not in data:
        return
    ids = data["watch"]
    if not isinstance(ids, list) or len(ids) > 4 or not all(isinstance(s, str) and s for s in ids):
        raise RequestError("请选择最多 4 个会话")
    cards = result["watch"] = {}
    if not ids:
        return
    # Prefer the running turn even if more messages have been queued behind it.
    for agent in result["agents"]:
        sid = agent["sid"]
        if sid not in ids:
            continue
        row = space.one("""
            SELECT state, sender, ts, turn, timer_id, reply_to,
                   substr(body,1,161) body, substr(output,-481) output
            FROM messages WHERE id=coalesce(?, (
                SELECT id FROM messages INDEXED BY by_name WHERE name=? ORDER BY rowid DESC LIMIT 1
            )) AND name=? AND (target_sid IS NULL OR target_sid=?)
        """, agent["active_id"], agent["name"], agent["name"], sid)
        if row is None:
            cards[sid] = None
            continue
        card = cards[sid] = dict(row)
        live = space.live.get(card.pop("turn"), {})
        if len(card["body"] or "") > 160:
            card["body"] = card["body"][:160] + "…"
        output = live.get("output", card["output"] or "")
        card["output"] = "…" + output[-480:] if len(output) > 480 else output
        card["activity"] = live.get("activity", "")[:100]
