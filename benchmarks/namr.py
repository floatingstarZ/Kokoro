"""Offline NAMR dev retention. Only immutable visible facts reach a policy."""

import hashlib
import json
from collections import Counter
from random import Random
from typing import NamedTuple

from check import HERE, digest, read, require, rows
from lab_sources import BASE, offline, save
from panels import OUT, SEED, load, ordered


class Fact(NamedTuple):
    key: str
    value: str
    observed: int


def newest(facts, _past, k):
    return select(facts, {}, k)


def demand(facts, past, k):
    return select(facts, Counter(past), k)


def select(facts, counts, k):
    # Break equal priorities by later position in the visible sequence.
    latest = {}
    for i, f in enumerate(facts):
        old = latest.get(f.key)
        if old is None or f.observed >= facts[old].observed:
            latest[f.key] = i
    return tuple(
        sorted(
            latest.values(),
            key=lambda i: (counts.get(facts[i].key, 0), facts[i].observed, i),
            reverse=True,
        )[:k]
    )


def succeeds(retained, expected):
    require(bool(expected), "empty goal")
    return all(
        {f.value for f in retained if f.key == key} == {value}
        for key, value in expected.items()
    )


def simulate(episode, policy):
    held = []
    past = []
    trace = []
    k = episode["capacity"]
    for step, r in enumerate(episode["rounds"]):
        require(r["round"] == step, "round order")
        candidates = held + [
            (m["id"], Fact(m["key"], m["value"], m["observed_round"]))
            for m in r["arrivals"]
        ]
        require(all(f.observed <= step for _, f in candidates), "future observation")
        facts = tuple(f for _, f in candidates)
        chosen = tuple(policy(facts, tuple(past), k))
        require(
            len(set(chosen)) == len(chosen) <= k
            and all(type(i) == int and 0 <= i < len(candidates) for i in chosen),
            "invalid selection",
        )
        held = [candidates[i] for i in sorted(chosen)]
        kept = [f for _, f in held]
        # Only the evaluator sees the newly revealed tasks and truth.
        answers = []
        for task in r["tasks"]:
            required = task["required_keys"]
            expected = {key: r["evaluator"]["truth"][key] for key in required}
            require(expected == task["expected"], "truth mismatch")
            answers.append([task["kind"], succeeds(kept, expected)])
            past.extend(required)
        trace.append({"retained": [key for key, _ in held], "answers": answers})
    return trace


def self_test():
    f = Fact("k", "a", 0)
    other = Fact("k", "b", 1)
    require(succeeds([f, f], {"k": "a"}), "consistent copy")
    require(not succeeds([f, other], {"k": "b"}), "conflict")
    require(not succeeds([f], {"k": "a", "missing": "x"}), "incomplete")

    def item(key, step):
        return {"id": key, "key": key, "value": "a", "observed_round": step}

    def task(key):
        return {"kind": "test", "expected": {key: "a"}, "required_keys": [key]}

    ep = {
        "capacity": 1,
        "rounds": [
            {
                "round": step,
                "arrivals": arrivals,
                "tasks": [task("x")],
                "evaluator": {"truth": {"x": "a", "y": "a"}},
            }
            for step, arrivals in enumerate([[item("x", 0), item("y", 0)], []])
        ],
    }
    for policy in (newest, demand):
        ep["rounds"][0]["tasks"] = [task("x")]
        result = simulate(ep, policy)
        require(
            result[1]["retained"] == ["y"] and not result[1]["answers"][0][1],
            "resurrected fact",
        )
        ep["rounds"][0]["tasks"] = [task("y")]
        require(
            result[0]["retained"] == simulate(ep, policy)[0]["retained"], "task leak"
        )


def main():
    offline()
    self_test()
    lock = read(HERE / "mini-v1.lock.json")
    require(
        lock["base"] == digest(HERE / "2026-12.lock.json") and lock["seed"] == SEED,
        "base drift",
    )
    episodes = {
        e["episode_id"]: e for e in rows(load("namr") / "data/namr_bench/v1/dev.jsonl")
    }
    ids = ordered(episodes, SEED + "/namr")[:12]
    sample = hashlib.sha256(json.dumps(ids, sort_keys=True).encode()).hexdigest()
    require(sample == lock["samples"]["namr"], "sample drift")
    if (OUT / "panels.json").exists():
        require(ids == read(OUT / "panels.json")["namr"], "panel mismatch")
    traces = {}
    report = {}
    for policy in (newest, demand):
        total = Counter()
        hits = Counter()
        records = {}
        for key in ids:
            ep = episodes[key]
            trace = simulate(ep, policy)
            require(
                ep["capacity"] == 4
                and len(trace) == 8
                and all(len(t["answers"]) == 3 for t in trace),
                "panel protocol",
            )
            records[key] = trace
            for step in trace:
                for category, hit in step["answers"]:
                    total[category] += 1
                    hits[category] += hit
        traces[policy.__name__] = records
        report[policy.__name__] = {
            "total": total.total(),
            "hits": hits.total(),
            "by_kind": {c: [hits[c], total[c]] for c in sorted(total)},
        }
    differences = [
        sum(
            int(u[1]) - int(v[1])
            for left, right in zip(
                traces["demand"][key], traces["newest"][key], strict=True
            )
            for u, v in zip(left["answers"], right["answers"], strict=True)
        )
        for key in ids
    ]
    report["demand_minus_newest"] = differences
    rng = Random(20261229)
    deltas = sorted(
        sum(rng.choices(differences, k=len(ids))) * 100 / (24 * len(ids))
        for _ in range(10000)
    )
    report["delta_pp_paired_bootstrap"] = [round(deltas[i], 2) for i in (249, 9749)]
    require(
        sum(differences) == report["demand"]["hits"] - report["newest"]["hits"],
        "pair mismatch",
    )
    save(
        BASE / "namr" / "dev.json",
        {
            "sample": sample,
            "script": digest(HERE / "namr.py"),
            "report": report,
            "traces": traces,
        },
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
