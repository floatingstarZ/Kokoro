"""Aggregate an already judged, split-isolated Mini200-Hard ledger. No inference."""

import argparse
import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import fmean

if __package__:
    from . import panel
else:
    import panel

COSTS = (
    "agent_tokens",
    "judge_tokens",
    "memory_tokens",
    "skill_tokens",
    "tool_calls",
    "model_calls",
    "elapsed_ms",
)
FIELDS = ("key", "score", "invalid", *COSTS)
LIMITS = {"tool_calls": 20, "memory_tokens": 4096, "skill_tokens": 512}


def read(path, expected, track):
    """One final row per question. Technical failures remain in the denominator."""
    bank = {r["key"]: r["suite"] for r in expected}
    rows = {}
    with path.open(encoding="utf-8", newline="") as handle:
        src = csv.DictReader(handle)
        panel.require(
            tuple(src.fieldnames or ()) == FIELDS, "expected " + ",".join(FIELDS)
        )
        for number, r in enumerate(src, 2):
            panel.require(
                None not in r and all(r.values()), f"missing or extra field at {number}"
            )
            key = r["key"]
            panel.require(
                key in bank and key not in rows,
                f"wrong or duplicate question at {number}",
            )
            item = {k: int(r[k]) for k in COSTS}
            panel.require(min(item.values()) >= 0, "negative cost")
            score = float(r["score"])
            panel.require(
                0 <= score <= 1 and r["invalid"] in ("0", "1"), "bad score or flag"
            )
            if bank[key] != "beam":
                panel.require(score in (0, 1), "partial credit is only allowed on BEAM")
            if r["invalid"] == "1":
                panel.require(score == 0, "invalid runs must score zero")
            else:
                panel.require(
                    min(item[c] for c in ("agent_tokens", "model_calls", "elapsed_ms"))
                    > 0,
                    "missing usage",
                )
            if track == "M20":
                for field, limit in LIMITS.items():
                    panel.require(item[field] <= limit, f"{field} exceeds M20")
            panel.require(
                not item["memory_tokens"] or item["tool_calls"],
                "return without a tool call",
            )
            item["qa_tokens"] = item["agent_tokens"] + item["judge_tokens"]
            item.update(invalid=int(r["invalid"]), score=score)
            rows[key] = item
    panel.require(set(rows) == set(bank), "missing questions")
    return rows


def summary(members, rows):
    groups = defaultdict(list)
    ordered = [rows[r["key"]] for r in members]
    for r, row in zip(members, ordered, strict=True):
        groups[r["suite"]].append(row["score"])
    scores = {s: 100 * fmean(groups[s]) for s in panel.SUITES}
    cost = {field: fmean(x[field] for x in ordered) for field in (*COSTS, "qa_tokens")}
    return {
        "n": len(ordered),
        "invalid": sum(x["invalid"] for x in ordered),
        "index": fmean(scores.values()),
        "suites": scores,
        "mean": cost,
        "p95_ms": sorted(x["elapsed_ms"] for x in ordered)[
            math.ceil(0.95 * len(ordered)) - 1
        ],
    }


def paired(members, run, ref, *, connected=False):
    """Draw entire users with replacement within each suite, always in pairs."""
    samples = {s: defaultdict(list) for s in panel.SUITES}
    links = panel.load(panel.HERE / "long-groups.json") if connected else {}
    diffs = []
    for r in members:
        key = r["key"]
        d = run[key]["score"] - ref[key]["score"]
        u = r["history"]
        if r["suite"] == "long":
            u = links.get(u, u)
        samples[r["suite"]][u].append(d)
        diffs.append(d)
    grouped = [[(math.fsum(g), len(g)) for g in h.values()] for h in samples.values()]
    rng = random.Random(20261231)

    def resample(group):
        chosen = rng.choices(group, k=len(group))
        return math.fsum(x for x, _ in chosen) / sum(n for _, n in chosen)

    draws = sorted(100 * fmean(resample(g) for g in grouped) for _ in range(10000))
    return {
        "wins": sum(d > 0 for d in diffs),
        "ties": diffs.count(0),
        "losses": sum(d < 0 for d in diffs),
        "delta_pp": 100 * fmean(diffs),
        "cluster_95_pp": [draws[249], draws[9749]],
        "clusters": {s: len(v) for s, v in samples.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=panel.SIZES)
    parser.add_argument("ledger", type=Path)
    parser.add_argument(
        "--against", type=Path, help="frozen, same-protocol comparator CSV"
    )
    parser.add_argument("--track", choices=["M20", "Open"], default="M20")
    args = parser.parse_args()
    members = [x for x in panel.frozen() if x["split"] == args.split]
    rows = read(args.ledger, members, args.track)
    point = summary(members, rows)
    report = {"split": args.split, "track": args.track, "candidate": point}
    if args.against:
        ref = read(args.against, members, args.track)
        report["reference"] = summary(members, ref)
        report["paired"] = paired(members, rows, ref)
        report["shared_session_sensitivity"] = paired(
            members, rows, ref, connected=True
        )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
