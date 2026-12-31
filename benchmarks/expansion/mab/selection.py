"""Blind pilot selection, with no access to the MAB answers or evaluation fields."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from .data import LME, PAPER, REVISION, check, digest, project_file, read, rows

PROJECTION = ["questions", "metadata.source", "metadata.question_ids"]


def project_ids():
    """Only previous question IDs are used. No predictions, retrieval or metrics."""
    panels = read(project_file(".kokoro/benchmarks/mini-v1/panels.json"))
    return {
        "luna_003": set(read(project_file("experiments/003_luna_memory/panel.json"))),
        "mini700_dev": set(
            read(project_file("benchmarks/mini700_dev.json"))["panels"]["long"]["ids"]
        ),
        "mini700": set(read(project_file("benchmarks/mini700.lock.json"))["panels"]["long"]["ids"]),
        "mini_v1": set(
            panels["longmemeval-s"] + panels["qa-abstain"] + panels["qa-no-user-target"]
        ),
        "calibration": {
            row["key"]
            for row in read(project_file(".kokoro/benchmarks/mini-v1/longmemeval-s.json"))
        },
    }


def stem(qid):
    return qid.removesuffix("_abs")


def question_key(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def old_questions(records):
    """Reconstruct qa.py's 8 × 4 CR draw by position, then block wording across sizes."""
    old = []
    for split, _, row in records:
        if split != "Conflict_Resolution":
            continue
        source = row["metadata"]["source"]
        check(len(row["questions"]) == 100, "unexpected legacy population")
        ranked = sorted(
            range(100), key=lambda j: hashlib.sha256(f"qa-v1/{source}/{j}".encode()).hexdigest()
        )
        old.extend(question_key(row["questions"][j]) for j in ranked[:4])
    check(len(old) == len(set(old)) == 32, "legacy CR exclusion drift")
    return set(old)


def select(seed, per_source, project=True):
    check(
        type(per_source) is int and per_source > 0 and type(seed) is str and seed.strip(),
        "positive quota and nonempty seed required",
    )
    records = list(rows(PROJECTION))
    old = old_questions(records)
    past = project_ids() if project else {}
    seen = {stem(item) for items in past.values() for item in items}
    pools = defaultdict(list)
    excluded = defaultdict(int)
    for split, index, row in records:
        meta = row["metadata"]
        source = meta["source"]
        if source not in PAPER:
            continue
        for j, text in enumerate(row["questions"]):
            blocked = (source == LME and stem(meta["question_ids"][j]) in seen) or (
                split == "Conflict_Resolution" and question_key(text) in old
            )
            if blocked:
                excluded[source] += 1
                continue
            pools[source].append((split, index, j))

    selected = []
    for source in PAPER:
        bank = pools[source]
        check(len(bank) >= per_source, f"insufficient eligible questions: {source}")
        ranked = sorted(bank, key=lambda loc: digest(["pilot-v1", REVISION, seed, source, loc]))
        selected.extend(ranked[:per_source])
    return {
        "kind": "pilot-only",
        "seed": seed,
        "per_source": per_source,
        "project": project,
        "release": REVISION,
        "legacy_cr": len(old),
        "previous_ids_sha256": {k: digest(sorted(v)) for k, v in past.items()},
        "eligible": {k: len(v) for k, v in pools.items()},
        "excluded": dict(excluded),
        "locations": [list(loc) for loc in sorted(selected)],
    }
