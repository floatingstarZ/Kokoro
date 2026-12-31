"""Blind AMB retrieval only. Emit zero-based Top-5 IDs, never reader prompts or scores."""

import argparse
import platform
from datetime import UTC, datetime
from functools import lru_cache
from importlib.metadata import version
from time import perf_counter

from check import HERE, digest, read, require
from codex_replay_search import ARMS, BLIND, load_panel
from lab_sources import BASE, LOCK, offline, save, source
from mini import METHODS

ROOT = BASE.parent / "matrix"
PANELS = ["replay", "long", "locomo", "beam", "life"]
NAMES = {**ARMS, "dense": "MiniLM cosine"}
K = 5


def load(panel, path):
    if panel == "replay":
        return load_panel()
    records = read(path)
    require(isinstance(records, dict) and records, "empty panel")
    cases = {}
    for qid, record in sorted(records.items()):
        query, docs = record["query"], record["history"]
        require(isinstance(query, str) and query.strip(), "invalid query")
        require(isinstance(docs, list) and docs, "missing history")
        require(all(isinstance(d, str) and d.strip() for d in docs), "invalid unit")
        cases[qid] = query, docs
    return cases


def spec(panel, panel_sha, arm):
    paths = [
        HERE / f
        for f in (
            "matrix_search.py",
            "codex_replay_search.py",
            "mini.py",
            "reproduce.py",
            "check.py",
            "lab_sources.py",
        )
    ]
    deps = ["numpy", "rank-bm25"]
    assets = {}
    if arm == "workspace":
        deps.append("agentrecall-db")
        paths.extend(
            HERE.parent / "src/kokoro" / f
            for f in ("memory/retrieval.py", "core/long_memory.py")
        )
    if arm == "dense":
        paths.append(HERE / "lab_methods.py")
        deps.extend(["onnxruntime", "tokenizers", "scikit-learn"])
        for key in ("mini-lm", "RAW-RAG"):
            source(key)
            assets[key] = LOCK[key]
    return {
        "arm": arm,
        "method": NAMES[arm],
        "dataset": panel,
        "panel_file": panel_sha,
        "query": "query field only",
        "units": "zero-based original history units",
        "limit": K,
        "python": platform.python_version(),
        "versions": {pkg: version(pkg) for pkg in deps},
        "sources": {str(p.relative_to(HERE.parent)): digest(p) for p in paths},
        "assets": assets,
    }


def dense_method():
    import numpy as np
    from lab_methods import Encoder, raw

    # Share embeddings of identical strings within this panel only. Each query
    # still uses exactly its own history in original order, including duplicates.
    vector = lru_cache(None)(Encoder().vector)

    def rank(query, docs, k):
        vectors = np.stack([vector(doc) for doc in docs])
        return raw(vector(query), vectors)[:k]

    return rank, vector.cache_info


def validate(cases, ranks):
    require(cases.keys() == ranks.keys(), "incomplete coverage")
    for qid, chosen in ranks.items():
        require(
            isinstance(chosen, list)
            and len(chosen) == len(set(chosen)) <= K
            and all(type(i) == int and 0 <= i < len(cases[qid][1]) for i in chosen),
            "invalid rank",
        )


def run(panel, cases, panel_sha, arm, repeat):
    folder = ROOT / panel / "search"
    path, log = folder / f"{arm}.json", folder / f"{arm}.receipt.json"
    require(all(p.resolve() == p for p in (path, log)), "unsafe output path")
    conf = spec(panel, panel_sha, arm)
    if log.exists():
        receipt = read(log)
        require(
            receipt["spec"] == conf and receipt["output_sha256"] == digest(path),
            "incompatible cache",
        )
        validate(cases, read(path))
        if not repeat:
            print(panel, arm, "cached", digest(path), flush=True)
            return
    else:
        require(
            not repeat and not path.exists(),
            "expected empty output or cached trial for --repeat",
        )

    start = perf_counter()
    if arm == "dense":
        method, cache_info = dense_method()
    else:
        method = METHODS[NAMES[arm]]
    setup = perf_counter() - start
    ranks, stats = {}, {}
    for qid, (query, docs) in cases.items():
        then = perf_counter()
        chosen = method(query, docs, K)
        elapsed = perf_counter() - then
        ranks[qid] = chosen
        stats[qid] = {
            "history_units": len(docs),
            "returned": len(chosen),
            "index_and_lookup_seconds": elapsed,
        }
        print(panel, arm, len(ranks), "/", len(cases), round(elapsed, 3), flush=True)
    total = perf_counter() - start
    validate(cases, ranks)
    if repeat:
        require(read(path) == ranks, "replay mismatch")
        print(panel, arm, "identical replay", digest(path), flush=True)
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
            "embedding_cache": cache_info()._asdict() if arm == "dense" else None,
            "output_sha256": digest(path),
        },
    )
    print(
        panel,
        arm,
        len(ranks),
        sum(map(len, ranks.values())),
        round(total, 3),
        digest(path),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panels", nargs="+", choices=PANELS)
    parser.add_argument("--arms", nargs="+", choices=NAMES, default=list(NAMES))
    parser.add_argument(
        "--repeat",
        action="store_true",
        help="Recompute for comparison without editing the cached trial",
    )
    args = parser.parse_args()
    offline()
    for panel in args.panels:
        path = BLIND if panel == "replay" else ROOT / panel / "blind.json"
        require(path.resolve() == path, "unsafe blind panel path")
        panel_sha = digest(path)
        cases = load(panel, path)
        require(digest(path) == panel_sha, "panel changed during load")
        for arm in args.arms:
            if panel == "replay" and arm in ARMS:
                continue  # Existing frozen outputs live in codex-lab/replay.
            run(panel, cases, panel_sha, arm, args.repeat)
