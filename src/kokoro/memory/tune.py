"""On-demand policy suggestions and descriptive replay. Never changes a release."""

import json
import os
import signal
import tempfile
from itertools import combinations

from . import workspace as ws

ROLE = """You maintain a private memory ranking policy. No tools or code execution.
Consider the small sample of Main's ratings. Suggest conservative arithmetic expressions
for rank and confidence using only base (rank prior), feedback (-1,0,1 from earlier ratings)
and user (1 if user-authored else 0), decimal coefficients, + - * and parentheses.
Preserve the prior when labels do not justify a change. Never infer ratings for unshown items.
Return both expressions and a short Chinese explanation under 250 characters."""
SCHEMA = dict(
    type="object",
    additionalProperties=False,
    required=["rank", "confidence", "why"],
    properties={k: dict(type="string") for k in ("rank", "confidence", "why")},
)


def observed(db):
    """Use the latest explicit rating per locally offered, single-source slot.
    Features are frozen at serving time. A future follow-up cannot become a feature.
    """
    rows = db.execute("""SELECT p.event,p.trace,r.slot,r.rating
        FROM luna_review r JOIN luna_packet p ON p.event=r.event AND p.revision=r.revision
        WHERE r.revision=0 AND p.offered IS NOT NULL AND r.rating IS NOT NULL
        AND r.id=(SELECT max(u.id) FROM luna_review u WHERE u.event=r.event AND u.revision=0
                  AND u.slot=r.slot AND u.rating IS NOT NULL)
        ORDER BY p.event DESC,r.slot LIMIT 150""")
    cases = {}
    for event, trace, slot, rating in rows:
        item = json.loads(trace)[slot]
        if "rank_inputs" in item and rating != "unknown":
            cases.setdefault(event, []).append(dict(features=item["rank_inputs"], rating=rating))
    return list(cases.values())


def replay(cases, program):
    ws.verify(program)
    grades = {"helpful": 1, "neutral": 0, "harmful": -1}
    wins = ties = losses = 0
    for case in cases:
        for a, b in combinations(case, 2):
            diff = grades[a["rating"]] - grades[b["rating"]]
            if diff == 0:
                continue
            margin = diff * (
                ws.expression(program["rank"], **a["features"])
                - ws.expression(program["rank"], **b["features"])
            )
            if margin > 0:
                wins += 1
            elif margin < 0:
                losses += 1
            else:
                ties += 1
    return dict(samples=len(cases), pairs=wins + ties + losses, concordant=wins, tied=ties, discordant=losses)


def propose(db, folder, home, ask):
    """Restrict model inputs to feature triples and labels. No text or notes."""
    if not ws.active(db):
        raise ValueError("workspace disabled")
    current, program = ws.release(db)
    cases = observed(db)
    if not cases:
        raise ValueError("no usable first-packet feedback yet")
    prompt = json.dumps(dict(policy=program, observed=cases), separators=(",", ":"))
    from kokoro.codex.memory_io import timeout

    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(60)
    try:
        suggestion = ask(db, home, folder, prompt, ROLE, SCHEMA, "luna_policy")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    if (
        not isinstance(suggestion, dict)
        or set(suggestion) != {"rank", "confidence", "why"}
        or not isinstance(suggestion["why"], str)
        or not 1 <= len(suggestion["why"].strip()) <= 300
    ):
        raise ValueError("invalid suggestion")
    candidate = dict(program, rank=suggestion["rank"], confidence=suggestion["confidence"])
    key = ws.verify(candidate)
    if current != ws.release(db)[0] or not ws.active(db):
        raise ValueError("workspace changed")
    path = ws.draft(folder).with_name("proposal.json")
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(candidate, f, indent=2)
        f.write("\n")
    os.replace(f.name, path)
    return dict(
        current=current,
        proposal=key,
        why=suggestion["why"],
        path=str(path),
        before=replay(cases, program),
        after=replay(cases, candidate),
    )
