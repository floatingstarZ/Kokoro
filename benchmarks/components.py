"""Paired component diagnostic, separate from the published-system and QA boards."""

import argparse
import platform
from contextlib import closing
from importlib.metadata import version as installed
from itertools import groupby
from time import monotonic

import numpy as np
from admissions import gate
from check import HERE, digest, read, require
from lab_methods import Encoder, Light, Mem0, amem, memos, merge, raw
from lab_sources import BASE, offline, save
from mini import MINI_SIZES, draw, eligible, fingerprint, pool, version
from panels import SEED
from reproduce import bm25

NAMES = (
    "mem0-local",
    "graphiti-rrf",
    "a-mem-cos",
    "light-qdrant",
    "simple-priority",
    "hindsight-rrf",
    "memos-cos",
    "raw-rerank",
    "skip-agreement",
)
LOCK = HERE / "mini-v1.lock.json"


def select(s):
    ids = draw(s, eligible(s), MINI_SIZES[s], SEED)
    expected = read(LOCK)
    check = version({s: ids})
    require(
        all(v == expected[k] for k, v in check.items() if k != "samples")
        and check["samples"][s] == expected["samples"][s],
        "panel drift",
    )
    return [r for r in pool(s) if r[0] in ids]


def run_group(group, encoder, rerank):
    docs = group[0][4]
    require(all(r[4] == docs for r in group), "mixed histories")
    start = monotonic()
    vectors = np.stack([encoder.vector(d) for d in docs])
    with closing(Mem0(docs, encoder)) as mem, closing(Light(vectors)) as light:
        elapsed = monotonic() - start
        result = []
        for key, _, _, q, _, _ in group:
            start = monotonic()
            vec = encoder.vector(q)
            ranks = {}
            try:
                ranks["mem0-local"] = mem.rank(q)
                sparse = bm25(q, docs, 10)
                dense = raw(vec, vectors)
                ranks["graphiti-rrf"] = merge("graphiti", dense, sparse)
                ranks["a-mem-cos"] = amem(vec, vectors)
                ranks["light-qdrant"] = light.rank(vec)
                ranks["simple-priority"] = merge("SimpleMem", dense, sparse)
                ranks["hindsight-rrf"] = merge("hindsight", dense, sparse)
                ranks["memos-cos"] = memos(vec, vectors)
                agree = sparse[0] == dense[0]
                refined = sorted(
                    dense, key=lambda i: rerank.vector(q, docs[i]), reverse=True
                )[:5]
                ranks["raw-rerank"] = refined
                ranks["skip-agreement"] = dense[:5] if agree else refined
                result.append(
                    {
                        "key": key,
                        "rank": ranks,
                        "dense": dense,
                        "sparse": sparse,
                        "calls": len(dense),
                        "skip": agree,
                        "seconds": round(monotonic() - start, 5),
                    }
                )
            except Exception as error:  # noqa: BLE001
                result.append(
                    {"key": key, "rank": ranks, "error": type(error).__name__}
                )
        return {"seconds": elapsed, "rows": result}


def manifest_for(receipt):
    deps = {}
    for line in (HERE / "lab-requirements.txt").read_text().splitlines():
        name, expected = line.split("==")
        require(installed(name) == expected, f"dependency drift {name}")
        deps[name] = expected
    return {
        "python": platform.python_version(),
        "deps": deps,
        "gate": receipt,
        "sample": digest(LOCK),
        "source": {
            name: digest(HERE / name)
            for name in (
                "components.py",
                "mini.py",
                "panels.py",
                "reproduce.py",
                "lab_sources.py",
                "check.py",
                "lab-requirements.txt",
                "lab_methods.py",
                "admissions.py",
                "extensions.lock.json",
            )
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    require(args.run_id.isalnum(), "simple run id required")
    offline()
    root = BASE / "runs" / args.run_id
    require(root.resolve() == root, "unsafe run directory")
    receipt = gate()
    manifest = manifest_for(receipt)
    config = root / "inputs.json"
    if config.exists():
        require(read(config) == manifest, "choose a new run ID")
    else:
        save(config, manifest)
    totals = {}
    enc, rerank = Encoder(), Encoder("rerank")
    for s in MINI_SIZES:
        for i, (g, items) in enumerate(groupby(select(s), lambda r: r[2])):
            group = list(items)
            f = root / s / (fingerprint(g) + ".json")
            require(f.resolve() == f, "invalid checkpoint path")
            if f.exists():
                existing = read(f)
                require(
                    [r["key"] for r in existing["rows"]] == [r[0] for r in group],
                    "corrupt checkpoint",
                )
                require(existing["run"] == fingerprint(manifest), "checkpoint version")
                require(
                    existing["digest"] == fingerprint(existing["rows"]), "corrupt rows"
                )
                totals[str(f.relative_to(root))] = digest(f)
                continue
            started = monotonic()
            try:
                result = run_group(group, enc, rerank)
            except Exception as exc:  # noqa: BLE001
                result = {
                    "rows": [
                        {"key": r[0], "rank": {}, "error": type(exc).__name__}
                        for r in group
                    ]
                }
                print("bank failed", type(exc).__name__, flush=True)
            result["digest"] = fingerprint(result["rows"])
            result["run"] = fingerprint(manifest)
            tmp = f.with_suffix(".tmp")
            save(tmp, result)
            tmp.replace(f)
            totals[str(f.relative_to(root))] = digest(f)
            print(
                s,
                i,
                len(group),
                round(monotonic() - started, 2),
                sum("error" in r for r in result["rows"]),
                flush=True,
            )

    save(root / "complete.json", {"inputs": digest(config), "files": totals})


if __name__ == "__main__":
    main()
