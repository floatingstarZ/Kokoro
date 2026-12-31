"""Local evidence leaderboard. Scores only public development histories."""

import argparse
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from itertools import combinations
from statistics import mean
from time import perf_counter

from check import HERE, digest, read, require
from panels import LOC, OUT, SEED, SIZES, L, S, draw, extra, load, ordered, pool
from reproduce import bm25

sys.path.insert(0, str(HERE.parent / "src"))
from kokoro.core import long_memory
from kokoro.memory import retrieval


def classic(query, texts, limit):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE node(id INTEGER PRIMARY KEY,body,source)")
        db.executemany(
            "INSERT INTO node(body,source) VALUES(?,'当前输入')", ((d,) for d in texts)
        )
        return [i - 1 for i in long_memory.search(db, query, len(texts) + 1, limit)]


def workspace(query, texts, limit):
    docs = [
        retrieval.Record(i, body, "user", "", "") for i, body in enumerate(texts, 1)
    ]
    return [i - 1 for i in retrieval.lexical(docs, query, limit)]


METHODS = {"BM25": bm25, "Classic": classic, "Workspace": workspace}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def run(suite, keys=None):
    results = []
    for key, kind, group, q, docs, gold in pool(suite):
        if not gold or (keys is not None and key not in keys):
            continue
        row = {
            "key": key,
            "kind": kind,
            "group": group,
            "targets": sorted(gold),
            "chars": sum(map(len, docs)),
            "methods": {},
        }
        for name, fn in METHODS.items():
            start = perf_counter()
            try:
                rank = fn(q, docs, 5)
                require(
                    len(rank) <= 5
                    and len(set(rank)) == len(rank)
                    and all(type(i) == int and 0 <= i < len(docs) for i in rank),
                    "invalid ranking",
                )
                result = {"rank": rank}
            except Exception as exc:  # noqa: BLE001 — charge failed queries to their method
                result = {"rank": [], "error": type(exc).__name__}
            result["ms"] = round(1000 * (perf_counter() - start), 3)
            row["methods"][name] = result
        results.append(row)
    require(
        len({r["key"] for r in results})
        == len(results)
        == (len(keys) if keys is not None else {S: 385, L: 1106}[suite]),
        "missing sample",
    )
    return results


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def stratum(suite, row):
    return row["kind"] if suite == S else (row["group"], row["kind"])


def weights(suite, data):
    counts = Counter(stratum(suite, r) for r in data)
    if suite == S:
        return {k: n / len(data) for k, n in counts.items()}
    groups = {row["group"] for row in data}
    return {
        (g, k): n / 12 / len(groups)
        for g in groups
        for k, n in zip("1234", (2, 3, 1, 6))
    }


def score(suite, data, prevalence, any_hit=False):
    counts = Counter(stratum(suite, r) for r in data)
    require(set(counts) == set(prevalence), "missing stratum")
    result = dict.fromkeys(METHODS, 0.0)
    for row in data:
        h = stratum(suite, row)
        gold = set(row["targets"])
        require(gold and row["methods"].keys() == METHODS.keys(), "labels or methods")
        for name, r in row["methods"].items():
            found = (
                bool(gold.intersection(r["rank"]))
                if any_hit
                else gold.issubset(r["rank"])
            )
            result[name] += found * prevalence[h] / counts[h]
    return result


def simulate(suite, data):
    full_weights = weights(suite, data)
    base = score(suite, data, full_weights)
    lookup = {r["key"]: r for r in data}
    comparable = [
        (x, y) for x, y in combinations(METHODS, 2) if abs(base[x] - base[y]) >= 0.05
    ]
    choice = None
    print(suite, "full", base, "pairs", comparable)
    for size in SIZES[suite]:
        errors = {m: [] for m in METHODS}
        flipped = tied = 0
        close = Counter()
        for i in range(500):
            sub = [lookup[k] for k in draw(suite, data, size, f"cal-{i}")]
            v = score(suite, sub, full_weights if suite == S else weights(suite, sub))
            for m in METHODS:
                errors[m].append(100 * abs(v[m] - base[m]))
            for a, b in combinations(METHODS, 2):
                if (a, b) not in comparable:
                    delta = round(v[a] - v[b], 12)
                    close["reversed"] += int(delta * (base[a] - base[b]) < 0)
                    close["tied"] += int(delta == 0)
                    close["total"] += 1
            for x, y in comparable:
                d = round(v[x] - v[y], 12)
                flipped += int(d * (base[x] - base[y]) < 0)
                tied += int(d == 0)
        mae = max(map(mean, errors.values()))
        p90 = max(sorted(e)[449] for e in errors.values())
        print(
            size,
            "MAE/P90",
            round(mae, 3),
            round(p90, 3),
            "flip/tie/out-of",
            flipped,
            tied,
            len(comparable) * 500,
        )
        if close:
            print("post hoc, gaps under 5 points", close)
        if choice is None and mae <= 5 and p90 <= 10:
            choice = size
    print("choice", choice or size, "passed", choice is not None)
    return choice or size


def eligible(suite):
    return [
        {"key": k, "kind": h, "group": g} for k, h, g, _, _, gold in pool(suite) if gold
    ]


MINI_SIZES = {S: 48, L: 60}


def materialize():
    panels = extra()
    for suite, size in MINI_SIZES.items():
        keys = draw(suite, eligible(suite), size)
        panels[suite] = keys
        aux = [(k, h, g) for k, h, g, _, _, gold in pool(suite) if not gold]
        if suite == S:
            for h in ("qa-abstain", "qa-no-user-target"):
                panels[h] = ordered([k for k, t, _ in aux if t == h], SEED + "/" + h)[
                    :6
                ]
        else:
            groups = sorted({k.split("/")[0] for k in keys})
            panels["qa-adversarial"] = [
                k
                for g in groups
                for k in ordered(
                    [k for k, _, group in aux if g == group], SEED + "/adv"
                )[:2]
            ]
    return panels


def version(panels):
    return {
        "seed": SEED,
        "locomo": LOC,
        "base": digest(HERE / "2026-12.lock.json"),
        "excluded": digest(HERE.parent / "experiments/003_luna_memory/panel.json"),
        "samples": {k: fingerprint(v) for k, v in panels.items()},
    }


def report(suite, data):
    original = eligible(suite)
    prevalence = weights(suite, original if suite == S else data)
    all5 = score(suite, data, prevalence)
    any5 = score(suite, data, prevalence, True)
    header = [
        f"## {suite} · {len(data)} 问",
        "",
        "|检索组件|All@5|Any@5|全部命中题数|异常|",
        "|---|---:|---:|---:|---:|",
    ]
    for m in sorted(METHODS, key=all5.get, reverse=True):
        hits = sum(set(r["targets"]) <= set(r["methods"][m]["rank"]) for r in data)
        errors = sum("error" in r["methods"][m] for r in data)
        header.append(f"|{m}|{all5[m]:.2%}|{any5[m]:.2%}|{hits}/{len(data)}|{errors}|")
    return header + [""]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["samples", "run", "simulate", "calibrate"])
    cli.add_argument(
        "--fetch", action="store_true", help="fetch missing pinned LoCoMo file"
    )
    opt = cli.parse_args()
    if opt.fetch:
        load(L, True)
    lock = HERE / "mini-v1.lock.json"
    if opt.action in ("simulate", "calibrate"):
        require(
            read(lock)["base"] == digest(HERE / "2026-12.lock.json"), "input lock drift"
        )
        for suite in SIZES:
            path = OUT / (suite + ".json")
            if opt.action == "calibrate":
                save(path, run(suite))
            data = read(path)
            require(
                [(r["key"], r["kind"], r["group"]) for r in data]
                == [(k, h, g) for k, h, g, q, d, t in pool(suite) if t],
                "different pool",
            )
            simulate(suite, data)
        return
    if opt.action == "run":
        panels = {s: draw(s, eligible(s), n) for s, n in MINI_SIZES.items()}
        locked = read(lock)
        for key, val in version(panels).items():
            if key != "samples":
                require(locked[key] == val, "source drift")
        require(
            all(fingerprint(ids) == locked["samples"][k] for k, ids in panels.items()),
            "sample drift",
        )
    else:
        panels = materialize()
        require(version(panels) == read(lock), "panel drift")
        save(OUT / "panels.json", panels)
        print("Verified", OUT / "panels.json")
        return
    lines = [
        "# KoKoRo · 固定小样本来源检索榜",
        "",
        "开发回归，非端到端问答。All@5 需找齐全部标注来源，Any@5 至少找到一条。S 按开发池题型加权，LoCoMo 为每段对话同配比的均值。",
        "",
        f"样本版本 {SEED} · 清单摘要 `{digest(lock)[:16]}`",
        "",
    ]
    from importlib.metadata import version as package_version

    record = {
        "python": sys.version,
        "dependencies": {
            k: package_version(k)
            for k in ["numpy", "ijson", "agentrecall-db", "rank-bm25"]
        },
        "panel": digest(lock),
        "code": {
            p.name: digest(p)
            for p in (
                HERE / "mini.py",
                HERE / "panels.py",
                HERE / "reproduce.py",
                HERE.parent / "src/kokoro/core/long_memory.py",
                HERE.parent / "src/kokoro/memory/retrieval.py",
            )
        },
    }
    for suite in SIZES:
        data = run(suite, set(panels[suite]))
        record[suite] = data
        lines += report(suite, data)
    path = OUT / "runs" / fingerprint(record)
    save(path / "scores.json", record)
    (path / "board.md").write_text("\n".join(lines))
    print("\n".join(lines))
    print(path)


if __name__ == "__main__":
    main()
