"""Offline Mini200-Hard v1 selection, baseline replay and ID resolution.

Python >=3.11. The sealed pool holds positional eligibility, not queries or labels.
No network, model calls, raw text export or automatic resampling.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
SUITES = ("long", "locomo", "replay", "beam", "life")
SIZES = {"train": 10, "val": 10, "test": 20, "fresh": 10}
HARD = {"train": 8, "val": 6, "test": 12, "fresh": 0}
# Reserve distinct identities for transfer before looking up hardness.
USERS = {
    "locomo": (2, 2, 4, 2),
    "replay": (7, 8, 12, 10),
    "beam": (4, 4, 5, 7),
    "life": (2, 2, 4, 2),
}
PROBES = ("workspace", "dense15", "F8")
REFERENCES = ("none", "rawrag", "mem0", "upstream", "native", "W2", "AM8", "Spec")
LEDGERS = ("baselines.csv.gz", "file-memory.csv.gz")
MEMBER_FIELDS = ("split", "suite", "key", "history", "group", "sample")
LOCKED = (
    "panel.py",
    "score.py",
    "long-groups.json",
    "panel.csv",
    "pool.json",
    "baselines.csv",
    "../results/datasets.json",
    "../mini700.lock.json",
    *("../results/" + n for n in LEDGERS),
)

SEED = "KoKoRo/mini200-hard/v1/20261231"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def digest(*parts):
    return sha(
        json.dumps([SEED, *parts], ensure_ascii=False, separators=(",", ":")).encode()
    )


def load(p):
    return json.loads(p.read_bytes())


def table(rows, fields):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def public_id(s, raw):
    # Match benchmarks/memory_release.py, without importing the publication stack.
    return "life-" + sha(raw.encode())[:24] if s == "life" else raw


def ledger(methods):
    """Address committed v039 rows by the fingerprint of (suite, public ID)."""
    result = {m: {} for m in methods}
    for name in LEDGERS:
        with gzip.open(RESULTS / name, "rt", encoding="utf-8", newline="") as src:
            for r in csv.DictReader(src):
                m, s = r["method"], r["suite"]
                if (
                    m not in result
                    or s not in SUITES
                    or r.get("study", "dev") not in ("dev", "test")
                ):
                    continue
                key = digest("question", s, r["qid"])
                require(key not in result[m], f"duplicate key in {m}")
                require(0 <= float(r["score"]) <= 1, f"missing or invalid score in {m}")
                result[m][key] = r
    for m, lane in result.items():
        counts = Counter(r["suite"] for r in lane.values())
        require(counts == {s: 140 for s in SUITES}, f"incomplete v039 ledger for {m}")
    return result


def difficulty():
    rows = ledger(PROBES)
    first = rows[PROBES[0]]
    require(
        all(set(rows[m]) == set(first) for m in PROBES), "mismatched screening sets"
    )
    require(
        not any(float(t["invalid"]) for lane in rows.values() for t in lane.values()),
        "invalid screening row",
    )
    return {k: 1 - fmean(float(rows[m][k]["score"]) for m in PROBES) for k in first}


def questions(root, suite):
    ds = load(RESULTS / "datasets.json")[suite]
    entry = next(v for v in ds["files"] if v["name"] == "queries.json.gz")
    rel = entry["url"].split("/blob/" + ds["revision"] + "/")[1]
    path = root / rel
    if path.is_file():
        raw = path.read_bytes()
    else:
        require(
            (root / "HEAD").is_file() and (root / "objects").is_dir(),
            f"expected AMB tree or bare Git mirror, missing {rel}",
        )
        raw = subprocess.check_output(
            [
                "git",
                "--git-dir",
                str(root.resolve()),
                "show",
                ds["revision"] + ":" + rel,
            ],
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
        )
    require(sha(raw) == entry["sha256"], f"wrong query snapshot for {suite}")
    return json.loads(gzip.decompress(raw))


@dataclass(frozen=True)
class Item:
    pos: int
    key: str
    history: str
    group: str
    wording: str
    stem: str
    bucket: str


def metadata(root, suite, mask):
    rows = questions(root, suite)
    require(
        len(rows) == len(mask) and set(mask) <= set("-DEF"), "invalid eligibility map"
    )
    for i, (q, flag) in enumerate(zip(rows, mask, strict=True)):
        if flag == "-":
            continue
        meta = q["meta"]
        group = (
            meta.get("question_type")
            or meta.get("category")
            or meta["question_category"]
        )
        text = (meta.get("retrieval_query") or q["query"]).split(
            "Now Answer the Question:"
        )[-1]
        word = re.sub(r"\W+", "", text.casefold())
        require(word and group, "missing question metadata")
        yield Item(
            i,
            digest("question", suite, public_id(suite, q["id"])),
            digest("user", suite, q["user_id"])[:24],
            str(group),
            digest("query", word),
            digest("stem", suite, q["id"].removesuffix("_abs")),
            flag,
        )


def partitions(s, rows):
    if s == "long":
        return {
            p: [x for x in rows if x.bucket == b]
            for p, b in zip(SIZES, "DEEF", strict=True)
        }
    owners = {b: {x.history for x in rows if x.bucket == b} for b in "DEF"}
    train, pool = owners["D"], owners["E"]
    ntrain, nval, ntest, nfresh = USERS[s]
    require(
        not train & pool
        and len(train) == ntrain
        and len(pool) == nval + ntest + nfresh,
        s + " history count",
    )
    available = Counter(x.history for x in rows if x.bucket == "F")
    # Prefer groups that can actually supply enough unused questions.
    fresh = set(
        sorted(
            pool,
            key=lambda u: (
                -min(available[u], math.ceil(10 / nfresh)),
                digest("fresh", u),
            ),
        )[:nfresh]
    )
    require(fresh <= owners["F"], s + " missing fresh histories")
    left = pool - fresh
    ordered = sorted(left, key=lambda u: digest("partition", u))
    val = set(ordered[:nval])
    if s == "beam":
        # Prefer coverage of all ten skills in both held-out splits.
        def quality(choice):
            counts = Counter(
                (x.group, x.history in choice) for x in rows if x.history in left
            )
            coverage = sum(
                min(n, 1 if is_val else 2) for (_, is_val), n in counts.items()
            )
            return -coverage, digest("balance", choice)

        val = set(min(combinations(ordered, nval), key=quality))
    groups = {"train": train, "val": val, "test": left - val, "fresh": fresh}
    return {
        p: [
            x
            for x in rows
            if x.history in users and (x.bucket == "F") == (p == "fresh")
        ]
        for p, users in groups.items()
    }


def pick(s, split, pool, loss):
    n = SIZES[split]
    # Spread difficulty over types and histories. Hash is the last tie-break.
    types = Counter()
    users = Counter()
    desired = math.ceil(n / max(1, len({x.history for x in pool})))
    limit = math.ceil(1.5 * n / max(1, len({x.group for x in pool})))
    out = []
    for i in range(n):
        hard = i < HARD[split]

        def priority(x, hard=hard):
            a, b = types[x.group], users[x.history]
            return (
                not loss[x.key] if hard and s != "beam" else False,
                a if s == "beam" else int(a >= limit),
                int(b >= desired),
                -loss[x.key] if hard else 0,
                b if split == "fresh" else a,
                a,
                b,
                digest("tie", split, x.key),
            )

        if not pool:
            return []
        x = min(pool, key=priority)
        out.append((x, "hard" if hard and loss[x.key] > 0 else "coverage"))
        types[x.group] += 1
        users[x.history] += 1
        pool = [v for v in pool if x.wording != v.wording and x.stem != v.stem]
    return out


def long_partitions(pools, loss, conflicts):
    """Jointly reserve hard slots. A single popular distractor can exclude many rows."""

    # Fresh selection depends only on question types, counts and conflicts.
    def room(batch):
        blocked = set().union(*(conflicts[x.pos] for x in batch))
        sizes = [sum(x.pos not in blocked for x in pools[t]) for t in ("train", "test")]
        return len({x.group for x in batch}), sum(sizes), min(sizes)

    fresh = [
        (x, "coverage")
        for x in max(combinations(pools["fresh"], SIZES["fresh"]), key=room)
    ]
    block = set().union(*(conflicts[x.pos] for x, _ in fresh))
    coll = {
        p: [x for x in pools[p] if x.pos not in block] for p in ("train", "val", "test")
    }
    # Try reproducible priority orders using only the three fixed screeners.
    # First meet hardness quotas across splits, then prefer breadth and difficulty.
    best = None
    for j in range(96):
        pool = coll.copy()
        seen = {p: Counter() for p in coll}
        schedules = {p: [] for p in coll}
        for hard in [True, False]:
            queue = sorted(
                (digest("order", j, p, i), p)
                for p in coll
                for i in range(HARD[p] if hard else SIZES[p] - HARD[p])
            )
            for _, p in queue:

                def priority(x, hard=hard, pool=pool, p=p, seen=seen, j=j):
                    impact = sum(
                        bool(loss[z.key]) if hard else 1
                        for t in pool
                        if t != p
                        for z in pool[t]
                        if z.pos in conflicts[x.pos]
                    )
                    return (
                        not loss[x.key] if hard else False,
                        seen[p][x.group] >= math.ceil(SIZES[p] / 3),
                        0 if hard else seen[p][x.group],
                        impact * (j % 4),
                        -loss[x.key] if hard else 0,
                        seen[p][x.group],
                        digest("tie", j, p, x.key),
                    )

                if not pool[p]:
                    break
                x = min(pool[p], key=priority)
                seen[p][x.group] += 1
                schedules[p].append((x, "hard" if hard and loss[x.key] else "coverage"))
                for t, old in pool.items():
                    pool[t] = [
                        z
                        for z in old
                        if z.stem != x.stem
                        and z.wording != x.wording
                        and (t == p or z.pos not in conflicts[x.pos])
                    ]
        if any(len(schedules[p]) != SIZES[p] for p in coll):
            continue
        count = [sum(tag == "hard" for _, tag in schedules[p]) / HARD[p] for p in coll]
        quality = (
            min(count),
            sum(count),
            min(map(len, seen.values())),
            sum(map(len, seen.values())),
            sum(
                loss[x.key] for v in schedules.values() for x, tag in v if tag == "hard"
            ),
        )
        if best is None or quality > best[0]:
            best = quality, dict(fresh=fresh, **schedules)
    require(best is not None, "no complete LongMemEval partition")
    return best[1]


def select(root):
    meta = load(HERE / "pool.json")
    require(meta["seed"] == SEED, "seed mismatch")
    require(
        {s: dict(Counter(mask)) for s, mask in meta["mask"].items()} == meta["counts"],
        "eligibility count mismatch",
    )
    loss = difficulty()
    conflicts = defaultdict(set)
    for a, b in meta["long_same_session"]:
        conflicts[a].add(b)
        conflicts[b].add(a)
    result = []
    for s in SUITES:
        rows = list(metadata(root, s, meta["mask"][s]))
        require(
            all((x.key in loss) == (x.bucket != "F") for x in rows),
            "Fresh vs Mini overlap",
        )
        pools = partitions(s, rows)
        long_plan = long_partitions(pools, loss, conflicts) if s == "long" else None
        blocked = set()
        used = set()
        for split in ("fresh", "train", "val", "test"):
            available = [
                x
                for x in pools[split]
                if x.wording not in used
                and x.stem not in used
                and (s != "long" or x.pos not in blocked)
            ]
            chosen = long_plan[split] if long_plan else pick(s, split, available, loss)
            require(
                all(x in available for x, _ in chosen), "history or wording collision"
            )
            require(
                len(chosen) == SIZES[split],
                f"insufficient candidates {s} {split} ({len(available)})",
            )
            for x, why in chosen:
                used.update([x.wording, x.stem])
                if s == "long":
                    blocked.update(conflicts[x.pos])
                result.append(
                    {
                        "split": split,
                        "suite": s,
                        "key": x.key,
                        "history": x.history,
                        "group": x.group,
                        "sample": why,
                    }
                )
    return sorted(
        result,
        key=lambda r: (
            list(SIZES).index(r["split"]),
            SUITES.index(r["suite"]),
            r["key"],
        ),
    )


def verify_members(m):
    require(
        len(m) == 250 and len({x["key"] for x in m}) == 250, "expected 250 unique keys"
    )
    counts = Counter((x["split"], x["suite"]) for x in m)
    require(
        counts == {(p, s): n for p, n in SIZES.items() for s in SUITES},
        "missing or extra split rows",
    )
    owner = {}
    for x in m:
        require(
            tuple(x) == MEMBER_FIELDS
            and x["group"]
            and re.fullmatch(r"[a-f0-9]{24}", x["history"]),
            "bad member schema",
        )
        k = (x["suite"], x["history"])
        require(
            owner.setdefault(k, x["split"]) == x["split"],
            "history reused between splits",
        )
        require(x["sample"] in ("hard", "coverage"), "unrecognized selection rule")
        require(re.fullmatch("[a-f0-9]{64}", x["key"]) is not None, "bad key")
    for s, expected in USERS.items():
        counts = tuple(
            sum(u == s and p == w for (u, _), p in owner.items()) for w in SIZES
        )
        require(counts == expected, f"{s}: history counts changed")
    require(
        Counter(x["split"] for x in m if x["sample"] == "hard")
        == {"train": 39, "val": 30, "test": 58},
        "hard slots changed",
    )
    for name, size in SIZES.items():
        require(
            len(
                {x["history"] for x in m if x["suite"] == "long" and x["split"] == name}
            )
            == size,
            "LongMemEval history collision",
        )
    return Counter(owner.values())


def summaries(m):
    verify_members(m)
    lanes = ledger(REFERENCES)
    selected = {r["key"] for r in m if r["split"] != "fresh"}
    withheld = {r["key"] for r in m if r["split"] == "fresh"}
    for name, lane in lanes.items():
        require(
            selected <= lane.keys() and not (withheld & lane.keys()),
            "wrong membership in " + name,
        )
        groups = defaultdict(set)
        for row in m:
            key = row["key"]
            if key in selected:
                record = lane[key]
                require(record["suite"] == row["suite"], "suite mismatch")
                groups[(record["suite"], record["history"])].add(row["split"])
        require(
            all(len(sets) == 1 for sets in groups.values()),
            "history collision in " + name,
        )
    out = []
    for split in ("train", "val", "test", "mini200"):
        subset = [
            r for r in m if r["split"] != "fresh" and split in (r["split"], "mini200")
        ]
        for name, lane in lanes.items():
            rr = [lane[x["key"]] for x in subset]
            scores = {
                s: 100 * fmean(float(r["score"]) for r in rr if r["suite"] == s)
                for s in SUITES
            }
            # Original scores, including any original zeros. Never filter on outcome.
            out.append(
                dict(
                    split=split,
                    method=name,
                    n=len(rr),
                    invalid=sum(int(float(r["invalid"])) for r in rr),
                    index=f"{fmean(scores.values()):.6f}",
                    **{s: f"{v:.6f}" for s, v in scores.items()},
                    memory_tokens=f"{fmean(int(r['memory_tokens']) for r in rr):.2f}",
                )
            )
    return table(out, tuple(out[0]))


def audit_long(path, amb):
    pool = load(HERE / "pool.json")
    raw = path.read_bytes()
    require(sha(raw) == pool["long_sha256"], "LongMemEval clean source changed")
    by_id = {}
    for case in json.loads(raw):
        rows = case["haystack_sessions"]
        texts = {
            sha(
                json.dumps(
                    [(msg["role"], msg["content"].strip()) for msg in sess],
                    ensure_ascii=False,
                ).encode()
            )
            for sess in rows
        }
        by_id[case["question_id"]] = texts | set(case["haystack_session_ids"])
    refs = questions(amb, "long")
    h = {
        i: by_id[x["id"]] for i, x in enumerate(refs) if pool["mask"]["long"][i] != "-"
    }
    edges = [[i, j] for i, j in combinations(h, 2) if h[i] & h[j]]
    require(
        edges == pool["long_same_session"],
        "LongMemEval session collision list mismatch",
    )


def long_groups(amb, members):
    """Connect selected histories that share a complete session, even indirectly."""
    pool = load(HERE / "pool.json")
    selected = {r["history"] for r in members if r["suite"] == "long"}
    by_pos = {
        x.pos: x.history
        for x in metadata(amb, "long", pool["mask"]["long"])
        if x.history in selected
    }
    roots = {x: x for x in selected}
    for a, b in pool["long_same_session"]:
        if a in by_pos and b in by_pos:
            left, right = roots[by_pos[a]], roots[by_pos[b]]
            for k, v in roots.items():
                if v in (left, right):
                    roots[k] = min(left, right)
    return roots


def frozen():
    files = load(HERE / "lock.json")
    require(files["seed"] == SEED, "wrong seed")
    require(set(files["sha256"]) == set(LOCKED), "unexpected or missing locked files")
    for rel, expected in files["sha256"].items():
        require(sha((HERE / rel).read_bytes()) == expected, f"checksum mismatch: {rel}")
    with (HERE / "panel.csv").open(encoding="utf-8", newline="") as data:
        rows = list(csv.DictReader(data))
    verify_members(rows)
    groups = load(HERE / "long-groups.json")
    owner = {r["history"]: r["split"] for r in rows if r["suite"] == "long"}
    require(
        groups.keys() == owner.keys()
        and all(owner.get(v) == owner[k] and groups[v] == v for k, v in groups.items()),
        "bad LongMemEval clusters",
    )
    return rows


def check(amb=None, raw=None):
    m = frozen()
    require((HERE / "baselines.csv").read_bytes() == summaries(m), "baseline mismatch")
    info = verify_members(m)
    require(not set(PROBES) & set(REFERENCES), "selector in references")
    loss = difficulty()
    dev = [loss[r["key"]] for r in m if r["split"] != "fresh"]
    require(
        all(loss[r["key"]] > 0 for r in m if r["sample"] == "hard"),
        "no loss on labeled hard slot",
    )
    print(
        f"Screening loss Mini200 {100 * fmean(dev):.4f}% vs core 700 {100 * fmean(loss.values()):.4f}%"
    )
    if amb:
        require(select(amb) == m, "selection mismatch")
        require(
            load(HERE / "long-groups.json") == long_groups(amb, m),
            "LongMemEval cluster mismatch",
        )
        if raw:
            audit_long(raw, amb)
    print("OK 250 questions, 200 x 8 historical scores, 0 Fresh scores")
    print(
        ", ".join(
            f"{p} {n * 5} questions / {info[p]} histories" for p, n in SIZES.items()
        )
    )
    if amb:
        print("OK five pinned AMB query files and deterministic selection")
    if raw:
        print("OK LongMemEval session IDs and exact normalized conversation content")


def keys(split, amb=None):
    """Resolve only the chosen partition. No reference answers or scores."""
    target = {r["key"]: r for r in frozen() if r["split"] == split}
    ids = {}
    if amb:
        for s in SUITES:
            for q in questions(amb, s):
                k = digest("question", s, public_id(s, q["id"]))
                if k in target:
                    require(k not in ids, "duplicate upstream question")
                    ids[k] = q["id"]
    else:
        require(
            split != "fresh",
            "fresh requires --amb and the independent evaluation environment",
        )
        for s, group in load(HERE.parent / "mini700.lock.json")["panels"].items():
            for qid in group["ids"]:
                k = digest("question", s, public_id(s, qid))
                if k in target:
                    ids[k] = qid
    require(set(ids) == set(target), "incomplete index")
    return [{"suite": r["suite"], "key": k, "qid": ids[k]} for k, r in target.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    verify = cmd.add_parser(
        "check", help="Verify sealed membership and recompute all historical aggregates"
    )
    verify.add_argument(
        "--amb", type=Path, help="Rebuild from pinned local AMB data root or Git mirror"
    )
    verify.add_argument(
        "--long-raw",
        type=Path,
        help="Cross-check LongMemEval session conflicts with --amb",
    )
    ids = cmd.add_parser(
        "ids", help="Emit local source IDs as JSONL for a split-isolated evaluator only"
    )
    ids.add_argument("split", choices=SIZES)
    ids.add_argument(
        "--amb", type=Path, help="Local AMB root or Git mirror, required for Fresh50"
    )
    args = parser.parse_args()
    if args.command == "ids":
        for item in keys(args.split, args.amb):
            print(json.dumps(item, ensure_ascii=False))
    else:
        if args.long_raw and not args.amb:
            parser.error("--long-raw requires --amb")
        check(args.amb, args.long_raw)


if __name__ == "__main__":
    main()
