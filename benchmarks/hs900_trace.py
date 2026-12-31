"""Cross-check selected facts, their Retain origins, native budgets and retrieval arms offline."""

# ruff: noqa: E402
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys
import os

import toktok

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs900_common import D, TOTAL, load_inputs, read, filehash, save, sha
from hs900_audit import LANES, csv_out


def records(path):
    with path.open(newline="") as f:
        yield from csv.DictReader(f)


def lineage(bank):
    folder = D / "banks" / bank
    origins = {}
    for p in sorted((folder / "retain").glob("*.json")):
        batch = read(p)
        for j, items in enumerate(batch["ids"], start=batch["start"] + 1):
            for item in items:
                assert item not in origins
                origins[item] = (f"S{j:05d}", batch["scope"])
    return origins


def audit(partial):
    manifest = load_inputs()
    folder = D / ("ops/partial" if partial else "audit/native")
    native = read(folder / "native.json")
    assert native["manifest"] == manifest["summary"]
    for name, expected in native["ledgers"].items():
        assert filehash(folder / (name + ".csv")) == expected
    prefixes = defaultdict(list)
    views = {}
    for z in records(folder / "views.csv"):
        views[z["bank"], int(z["index"])] = int(z["units"])
    origins = {}
    table = []
    items = []
    stats = {s: Counter() for s in TOTAL}
    for x in records(folder / "queries.csv"):
        s, k, bank, i = x["suite"], x["qid"], x["bank"], int(x["view"])
        if bank not in origins:
            origins[bank] = lineage(bank)
        prefixes[x["prefix"]].append((s, bank, i))
        file = D / "banks" / bank / f"view-{i:03}" / "recall" / (k + ".json")
        assert filehash(file) == x["recall_sha"]
        data = read(file)["data"]
        tr = data["trace"]
        phases = {row["phase_name"]: row for row in tr["summary"]["phase_metrics"]}
        raw = phases["parallel_retrieval"]["details"]
        for lane in LANES:
            assert raw[lane + "_count"] == int(x[lane] or 0)
        assert phases["rrf_merge"]["details"]["candidates_merged"] == int(x["fused"])
        filt = phases["token_filtering"]["details"]
        facts = data["results"]
        n = len(facts)
        lengths = (
            toktok.batch_count([r["text"] for r in facts], "o200k_base", threads=1)
            if n
            else []
        )
        assert sum(lengths) == filt["tokens_used"] <= filt["max_tokens"] == 4096
        assert (
            filt["results_selected"]
            == n
            == int(x["final"])
            == tr["summary"]["results_returned"]
        )
        assert tr["summary"]["budget_used"] + tr["summary"]["budget_remaining"] == 300
        reason = (
            "no_facts"
            if views[bank, i] == 0
            else "no_candidates"
            if not int(x["fused"])
            else "filtered"
        )
        reason = reason if not n else ""
        used = Counter()
        unique = Counter()
        merged = {v["node_id"]: v for v in tr["rrf_merged"]}
        ranks = {v["node_id"]: v for v in tr["reranked"]}
        for j, (fact, size) in enumerate(zip(facts, lengths, strict=True), 1):
            fid = fact["id"]
            doc, scope = origins[bank][fid]
            assert doc == fact["document_id"] and int(doc[1:]) <= int(x["docs"])
            lanes = {
                a.removesuffix("_rank"): rank
                for a, rank in merged[fid]["source_ranks"].items()
            }
            assert lanes and lanes.keys() <= set(LANES)
            used.update(lanes.keys())
            if len(lanes) == 1:
                unique.update(lanes.keys())
            items.append(
                dict(
                    suite=s,
                    qid=k,
                    bank=bank,
                    view=i,
                    position=j,
                    fact_id=fid,
                    document_id=doc,
                    scope=scope,
                    fact_type=fact["fact_type"],
                    text_sha=sha(fact["text"].encode()),
                    tokens=size,
                    **{a: lanes.get(a) for a in LANES},
                    rrf_rank=merged[fid]["final_rrf_rank"],
                    rrf_score=merged[fid]["rrf_score"],
                    rerank_rank=ranks[fid]["rerank_rank"],
                    rerank_score=ranks[fid]["rerank_score"],
                )
            )
        entry = dict(
            suite=s,
            qid=k,
            bank=bank,
            view=i,
            prefix=x["prefix"],
            facts_in_view=views[bank, i],
            selected=n,
            fact_tokens=filt["tokens_used"],
            truncated=filt["truncated"],
            empty_reason=reason,
            **{a: used[a] for a in LANES},
            **{a + "_only": unique[a] for a in LANES},
            parallel_seconds=phases["parallel_retrieval"]["duration_seconds"],
            reranking_seconds=phases["reranking"]["duration_seconds"],
            total_seconds=x["elapsed"],
            recall=x["recall_sha"],
        )
        table.append(entry)
        stat = stats[s]
        stat.update(
            {
                k: entry[k]
                for k in [
                    "selected",
                    "fact_tokens",
                    "truncated",
                    *LANES,
                    *(a + "_only" for a in LANES),
                ]
            }
        )
        stat["questions"] += 1
        if reason:
            stat[reason] += 1
        stat["max_fact_tokens"] = max(stat["max_fact_tokens"], entry["fact_tokens"])
    repeats = []
    for prefix, instances in prefixes.items():
        distinct = Counter(instances)
        if len(distinct) < 2:
            continue
        # In this panel SH and MH have identical text but require separate reset stores.
        assert set(s for s, bank, i in distinct) == {"mab"}
        repeats.append(
            dict(
                prefix=prefix,
                stores=[
                    dict(suite=s, bank=b, view=i, n=n)
                    for (s, b, i), n in sorted(distinct.items())
                ],
            )
        )
    assert len(table) == sum(native["counts"].values())
    if not partial:
        assert len(table) == 900 and len(views) == 309
        assert len(repeats) == 1 and len(prefixes) == 308
    csv_out(folder / "selected.csv", items, update=partial)
    csv_out(folder / "budgets.csv", table, update=partial)
    out = dict(
        panel=manifest["summary"],
        by_suite=stats,
        views=len(views),
        prefixes=len(prefixes),
        same_text_across_resets=repeats,
        items=len(items),
        questions=len(table),
        selected_sha=filehash(folder / "selected.csv"),
        budgets_sha=filehash(folder / "budgets.csv"),
    )
    save(folder / "trace.json", out, update=partial)
    print(
        "Verified selected facts",
        len(items),
        "questions",
        len(table),
        "unique text prefixes",
        len(prefixes),
        "facts truncated",
        sum(z["truncated"] for z in table),
        "empty",
        Counter(z["empty_reason"] for z in table if not z["selected"]),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    os.umask(0o077)
    audit(p.parse_args().partial)
