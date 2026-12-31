"""Candidate-level reviews. The protocol never accepts a SID, SQL, path or evidence ID."""

import json

from .workspace import active, meta

RATINGS = ("helpful", "neutral", "harmful", "unknown")
ENTRY = dict(
    type="object",
    additionalProperties=False,
    properties=dict(rating=dict(type="string", enum=list(RATINGS)), note=dict(type="string", maxLength=200)),
)
SLOTS = dict(type="object", additionalProperties=False, properties={slot: ENTRY for slot in "ABC"})
FIELDS = dict(
    sample=dict(type="integer", minimum=1),
    revision=dict(type="integer", enum=[0, 1]),
    feedback=SLOTS,
    followup=SLOTS,
)


def check(message, slots, initial):
    phase = "followup" if "followup" in message else "feedback"
    if set(message) != {"sample", "revision", phase} or initial != (phase == "followup"):
        raise ValueError("expected feedback, then followup")
    reviews = message[phase]
    if (
        not isinstance(reviews, dict)
        or not reviews
        or set(reviews) - set(slots)
        or (not initial and set(reviews) != set(slots))
    ):
        raise ValueError("initial review must cover all offered slots")
    for x in reviews.values():
        if not isinstance(x, dict) or set(x) - {"rating", "note"}:
            raise ValueError("invalid slot review")
        rating = x.get("rating")
        if (not initial or "rating" in x) and rating not in RATINGS:
            raise ValueError("invalid rating")
        note = x.get("note", "")
        if (
            not isinstance(note, str)
            or len(note) > 200
            or ((initial or rating == "harmful") and not note.strip())
        ):
            raise ValueError("explain negative and revised ratings")
    return phase, reviews


def save(db, message):
    sample = message.get("sample")
    rev = message.get("revision")
    if type(sample) != int or not 0 < sample < 2**63 or type(rev) != int or rev not in (0, 1):
        raise ValueError("invalid sample")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not active(db) or int(meta(db, "current", "0")) < sample:
            raise ValueError("only on private input")
        match = db.execute(
            "SELECT packet FROM luna_packet WHERE event=? AND revision=? AND offered IS NOT NULL",
            (sample, rev),
        ).fetchone()
        if not match:
            raise ValueError("no such delivery")
        initial = db.execute(
            "SELECT 1 FROM luna_review WHERE event=? AND revision=? LIMIT 1", (sample, rev)
        ).fetchone()
        phase, reviews = check(message, json.loads(match[0])["candidates"], bool(initial))
        db.executemany(
            "INSERT INTO luna_review(event,revision,phase,slot,rating,note) VALUES(?,?,?,?,?,?)",
            [(sample, rev, phase, k, x.get("rating"), x.get("note", "")) for k, x in reviews.items()],
        )
    return f"已记录 {sample}.{rev} {phase}，仅供 Luna 评估"


def signals(db, query, before):
    """Reuse only the latest known per-source rating for this exact request.
    Mixed evidence slots are reviewed together but never split into guessed labels.
    """
    result = {}
    rows = db.execute(
        """SELECT r.slot,r.rating,p.trace FROM luna_review r
        JOIN luna_packet p ON p.event=r.event AND p.revision=r.revision
        JOIN node n ON n.id=r.event
        WHERE n.body=? AND r.event<? AND r.rating IS NOT NULL
        ORDER BY r.id""",
        (query, before),
    )
    for slot, rating, trace in rows:
        keys = json.loads(trace)[slot]["ids"]
        if len(keys) == 1:
            result[keys[0]] = {"helpful": 1, "harmful": -1}.get(rating, 0)
    return result


def pending(db, event):
    """Only acknowledge notes shown to a successful model call. Never use them as evidence."""
    after = int(meta(db, "luna_reviews", "0"))
    rows = db.execute(
        """SELECT r.id,r.slot,r.rating,r.note,p.packet FROM luna_review r
        JOIN luna_packet p ON p.event=r.event AND p.revision=r.revision
        WHERE r.id>? AND r.event<=? ORDER BY r.id LIMIT 9""",
        (after, event),
    ).fetchall()
    notes = [
        dict(rating=rating, note=note, text=json.loads(packet)["candidates"][slot]["text"][:180])
        for _, slot, rating, note, packet in rows
    ]
    last = int(meta(db, "feedback_ack", "0"))
    free = db.execute(
        "SELECT id,body FROM node WHERE kind='F' AND id>? AND id<? ORDER BY id LIMIT 4", (last, event)
    ).fetchall()
    notes.extend(dict(note=text[:800]) for _, text in free)
    return notes, dict(
        luna_reviews=rows[-1][0] if rows else after, feedback_ack=free[-1][0] if free else last
    )
