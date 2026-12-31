"""Offline PersonaMem-v2 retrieval for the clean Codex reader. Never loads judge data."""

import argparse
import hashlib
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from time import perf_counter

import numpy as np
from check import HERE, digest, read, require
from lab_sources import BASE, LOCK, offline, save
from mini import METHODS

PANEL = BASE / "qa/blind/panel.json"
PANEL_SHA = "e204503941d3ffe11af4ab04cdb41c5e2144674e89269ddde5275f4cb03b83d5"
OUTPUT = BASE.parent / "codex-lab/retrievers"
ARMS = {
    "workspace": "KoKoRo Workspace lexical without embeddings, in-memory AgentRecall",
    "bm25": "BM25Okapi with original LongMemEval space splitting",
    "rrf": "Hindsight RRF component only: MiniLM + BM25 top 10 each, no native retain/recall",
}


def panel():
    require(PANEL.resolve() == PANEL, "unsafe blind panel path")
    data = read(PANEL)
    canonical = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    require(hashlib.sha256(canonical.encode()).hexdigest() == PANEL_SHA, "panel drift")
    selected = {k: q for k, q in data["questions"].items() if "choices" in q}
    require(
        len(selected) == len({q["history"] for q in selected.values()}) == 14, "sample"
    )
    cases = {}
    for key, q in sorted(selected.items()):
        history = data["histories"][q["history"]]
        require(all(t["role"] in ("user", "assistant") for t in history), "role")
        cases[key] = (q["question"], [t["content"] for t in history])
    return cases


def spec(arm):
    src = [
        HERE / f
        for f in (
            "codex_retrievers.py",
            "mini.py",
            "reproduce.py",
            "lab_sources.py",
            "check.py",
        )
    ]
    deps = ["numpy", "rank-bm25", "agentrecall-db"]
    if arm == "workspace":
        src += [
            HERE.parent / "src/kokoro" / f
            for f in ("memory/retrieval.py", "core/long_memory.py")
        ]
    if arm == "rrf":
        deps += ["scikit-learn", "tokenizers", "onnxruntime"]
        src += [HERE / "lab_methods.py"]
    return {
        "arm": arm,
        "scope": ARMS[arm],
        "python": platform.python_version(),
        "versions": {pkg: version(pkg) for pkg in deps},
        "sources": {str(p.relative_to(HERE.parent)): digest(p) for p in src},
        "upstream": {k: LOCK[k] for k in ("hindsight", "mini-lm", "RAW-RAG")}
        if arm == "rrf"
        else {},
        "panel": PANEL_SHA,
        "panel_file": digest(PANEL),
        "query": "question only",
        "units": "0-based original user+assistant turns, role-free scoring",
        "limit": 5,
    }


def run(arm, cases, repeat):
    conf = spec(arm)
    path = OUTPUT / f"{arm}.json"
    log = OUTPUT / f"{arm}.receipt.json"
    require(all(p.resolve() == p for p in (path, log)), "unsafe output")
    if log.exists():
        receipt = read(log)
        require(
            receipt["spec"] == conf and receipt["output_sha256"] == digest(path),
            "stale run or corrupted output",
        )
        if not repeat:
            print(arm, "cached", digest(path), flush=True)
            return
    else:
        require(
            not path.exists() and not repeat,
            "expected a clean output or an existing run for --repeat",
        )
    start = perf_counter()
    if arm == "rrf":
        from lab_methods import Encoder, merge, raw

        encoder = Encoder()
    else:
        method = METHODS[{"workspace": "Workspace", "bm25": "BM25"}[arm]]
    setup = perf_counter() - start
    ranks, stats = {}, {}
    for key, (query, docs) in cases.items():
        then = perf_counter()
        if arm == "rrf":
            encoder.vector.cache_clear()
            vectors = np.stack([encoder.vector(t) for t in docs])
            dense = raw(encoder.vector(query), vectors)
            sparse = METHODS["BM25"](query, docs, 10)
            chosen = merge("hindsight", dense, sparse, k=5)
        else:
            chosen = method(query, docs, 5)
        seconds = perf_counter() - then
        require(
            len(chosen) == len(set(chosen)) <= 5
            and all(type(i) == int and 0 <= i < len(docs) for i in chosen),
            "invalid rank",
        )
        ranks[key] = chosen
        stats[key] = {
            "history_turns": len(docs),
            "returned": len(chosen),
            "index_and_lookup_seconds": seconds,
        }
    total = perf_counter() - start
    if repeat:
        require(read(path) == ranks, "replay mismatch")
        print(arm, "identical replay", digest(path), flush=True)
        return
    save(path, ranks)
    save(
        log,
        {
            "spec": conf,
            "finished_utc": datetime.now(UTC).isoformat(),
            "setup_seconds": setup,
            "total_seconds": total,
            "rows": stats,
            "output_sha256": digest(path),
        },
    )
    print(
        arm,
        len(ranks),
        sum(map(len, ranks.values())),
        round(total, 3),
        digest(path),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arm", choices=ARMS, action="append")
    p.add_argument(
        "--repeat",
        action="store_true",
        help="Recompute and compare with existing ranks without changing them",
    )
    args = p.parse_args()
    offline()
    cases = panel()
    for arm in args.arm or ARMS:
        run(arm, cases, args.repeat)
