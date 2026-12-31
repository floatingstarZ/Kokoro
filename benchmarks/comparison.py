"""Reject incomplete or drifting runs. Compare paired source coverage and reranking cost."""

import argparse
import functools
import operator
from collections import defaultdict
from itertools import groupby
from random import Random
from statistics import mean

from check import digest, read, require
from components import MINI_SIZES, NAMES, manifest_for, select
from lab_sources import BASE, offline, save
from mini import eligible, fingerprint, weights
from panels import S

FULL = "raw-rerank"
GATED = "skip-agreement"
DENSE = "dense-only"


def checked_run(name):
    require(name.isalnum(), "invalid run")
    root = BASE / "runs" / name
    manifest = read(root / "inputs.json")
    require(manifest == manifest_for(manifest["gate"]), "environment drift")
    done = read(root / "complete.json")
    require(done["inputs"] == digest(root / "inputs.json"), "run changed")
    result = {}
    files = {}
    for s in MINI_SIZES:
        cases = select(s)
        rows = {}
        for g, items in groupby(cases, lambda r: r[2]):
            path = root / s / (fingerprint(g) + ".json")
            files[str(path.relative_to(root))] = digest(path)
            data = read(path)
            require(
                data["run"] == fingerprint(manifest)
                and data["digest"] == fingerprint(data["rows"]),
                "corrupt history",
            )
            require(
                [r["key"] for r in data["rows"]] == [r[0] for r in items],
                "incomplete or wrong history",
            )
            for r in data["rows"]:
                require(r["key"] not in rows, "duplicate")
                rows[r["key"]] = r
        for key, _, _, _, docs, _ in cases:
            validate(rows[key], len(docs))
        result[s] = rows
    require(files == done["files"], "receipt file drift")
    return result


def validate(row, n):
    ranks = row["rank"]
    require(set(ranks) <= set(NAMES), "unexpected method")
    for ids in [*ranks.values(), row.get("dense", []), row.get("sparse", [])]:
        require(
            len(set(ids)) == len(ids)
            and all(type(i) == int and 0 <= i < n for i in ids),
            "invalid rank",
        )
    require(all(len(ids) <= 5 for ids in ranks.values()), "over budget")
    if "error" not in row:
        require(set(ranks) == set(NAMES), "missing result without error")
        dense = row["dense"]
        require(row["calls"] == len(dense) == len(row["sparse"]) == min(n, 10), "depth")
        require(row["skip"] == (dense[0] == row["sparse"][0]), "gate decision")
        require(
            set(ranks[FULL]) <= set(dense) and len(ranks[FULL]) == min(5, n),
            "re-ranking changed candidate pool",
        )
        require(
            ranks[GATED] == (dense[:5] if row["skip"] else ranks[FULL]),
            "conditional rank",
        )


def interval(s, groups, prevalence):
    # Independent history clusters on LoCoMo, stratified questions on S.
    rng = Random(20261229)
    values = []
    for _ in range(4000):
        if s == S:
            value = sum(
                prevalence[g] * mean(rng.choices(ds, k=len(ds)))
                for g, ds in groups.items()
            )
        else:
            value = mean(rng.choices([mean(d) for d in groups.values()], k=len(groups)))
        values.append(value)
    values.sort()
    return [round(values[i] * 100, 2) for i in (99, 3899)]


def summarize(s, rows):
    cases = select(s)
    prevalence = weights(s, eligible(s)) if s == S else {}
    grouped = defaultdict(list)
    ranks = defaultdict(list)
    scores = defaultdict(float)
    hits = defaultdict(int)
    groups = defaultdict(list)
    for case in cases:
        grouped[case[1]].append(case)
    for key, kind, group, _, _, gold in cases:
        row = rows[key]
        w = prevalence[kind] / len(grouped[kind]) if s == S else 1 / len(cases)
        outcomes = {}
        for name in (*NAMES, DENSE):
            ids = (
                row.get("dense", [])[:5] if name == DENSE else row["rank"].get(name, [])
            )
            ranks[name].append(ids)
            outcomes[name] = int(gold.issubset(ids))
            hits[name] += outcomes[name]
            scores[name] += w * outcomes[name]
        groups[kind if s == S else group].append(outcomes[GATED] - outcomes[FULL])
    calls = sum(row.get("calls", 0) for row in rows.values())
    saved = sum(row.get("calls", 0) for row in rows.values() if row.get("skip"))
    same = defaultdict(list)
    for name, lists in ranks.items():
        same[fingerprint(lists)].append(name)
    changes = functools.reduce(operator.iadd, groups.values(), [])
    return {
        "n": len(rows),
        "errors": sum("error" in row for row in rows.values()),
        "all5": {m: round(v * 100, 3) for m, v in scores.items()},
        "counts": hits,
        "equivalent": [v for v in same.values() if len(v) > 1],
        "comparisons": calls,
        "skipped": saved,
        "gain": changes.count(1),
        "loss": changes.count(-1),
        "delta_pp": round(100 * (scores[GATED] - scores[FULL]), 6),
        "paired_95_pp": interval(s, groups, prevalence),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run")
    cli.add_argument("--repeat")
    opt = cli.parse_args()
    offline()
    data = checked_run(opt.run)
    if opt.repeat:
        require(opt.repeat != opt.run, "expected separate replay")
        other = checked_run(opt.repeat)
        for s in data:
            for k, r in data[s].items():
                require(
                    {x: v for x, v in r.items() if x != "seconds"}
                    == {x: v for x, v in other[s][k].items() if x != "seconds"},
                    "replay differs",
                )
    reports = {s: summarize(s, data[s]) for s in data}
    for s, d in reports.items():
        print(s, d)
    calls = sum(r["comparisons"] for r in reports.values())
    saved = sum(r["skipped"] for r in reports.values())
    passed = (
        calls > 0
        and saved / calls >= 0.2
        and all(not r["errors"] and r["delta_pp"] >= -3 for r in reports.values())
    )
    print("gate", passed, "saved", saved, "/", calls)
    save(
        BASE / "runs" / opt.run / "summary.json",
        {"suites": reports, "repeat": opt.repeat, "passed": passed},
    )


if __name__ == "__main__":
    main()
