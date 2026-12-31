"""Rank blind AMB PersonaMem turns with the existing BM25 and KoKoRo lexical paths.

No gold files are loaded. The provided query excludes answer options. Ranks refer
to the original turn list and are rendered by the shared reader harness.
"""

import argparse
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from time import perf_counter

from check import HERE, digest, read, require
from lab_sources import BASE, offline, save
from mini import METHODS

ROOT = BASE.parent / "codex-lab/replay"
BLIND = ROOT / "blind.json"
BLIND_FILE_SHA = "ab327476a839d578687b4fb9dbb79772a73eb41e2aa2e27e6f58f20d302b64e7"
ARMS = {"workspace": "Workspace", "bm25": "BM25"}


def load_panel():
    require(BLIND.resolve() == BLIND, "unsafe blind panel path")
    require(digest(BLIND) == BLIND_FILE_SHA, "unexpected blind file hash")
    data = read(BLIND)
    require(isinstance(data, dict) and len(data) == 20, "unexpected panel size")
    cases = {}
    for qid, record in sorted(data.items()):
        query = record["query"]
        docs = record["history"]
        require(isinstance(query, str) and query.strip(), "empty query")
        require(isinstance(docs, list) and len(docs) >= 5, "insufficient history")
        require(
            all(isinstance(doc, str) and doc.strip() for doc in docs), "invalid turn"
        )
        require(
            record["question"].startswith(query + "\n\n"),
            "query differs from question prefix",
        )
        require(
            all(doc.startswith(("[USER]", "[ASSISTANT]", "[SYSTEM]")) for doc in docs),
            "unexpected role",
        )
        cases[qid] = (query, docs)
    require(
        len({tuple(docs) for _, docs in cases.values()}) == len(cases), "reused history"
    )
    return cases


def spec(arm):
    sources = [
        HERE / f
        for f in (
            "codex_replay_search.py",
            "mini.py",
            "reproduce.py",
            "check.py",
            "lab_sources.py",
        )
    ]
    deps = ["numpy", "rank-bm25"]
    if arm == "workspace":
        deps.append("agentrecall-db")
        sources.extend(
            HERE.parent / "src/kokoro" / f
            for f in ("memory/retrieval.py", "core/long_memory.py")
        )
    return {
        "arm": arm,
        "method": ARMS[arm],
        "scope": "Workspace lexical, AgentRecall in-memory, embeddings off"
        if arm == "workspace"
        else "BM25Okapi, original LongMemEval space split",
        "dataset": "AMB PersonaMem 32k, 20 questions",
        "panel_file": digest(BLIND),
        "python": platform.python_version(),
        "versions": {pkg: version(pkg) for pkg in deps},
        "sources": {str(p.relative_to(HERE.parent)): digest(p) for p in sources},
        "query": "query only, options withheld by panel builder",
        "units": "0-based, full original role-prefixed turns",
        "limit": 5,
    }


def run(arm, cases, repeat):
    path = ROOT / f"{arm}.json"
    log = ROOT / f"{arm}.receipt.json"
    require(all(p.resolve() == p for p in (path, log)), "unsafe output")
    conf = spec(arm)
    if log.exists():
        receipt = read(log)
        require(
            receipt["spec"] == conf and receipt["output_sha256"] == digest(path),
            "incompatible cache",
        )
        if not repeat:
            print(arm, "cached", digest(path))
            return
    else:
        require(
            not repeat and not path.exists(),
            "need clean outputs or a previous trial for --repeat",
        )

    method = METHODS[ARMS[arm]]
    start = perf_counter()
    ranks, stats = {}, {}
    for qid, (query, docs) in cases.items():
        then = perf_counter()
        chosen = method(query, docs, 5)
        elapsed = perf_counter() - then
        require(
            len(chosen) == len(set(chosen)) <= 5
            and all(type(i) == int and 0 <= i < len(docs) for i in chosen),
            "invalid rank",
        )
        ranks[qid] = chosen
        stats[qid] = {
            "history_turns": len(docs),
            "returned": len(chosen),
            "index_and_lookup_seconds": elapsed,
        }

    total = perf_counter() - start
    if repeat:
        require(read(path) == ranks, "replay mismatch")
        print(arm, "identical replay", digest(path))
        return
    save(path, ranks)
    save(
        log,
        {
            "spec": conf,
            "finished_utc": datetime.now(UTC).isoformat(),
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repeat",
        action="store_true",
        help="Verify cached rankings by recomputation without replacing them",
    )
    args = parser.parse_args()
    offline()
    cases = load_panel()
    for name in ARMS:
        run(name, cases, args.repeat)
