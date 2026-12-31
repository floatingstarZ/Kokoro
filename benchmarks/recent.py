"""Offline diagnostics on three December datasets. Never emit a shared overall score."""

import argparse
import re
from collections import Counter, defaultdict
from datetime import datetime

from check import HERE, digest, read, require, rows
from lab_sources import BASE, DSH, KIN, LOCK, SHARE, offline, save, source
from mini import METHODS, fingerprint
from panels import ordered

K = 5
OUT = BASE / "recent"
SEED = "recent-v1"
FROZEN = {
    DSH: "aec6d93ebfa816ad8c2e8de50d1d982a1a55a8339e3882053105116a12a5d731",
    KIN: "65658e8b79270cd0c6f28d6ca0a62b42d3bf8b517e3ef721c2972cf954d0013e",
    SHARE: "b55a3079196646910e25bab8d4dbc601f286394ca736a18872b43ef7d7bbc3ca",
}
CUTS = {"C1": 375, "C2": 944, "C3": 1396}


def choose(data, field, count):
    bins = defaultdict(list)
    for r in data:
        bins[r[field]].append(r["id"])
    return sorted(
        i for k in sorted(bins) for i in ordered(bins[k], SEED + "/" + field)[:count]
    )


def rank(method, question, docs):
    try:
        order = method(question, docs, K)
        require(
            len(set(order)) == len(order) <= K
            and all(type(i) == int and 0 <= i < len(docs) for i in order),
            "rank",
        )
        return order, None
    except Exception as exc:  # noqa: BLE001
        return [], type(exc).__name__


def tokens(t):
    zh = re.sub("[^一-鿿]", "", t)
    return set(re.findall("[a-z0-9]{2,}", t.lower())) | {
        zh[i : i + 2] for i in range(len(zh) - 1)
    }


def dsh_order(q, docs):
    bag = tokens(q)
    return sorted(
        range(len(docs)), key=lambda i: len(bag & tokens(docs[i])), reverse=True
    )


def covers(q, texts):
    norm = lambda t: re.sub(r"\s+", "", t).lower()
    joined = norm("".join(texts))
    return bool(texts) and all(norm(x) in joined for x in q["mustContain"])


def dsh(quick):
    folder = source(DSH)
    docs = [r["text"] for r in rows(folder / "data/corpus.jsonl")]
    items = list(rows(folder / "data/queries.jsonl"))
    require(
        len(docs) == 100 and len(items) == len({q["id"] for q in items}) == 37, "DSH"
    )
    sample = choose(items, "category", 2)
    reference = read(folder / "reports-baseline.json")
    items_out = []
    reciprocal = 0.0
    for q in items:
        order = dsh_order(q["question"], docs)
        hit = covers(q, [docs[i] for i in order[:K]])
        if hit:
            first = next(
                (i for i, j in enumerate(order, 1) if covers(q, [docs[j]])), None
            )
            if first:
                reciprocal += 1 / first
        items_out.append(
            {
                "id": q["id"],
                "category": q["category"],
                "scores": {"DSH": {"hit": int(hit), "rank": order[:K]}},
            }
        )
    total = sum(r["scores"]["DSH"]["hit"] for r in items_out)
    require(
        (total, round(reciprocal / 37, 4)) == (reference["hitAtK"], reference["mrr"]),
        "DSH drift",
    )
    result = []
    for q, row in zip(items, items_out, strict=True):
        if quick and q["id"] not in sample:
            continue
        for name, fn in METHODS.items():
            ids, error = rank(fn, q["question"], docs)
            row["scores"][name] = {
                "hit": int(covers(q, [docs[i] for i in ids])),
                "rank": ids,
                "error": error,
            }
        result.append(row)
    return sample, result


def history(messages, q):
    cutoff = datetime.fromisoformat(q["asked_at"])
    return [
        r
        for r in messages[: CUTS[q["checkpoint"]]]
        if datetime.fromisoformat(r["ts"]) < cutoff
    ]


def kin(quick):
    folder = source(KIN)
    for line in (folder / "hashes.sha256").read_text().splitlines():
        sha, file = line.split()
        if file.startswith("en/"):
            require(digest(folder / file) == sha, "kinmem digest")
    messages = list(rows(folder / "en/messages.jsonl"))
    qs = list(rows(folder / "en/questions.jsonl"))
    require(
        len(messages) == len({m["id"] for m in messages}) == 1396
        and len(qs) == len({q["id"] for q in qs}) == 80,
        "kinmem",
    )
    require(
        Counter(q["checkpoint"] for q in qs) == {"C1": 4, "C2": 34, "C3": 42},
        "checkpoints",
    )
    for q in qs:
        q["group"] = q["checkpoint"] + "/" + q["category"]
    sample = choose(qs, "group", 2)
    result = []
    for q in qs:
        hist = history(messages, q)
        docs = [m["text"] for m in hist]
        index = {m["id"]: i for i, m in enumerate(hist)}
        gold = {index[key] for key in q["evidence_ids"]}
        special = q.get("evidence_replies", [])
        for key in special:
            i = index[key]
            require(
                hist[i]["role"] == "user" and hist[i + 1]["role"] == "assistant",
                "reply",
            )
            gold.add(i + 1)
        if quick and q["id"] not in sample:
            continue
        kind = (
            "abstain"
            if q["abstain"]
            else "reply"
            if special
            else "over-k"
            if len(gold) > K
            else "direct"
        )
        require(kind == "abstain" or gold, "empty target")
        row = {
            "id": q["id"],
            "category": q["category"],
            "kind": kind,
            "group": q["group"],
            "n": len(docs),
            "targets": sorted(gold),
            "scores": {},
        }
        for name, fn in METHODS.items():
            ids, error = rank(fn, q["question"], docs)
            rec = {"rank": ids, "error": error}
            if kind == "abstain":
                rec["empty"] = int(not ids and error is None)
            else:
                rec["all"] = int(gold.issubset(ids))
                rec["any"] = int(bool(gold.intersection(ids)))
            row["scores"][name] = rec
        result.append(row)
    return sample, result


def sharing(quick):
    folder = source(SHARE)
    facts = list(rows(folder / "facts.jsonl"))
    people = list(rows(folder / "human-checked.jsonl"))
    require(
        Counter(f["label"] for f in facts)
        == {"private": 123, "shareable": 2161, "contested": 338},
        "judge counts",
    )
    require(
        Counter(f["label"] for f in people)
        == {"private": 84, "shareable": 193, None: 23},
        "human counts",
    )
    people_map = {p["id"]: p for p in people}
    indexed = {f["id"]: f for f in facts}
    require(
        len(people_map) == 300
        and len(indexed) == 2622
        and all(
            p["text"] == indexed[p["id"]]["text"]
            and p["judges_label"] == indexed[p["id"]]["label"]
            for p in people
        ),
        "unaligned labels",
    )
    groups = ordered({f["session"] for f in facts}, SEED + "/sessions")[:48]
    sample = sorted(r["id"] for r in facts if r["session"] in groups)
    rules = re.compile(
        r"\b(?:secret|private|salary|debt|therapy|diagnos\w*|medicat\w*|bank|password|divorce\w*|anxiety)\b",
        re.IGNORECASE,
    )
    result = []
    for r in facts:
        if quick and r["session"] not in groups:
            continue
        labels = {
            "judge": r["label"],
            "human": people_map.get(r["id"], {}).get("label", "unrated"),
        }
        scores = {}
        for name, shared in (
            ("share-all", True),
            ("block-all", False),
            ("words", not rules.search(r["text"])),
        ):
            scores[name] = {"shared": shared}
            for basis, label in labels.items():
                if label == "private":
                    scores[name][basis + "_leak"] = int(shared)
                if label == "shareable":
                    scores[name][basis + "_block"] = int(not shared)
        result.append(
            {"id": r["id"], "session": r["session"], "labels": labels, "scores": scores}
        )
    return sample, result


def summary(data):
    totals = defaultdict(Counter)
    for row in data:
        for name, values in row["scores"].items():
            counts = totals[name]
            counts["errors"] += int(bool(values.get("error")))
            for key, v in values.items():
                if key in ("error", "rank", "shared"):
                    continue
                counts[key] += v
                counts[key + "_n"] += 1
    return dict(totals)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--quick", action="store_true")
    args = cli.parse_args()
    offline()
    run = {
        "seed": SEED,
        "quick": args.quick,
        "code": {
            p.name: digest(p)
            for p in [
                HERE / "recent.py",
                HERE / "mini.py",
                HERE / "panels.py",
                HERE / "reproduce.py",
                HERE.parent / "src/kokoro/core/long_memory.py",
                HERE.parent / "src/kokoro/memory/retrieval.py",
            ]
        },
    }
    for name, fn in ((DSH, dsh), (KIN, kin), (SHARE, sharing)):
        sample, data = fn(args.quick)
        pick = [r for r in data if r["id"] in sample]
        require(len(sample) == len(pick) == len(set(sample)), "sample mismatch")
        require(fingerprint(sample) == FROZEN[name], "sample digest")
        entry = {
            "revision": LOCK[name]["revision"],
            "sample": sample,
            "digest": fingerprint(sample),
            "rows": data,
            "summary": summary(data),
            "quick": summary(pick),
        }
        run[name] = entry
        print(
            name, len(data), len(sample), entry["digest"], entry["summary"], flush=True
        )
        if name == KIN:
            for label in ("direct", "reply", "over-k", "abstain"):
                print(
                    label, summary([r for r in data if r["kind"] == label]), flush=True
                )
    path = OUT / (fingerprint(run) + ".json")
    save(path, run)
    print(path)


if __name__ == "__main__":
    main()
