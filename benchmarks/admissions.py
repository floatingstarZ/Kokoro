"""Replay deposited judgments and verify pinned components before local adaptation."""

from collections import Counter
from pathlib import Path

import numpy as np
from check import HERE, digest, read, require
from lab_methods import Encoder, Light, Mem0, amem, memos, merge, raw
from lab_sources import BASE, P1, P2, offline, save, source


def replay():
    folder = source(P1[0])
    report = {}
    for name, reference, n in (
        ("locomo", 1425, 1540),
        ("locomo_top50", 1414, 1540),
        ("longmemeval", 472, 500),
        ("longmemeval_top50", 474, 500),
    ):
        d = read(folder / f"results/platform/{name}_results.json")
        cutoff = "top_50" if "top50" in name else "top_200"
        rows = d["evaluations"]
        require(len(rows) == len({r["question_id"] for r in rows}) == n, name)
        votes = Counter(r["cutoff_results"][cutoff]["judgment"] for r in rows)
        count = votes["PASS"] + votes["CORRECT"]
        metrics = d["metrics_by_cutoff"][cutoff]["overall"]
        require(
            count == metrics.get("passed", metrics.get("correct"))
            and f"({reference}/{n})" in (folder / "README.md").read_text(),
            name,
        )
        report[name] = {
            "reference": reference,
            "observed": count,
            "total": n,
            "votes": votes,
        }
    return report


def gate():
    print("P1", flush=True)
    result = {"Mem0-v3": replay()}
    docs = ["Madrid is the capital of Spain.", "Iron is a metal.", "A tall pine tree."]
    encoder = Encoder()
    bank = Mem0(docs, encoder)
    try:
        require(bank.rank(docs[0], 1) == [0], "Mem0 identity")
    finally:
        bank.close()
    q = np.array([1.0, 0.0])
    v = np.array([[0.0, 1.0], [1.0, 0.0], [0.6, 0.8]])
    require(merge("graphiti", [1, 0], [2, 0]) == [1, 0, 2], "Graphiti zero-based RRF")
    require(amem(q, v) == [1, 2, 0], "A-mem")
    bank = Light(v)
    try:
        require(bank.rank(q) == [1, 2, 0], "LightMem")
    finally:
        bank.close()
    print("P2", flush=True)
    require(merge("SimpleMem", [2, 1], [1, 0]) == [2, 1, 0], "SimpleMem")
    require(merge("hindsight", [1, 0], [2, 0]) == [0, 1, 2], "Hindsight")
    require(memos(q, v) == [1, 2, 0], "MemOS")
    require(raw(q, v) == [1, 2, 0], "RAW-RAG")
    result["components"] = list(P1 + P2)
    result["scope"] = "component parity only; no end-to-end generation"
    result["inputs"] = {
        p.name: digest(p)
        for p in (
            HERE / "extensions.lock.json",
            HERE / "lab_methods.py",
            Path(__file__),
        )
    }
    return result


if __name__ == "__main__":
    offline()
    receipt = gate()
    save(BASE / "admissions.json", receipt)
    print(receipt)
