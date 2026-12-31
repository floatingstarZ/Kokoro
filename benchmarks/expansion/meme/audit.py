"""Offline protocol checks. No sessions, prompts or answer strings in the report."""

from collections import Counter
from datetime import datetime

from .sources import (
    GATED,
    LOCK,
    LOCK_BYTES,
    PHASES,
    TASKS,
    assets,
    audit_items,
    decode,
    encode,
    episodes,
    require,
    sha,
    source,
)

DOMAINS = {"personal_life": "pl", "software_project": "sw"}


def timestamp(raw):
    # Upstream strings have English weekday names and no timezone. Avoid locale defaults.
    date, weekday, hm = raw.split()
    when = datetime.fromisoformat(date.replace("/", "-") + "T" + hm)
    require(
        weekday
        == "("
        + ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][when.weekday()]
        + ")",
        "weekday",
    )
    return when.isoformat()


def pair_key(q):
    return q["task_type"], tuple(q["entity_values"]), q.get("hop")


def check_episode(ep):
    eid, sessions = ep["episode_id"], ep["sessions"]
    require(eid.startswith(DOMAINS[ep["domain"]] + "_"), "domain")
    require(
        len(sessions)
        == ep["total_sessions"]
        == ep["evidence_sessions"] + ep["filler_sessions"],
        "session count",
    )
    require(
        ep["total_tokens"] == ep["evidence_tokens"] + ep["filler_tokens"],
        "source tokens",
    )
    evidence = [i for i, s in enumerate(sessions) if s["type"] == "evidence"]
    require(
        evidence == ep["evidence_session_indices"] and len(evidence) == 5,
        "evidence indices",
    )
    dates = [timestamp(s["timestamp"]) for s in sessions]
    require(dates == sorted(set(dates)), "session chronology")
    for s in sessions:
        require(
            s["type"] in ("evidence", "filler") and s["conversation"], "session shape"
        )
        for m in s["conversation"]:
            require(
                m["role"] in ("user", "assistant") and isinstance(m["content"], str),
                "message",
            )
    pre, post = ep["before_questions"], ep["after_questions"]
    require(pre["position_after_session"] + 1 == evidence[-1], "before cut")
    require(post["position_after_session"] + 1 == len(sessions), "after cut")
    for block in (pre, post):
        cut = block["position_after_session"]
        dt = timestamp(block["timestamp"])
        require(0 <= cut < len(sessions) and dates[cut] <= dt, "future write")
        require(cut + 1 == len(dates) or dt < dates[cut + 1], "cutoff exceeds prefix")
        for q in block["questions"]:
            task, entities, hop = pair_key(q)
            values = list(q["entity_values"].values())
            require(
                task in TASKS
                and q["question"].strip()
                and q["entity"] == list(entities),
                "question",
            )
            require(len(values) == (3 if task == "Agg" else 1), "entity count")
            require(hop in (1, 2) if task in ("Cas", "Abs") else hop is None, "hop")
            if task == "Tr":
                require(
                    isinstance(values[0], list) and len(values[0]) == 3,
                    "tracking history",
                )
                values = values[0]
            require(
                all(isinstance(v, str) and v.strip() for v in values), "entity values"
            )

    before = {pair_key(q): q for q in pre["questions"]}
    after = {pair_key(q): q for q in post["questions"]}
    require(
        len(before) == len(pre["questions"]) == len({key[1] for key in before}),
        "ambiguous before",
    )
    require(len(after) == len(post["questions"]) == len(ep["tasks"]), "ambiguous after")
    require(
        set(before) == {k for k in after if k[0] in (*GATED, "ER")}, "unpaired gate"
    )
    for key, q in before.items():
        require(q["question"] == after[key]["question"], "pair query mismatch")
        require(
            q["expected_answer"] == next(iter(q["entity_values"].values())),
            "before answer",
        )
    for task, q in zip(ep["tasks"], post["questions"]):
        require(
            (
                task["type"],
                task["target_entities"],
                task.get("hop"),
                task["question_template"],
                task["entity_values"],
                task["gold_answer"],
            )
            == (
                q["task_type"],
                q["entity"],
                q.get("hop"),
                q["question"],
                q["entity_values"],
                q["gold_answer"],
            ),
            "task/question mismatch",
        )


def profile(rows):
    require(len(rows) == len({e["episode_id"] for e in rows}), "duplicate episode")
    for e in rows:
        check_episode(e)
    sessions = [s for e in rows for s in e["sessions"]]
    turns = [m for s in sessions for m in s["conversation"]]
    future = [
        (e["episode_id"], s["type"])
        for e in rows
        for s in e["sessions"][e["before_questions"]["position_after_session"] + 1 :]
        if s["timestamp"][:10] == e["before_questions"]["timestamp"][:10]
    ]
    affected = {i for i, _ in future}
    at_risk = [
        q
        for e in rows
        if e["episode_id"] in affected
        for q in e["before_questions"]["questions"]
    ]
    phases = {}
    for phase in PHASES:
        qs = [(e, q) for e in rows for q in e[phase + "_questions"]["questions"]]
        by_domain = {}
        for domain, label in DOMAINS.items():
            by_domain[label] = Counter(
                q["task_type"] + str(q.get("hop", ""))
                for e, q in qs
                if e["domain"] == domain
            )
        phases[phase] = {
            "n": len(qs),
            "unique_questions": len({q["question"] for _, q in qs}),
            "tasks": Counter(q["task_type"] for _, q in qs),
            "domain_hops": by_domain,
        }
    unchanged = [
        e["episode_id"]
        for e in rows
        for b in e["before_questions"]["questions"]
        for a in e["after_questions"]["questions"]
        if b["task_type"] == "Cas"
        and pair_key(a) == pair_key(b)
        and b["entity_values"] == a["entity_values"]
    ]
    return dict(
        episodes=len(rows),
        domains=Counter(e["domain"] for e in rows),
        sessions=len(sessions),
        session_types=Counter(s["type"] for s in sessions),
        before_writes=sum(
            e["before_questions"]["position_after_session"] + 1 for e in rows
        ),
        messages=len(turns),
        roles=Counter(t["role"] for t in turns),
        empty_turns=sum(not m["content"].strip() for m in turns),
        source_tokens=sum(e["total_tokens"] for e in rows),
        filler_tokens=sum(e["filler_tokens"] for e in rows),
        same_date_later_sessions={
            "episodes": len(affected),
            "types": Counter(t for _, t in future),
            "before_queries": len(at_risk),
            "gating_queries": sum(q["task_type"] in GATED for q in at_risk),
        },
        unchanged_cascade=unchanged,
        **phases,
    )


def removals(old, new):
    """Prove that exactly the specified Abs/1 entries disappeared, with no other edits."""
    require(len(old) == len(new), "episode count drift")
    removed = []
    shifted = {phase: Counter() for phase in PHASES}
    for prev, now in zip(old, new):
        if prev == now:
            continue
        trimmed = dict(prev)
        for key in ("tasks", "before_questions", "after_questions"):
            items = prev[key] if key == "tasks" else prev[key]["questions"]
            keep = [
                item
                for item in items
                if (item.get("task_type", item.get("type")), item.get("hop"))
                != ("Abs", 1)
            ]
            require(len(keep) + 1 == len(items), "expected one 1-hop Abs removal")
            trimmed[key] = keep if key == "tasks" else dict(prev[key], questions=keep)
        require(trimmed == now, "other changes since v1.0")
        removed.append(now["episode_id"])
        for phase in PHASES:
            prior = prev[phase + "_questions"]["questions"]
            for i, q in enumerate(now[phase + "_questions"]["questions"]):
                if prior[i] != q:
                    shifted[phase][q["task_type"]] += 1
    return removed, shifted


def identity(e):
    return sha(
        encode(
            [
                e["before_questions"]["questions"],
                e["after_questions"]["questions"],
                [s["conversation"] for s in e["sessions"] if s["type"] == "evidence"],
            ]
        )
    )


def overlap(rows, chosen):
    """Exposure diagnostics only. Never use content overlap to search for a better seed."""
    taken = {e["episode_id"] for e in chosen}
    other = [e for e in rows if e["episode_id"] not in taken]

    def signatures(items, kind):
        return {
            sha(encode(s["conversation"]))
            for e in items
            for s in e["sessions"]
            if s["type"] == kind
        }

    def questions(items):
        return {q["question"] for e in items for q in e["after_questions"]["questions"]}

    return {
        "remaining_episodes": len(other),
        "shared_after_question_texts": len(questions(chosen) & questions(other)),
        "shared_session_contents": {
            kind: len(signatures(chosen, kind) & signatures(other, kind))
            for kind in ("evidence", "filler")
        },
    }


def audit():
    from .scoring import exact

    for name, path, _, _ in assets():
        source(name, path)
    require(
        LOCK["rawrag_publication"]["filler32k_sha256"]
        == LOCK["sources"]["v1.0"]["files"]["meme_filler32k.json"]["sha256"],
        "RAW-RAG data mismatch",
    )
    report = {"lock_sha256": sha(LOCK_BYTES), "variants": {}}
    audit_rows = audit_items()
    for variant in ("filler32k", "nofiller", "filler128k"):
        old, new = episodes("v1.0", variant), episodes("v1.1", variant)
        removed, shifted = removals(old, new)
        require(
            len(removed) == (4 if variant == "filler128k" else 10),
            "unexpected removal count",
        )
        report["variants"][variant] = {
            "v1.0": profile(old),
            "v1.1": profile(new),
            "removed": removed,
            "retained_questions_with_new_index": shifted,
        }
        if variant == "filler32k":
            legacy = report["variants"][variant]["v1.0"]
            count = legacy["before"]["n"] + legacy["after"]["n"]
            conditions = decode(source("RAW-RAG", "scripts/paper/conditions.json"))[
                "conditions"
            ]
            modes = {
                c["id"]: c["mode"]
                for c in conditions
                if c["dataset"] == "meme" and c["expected_questions"] == count
            }
            require(
                modes
                == {
                    "meme-textemb3-gpt4omini": "pipeline",
                    "meme-textemb3-flash": "answer_only",
                },
                "RAW-RAG manifest mismatch",
            )
            report["rawrag"] = {"questions": count, "conditions": modes}
            baseline = {e["episode_id"]: identity(e) for e in new}
            missing = {}
            for v, rows in [("v1.0", old), ("v1.1", new)]:
                keys = {
                    (e["episode_id"], q["question"], q["gold_answer"])
                    for e in rows
                    for q in e["after_questions"]["questions"]
                }
                missing[v] = [
                    r["episode"]
                    for r in audit_rows
                    if (r["episode"], r["question"], r["gold_answer"]) not in keys
                ]
            exact_rows = [r for r in audit_rows if r["task"] == "Exact Recall"]
            require(
                len(exact_rows) == 24
                and all(
                    exact(r["gold_answer"], r["system_answer"])
                    == (r["judge_label"] == "pass")
                    for r in exact_rows
                ),
                "archived ER check",
            )
            report["published_audit"] = {
                "rows": len(audit_rows),
                "episodes": len({r["episode"] for r in audit_rows}),
                "unmatched": missing,
                "exact_replayed": len(exact_rows),
                "label_agreement": sum(
                    r["judge_label"] == r["human_label"] for r in audit_rows
                ),
            }
        else:
            require(
                all(baseline[e["episode_id"]] == identity(e) for e in new),
                "variant not nested",
            )
        del old, new
    return report
