"""Deterministic development panels. Return source keys only to the local evaluator."""

import hashlib
import json
import tarfile
from collections import Counter, defaultdict
from functools import lru_cache

from check import CACHE, HERE, LOCK, read, require, rows, verify_files

LOC = {
    "source": "github",
    "repo": "snap-research/locomo",
    "revision": "3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376",
    "files": {
        "data/locomo10.json": "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"
    },
}
SEED = "mini-v1"
S = "longmemeval-s"
L = "locomo"
SIZES = {S: (48, 72, 96), L: (36, 60, 84)}
OUT = CACHE.parents[1] / "mini-v1"


def ordered(keys, salt):
    return sorted(
        keys, key=lambda key: hashlib.sha256(f"{salt}/{key}".encode()).digest()
    )


def load(key, fetch=False):
    verify_files(key, LOC if key == L else LOCK[key], fetch)
    return CACHE / key


def pool_s():
    from reproduce import sessions

    data = read(load(S) / "longmemeval_s_cleaned.json")
    seen = set(read(HERE.parent / "experiments/003_luna_memory/panel.json"))
    targets = {
        s.removesuffix("_abs")
        for r in data
        if r["question_id"] in seen
        for s in r["answer_session_ids"]
    }
    for row in data:
        key = row["question_id"]
        if key.removesuffix("_abs") in seen or any(
            i.removesuffix("_abs") in targets for i in row["answer_session_ids"]
        ):
            continue
        docs, gold = sessions(row)
        kind = row["question_type"]
        if key.endswith("_abs"):
            kind, gold = "qa-abstain", set()
        elif not gold:
            kind = "qa-no-user-target"
        yield key, kind, key, row["question"], docs, gold


def pool_l():
    data = read(load(L) / "data/locomo10.json")
    eligible = {}
    for r in data:
        c = r["conversation"]
        turns = [
            t
            for i in range(1, 1 + sum(isinstance(v, list) for v in c.values()))
            for t in c[f"session_{i}"]
        ]
        lookup = {t["dia_id"]: i for i, t in enumerate(turns)}
        require(len(lookup) == len(turns), "duplicate turn")
        docs = [t["speaker"] + " " + t["text"] for t in turns]
        key = r["sample_id"]
        items = []
        for i, q in enumerate(r["qa"]):
            refs = set(q.get("evidence", []))
            kind = str(q["category"])
            if kind == "5":
                kind, refs = "qa-adversarial", set()
            elif not refs or not refs <= lookup.keys():
                continue
            items.append(
                (
                    f"{key}/{i}",
                    kind,
                    key,
                    q["question"],
                    docs,
                    {lookup[a] for a in refs},
                )
            )
        if {x[1] for x in items} >= {"1", "2", "3", "4"}:
            eligible[key] = items
    for key in ordered(eligible, SEED + "/locomo")[:7]:
        yield from eligible[key]


@lru_cache(None)
def pool(suite):
    return list(pool_s() if suite == S else pool_l())


def grouped(data):
    result = defaultdict(list)
    for row in data:
        result[row["group"], row["kind"]].append(row["key"])
    return result


def draw(suite, data, size, salt=SEED):
    if suite == L:
        blocks = grouped(data)
        groups = ordered({g for g, _ in blocks}, salt + "/groups")[: size // 12]
        keys = [
            key
            for g in groups
            for c, n in zip("1234", (2, 3, 1, 6))
            for key in ordered(blocks[g, c], salt + "/locomo-q")[:n]
        ]
    else:
        blocks = defaultdict(list)
        for row in data:
            blocks[row["kind"]].append(row["key"])
        counts = Counter({kind: 1 for kind in blocks})
        for i in range(len(blocks), size):
            kind = max(
                sorted(blocks),
                key=lambda x: len(blocks[x]) * (i + 1) / len(data) - counts[x],
            )
            counts[kind] += 1
        keys = [
            key
            for c in sorted(blocks)
            for key in ordered(blocks[c], salt + "/s")[: counts[c]]
        ]
    require(len(set(keys)) == len(keys) == size, "incomplete draw")
    return keys


def stratified(items, n, name):
    fields = defaultdict(set)
    for kind, key in items:
        fields[kind].add(key)
    require(fields and min(map(len, fields.values())) >= n, name)
    return {
        kind: ordered(ids, SEED + "/" + name)[:n]
        for kind, ids in sorted(fields.items())
    }


def extra():
    panels = {}
    for name, path, field, key, n in [
        ("referent", "data/probes/main/histories.jsonl", "category", "base_id", 3),
        ("dc-retail", "retaildesk/retaildesk_release_mem.jsonl", "type", "pair_id", 4),
        (
            "cognoscenti",
            "datasets/generated/team-seed-0/items.jsonl",
            "scenario",
            "question_id",
            4,
        ),
    ]:
        panels[name] = stratified(
            ((r[field], r[key]) for r in rows(load(name) / path)), n, name
        )
    groups = defaultdict(list)
    for r in rows(load("groupassist") / "dataset/items.jsonl"):
        groups[r["group"]].append((r["kind"] + "-" + r["difficulty"], r["iid"]))
    candidates = [g for g, a in groups.items() if len({k for k, _ in a}) == 6]
    panels["groupassist"] = [
        stratified(groups[g], 1, "groupassist")
        for g in ordered(candidates, SEED + "/groupassist")[:5]
    ]
    panels["namr"] = ordered(
        [r["episode_id"] for r in rows(load("namr") / "data/namr_bench/v1/dev.jsonl")],
        SEED + "/namr",
    )[:12]
    panels["drift"] = {}
    for panel in ("tax", "airline-v2"):
        tasks = read(load("drift") / f"benchmarks/rulearena-{panel}/frozen/tasks.json")
        panels["drift"][panel] = stratified(
            ((r["stratum"], r["id"]) for r in tasks if r["split"] == "C"), 3, panel
        )
    prefix = "agentforgetbench-" + LOCK["forget"]["revision"] + "/benchmarks/synthetic/"
    with tarfile.open(load("forget") / "release.tar.gz") as archive:
        panels["forget"] = {
            name: json.load(archive.extractfile(prefix + name))["seeds"]
            for name in ("api_dev.json", "factual_dev.json", "remap_dev.json")
        }
    return panels
