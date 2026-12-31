"""Audit the public LongMemOS verdicts and invoke GrepMem's fixed search tool offline."""

import argparse
import ast
import hashlib
import re
import time
from collections import Counter

from check import HERE, digest, download, read, require, rows
from components import select
from lab_sources import BASE, offline, save
from mini import MINI_SIZES, eligible, fingerprint
from panels import L, S, load

ROOT = BASE.parent / "fresh"
LOCK = read(HERE / "fresh.lock.json")


def verify(fetch):
    for name, meta in LOCK["artifacts"].items():
        for file, expected in meta["files"].items():
            dest = ROOT / name / file
            require(dest.resolve() == dest and dest.is_relative_to(ROOT), "unsafe path")
            if fetch and not dest.exists():
                download(meta, file, dest, expected)
            require(digest(dest) == expected, "file drift: " + file)


def audit():
    folder = ROOT / "LongMemOS/public-audit-kit/longmemeval"
    run = read(folder / "RUN_LOCK.sanitized.json")
    aggregates = read(folder / "FINAL_REPORT.sanitized.json")["aggregates"]
    data = list(rows(folder / "predictions_and_judgments.sanitized.jsonl"))
    require(len(data) == 1000, "wrong census")
    scores = {}
    local_ids = {
        row["question_id"] for row in read(load(S) / "longmemeval_s_cleaned.json")
    }
    for split in "SM":
        sample = [r for r in data if r["split"] == split]
        ids = sorted(r["item_id"] for r in sample)
        require(
            len(ids) == len(set(ids)) == 500 and set(ids) == local_ids,
            "incomplete split or ID drift",
        )
        require(
            hashlib.sha256(("\n".join(ids) + "\n").encode()).hexdigest()
            == run["identity_commitments"][split],
            "wrong ids",
        )
        require(
            all(
                type(r["judge_verdict"]) is bool
                and r["judge_score"] == int(r["judge_verdict"])
                and r["judge_model"] == run["judge_model"]
                for r in sample
            ),
            "invalid verdict",
        )
        hits = sum(r["judge_verdict"] for r in sample)
        pct = hits * 100 / len(ids)
        report = next(r for r in aggregates if r["group"] == ["split", split])
        require(
            (hits, pct, len(ids))
            == (report["passed"], report["pass_pct"], report["n"]),
            "report drift",
        )
        scores["audit" + split] = [pct, hits, len(ids)]
    return scores


def grep_tool():
    path = ROOT / "GrepMem/agents/common.py"
    names = {"truncate", "_as_int", "_source_kind", "_clip", "grep_history", "_grep"}
    require(
        digest(path) == LOCK["artifacts"]["GrepMem"]["files"]["agents/common.py"],
        "unreviewed source",
    )
    tree = ast.parse(path.read_text())
    tree.body = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names
    ]
    require(len(tree.body) == len(names), "grep functions missing")
    # Reviewed functions only. Do not import network clients, policies, or environment overrides.
    env = {
        "Counter": Counter,
        "re": re,
        "time": time,
        "_regex": None,
        "MAX_TOOL_CHARS": 40000,
        "GREP_CHARS": 6000,
        "GREP_MAX_MATCHES": 30,
        "GREP_LINE_CHARS": 300,
        "GREP_MAX_CONTEXT": 3,
        "GREP_TIMEOUT": 10.0,
    }
    exec(compile(tree, str(path), "exec"), env)  # noqa: S102 - six pinned, reviewed functions only
    grep = env["grep_history"]
    docs = ["[step 0]\nXyz", "[tool grep_history(xyz)]\nxyz", "[step 2]\nXYZ"]
    for offset, i in enumerate([0, 2]):
        out = grep(docs, "xyz", max_matches=1, offset=offset)
        require(
            out.startswith("2 matching line(s)")
            and f"== [step {i}]" in out
            and out.count("== [") == 1,
            "upstream probe",
        )
    require(grep(docs, "notfound").startswith("No matches"), "false positive")
    return grep


def rank(grep, q, docs):
    terms = list(dict.fromkeys(re.findall(r"\b[a-z0-9]{4,}\b", q.lower())))
    df = Counter()
    for doc in docs:
        df.update(set(re.findall(r"\b[a-z0-9]{4,}\b", doc.lower())).intersection(terms))
    chosen = sorted((w for w in terms if df[w]), key=lambda w: (df[w], -len(w)))[:2]
    if not chosen:
        return []
    pattern = r"\b(?:" + "|".join(map(re.escape, chosen)) + r")\b"
    out = grep(
        [f"[step {i}]\n{text}" for i, text in enumerate(docs)],
        pattern,
        max_matches=5,
        context_lines=0,
    )
    require(not out.startswith("Error:"), "grep error")
    ids = list(map(int, re.findall(r"^== \[step (\d+)\]$", out, re.MULTILINE)))
    require(
        len(set(ids)) == len(ids) <= 5 and all(i < len(docs) for i in ids),
        "invalid positions",
    )
    return ids


def mini_run(grep):
    scores = {}
    signatures = {}
    for suite, key in ((S, "s"), (L, "l")):
        cases = select(suite)
        require(len(cases) == MINI_SIZES[suite], "wrong panel")
        pool = Counter(r["kind"] for r in eligible(suite))
        counts = Counter(r[1] for r in cases)
        hits = Counter()
        means = Counter()
        ranks = {}
        for qid, kind, _, q, docs, gold in cases:
            ids = rank(grep, q, docs)
            ranks[qid] = ids
            w = (
                pool[kind] / pool.total() / counts[kind]
                if suite == S
                else 1 / len(cases)
            )
            for label, hit in [
                ("All", gold.issubset(ids)),
                ("Any", bool(gold.intersection(ids))),
            ]:
                hits[label] += hit
                means[label] += 100 * w * hit
        for label in hits:
            scores[key + label] = [round(means[label], 6), hits[label], len(cases)]
        signatures[suite] = fingerprint(ranks)
        print(suite, Counter(map(len, ranks.values())), signatures[suite])
        save(ROOT / (key + ".json"), ranks)
    return scores, signatures


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    verify(cli.parse_args().fetch)
    offline()
    public = audit()
    print(public)
    tool = grep_tool()
    scores, signatures = mini_run(tool)
    results = {"scores": {"longmemos": public, "grepmem": scores}, "ranks": signatures}
    print(results)
    require(all(LOCK.get(k) == v for k, v in results.items()), "unverified results")
    save(ROOT / "scores.json", results)
