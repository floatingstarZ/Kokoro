"""Recompute Mini700 pairs from the published question ledger, independent of the runner."""

import csv
import hashlib
import json
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / ".kokoro/benchmarks/complete"
LEDGER = ROOT / "research/memory/Notes/Mini700-five.csv"
SUITES = ("long", "locomo", "replay", "beam", "life")
METHODS = ("none", "workspace", "upstream", "mem0", "rawrag")


def same(a, b):
    np.testing.assert_allclose(a, b, rtol=0, atol=1e-9)


def verify(check_page):
    summary = json.loads((LAB / "summary.json").read_bytes())
    assert hashlib.sha256(LEDGER.read_bytes()).hexdigest() == summary["ledger"]
    page = json.loads((ROOT / "benchmarks/leaderboard/references.js").read_text()[18:-2])
    assert summary["panel"] == page["mini700"]["panel"]
    if check_page:
        assert summary == page["complete700"]
    writes = [
        json.loads((LAB / "mem0" / suite / "receipt.json").read_bytes())
        for suite in SUITES
        if suite != "locomo"
    ]
    histories, batches, facts, write_tokens = [
        sum(r[k] for r in writes) for k in ("histories", "batches", "facts", "writeTokens")
    ]
    assert (histories, batches, facts, write_tokens) == (207, 6566, 92571, 98598331)
    stages = [summary["inputs"][m][step] for m in ("mem0", "rawrag") for step in ("infer", "judge")]
    assert [r["reused"] for r in stages] == [0, 82, 0, 57]
    assert write_tokens + sum(r["tokens"] for r in stages) == 109571095
    lock = json.loads((ROOT / "benchmarks/mini700.lock.json").read_bytes())
    with LEDGER.open(newline="") as f:
        records = list(csv.DictReader(f))
    table = {(x["suite"], x["qid"], x["method"]): x for x in records}
    assert len(records) == len(table) == 3500
    scores = np.empty((5, 140, 5))
    sizes = np.empty_like(scores)
    weighted = np.zeros((5, 5))
    rng = np.random.default_rng(700)
    resampled = np.zeros((5000, 5))
    for si, s in enumerate(SUITES):
        keys = lock["panels"][s]["ids"]
        assert len(set(keys)) == len(keys) == 140
        hist = []
        qtypes = []
        for qi, q in enumerate(keys):
            rows = [table[s, q, m] for m in METHODS]
            assert len({(x["user"], x["group"]) for x in rows}) == 1
            hist.append(rows[0]["user"])
            qtypes.append(rows[0]["group"])
            for mi, row in enumerate(rows):
                value = float(row["score"])
                assert 0 <= value <= 1 and int(row["invalid"]) == 0
                assert s == "beam" or value in (0, 1)
                scores[si, qi, mi] = value
                sizes[si, qi, mi] = int(row["memory"])
        sample = page["mini700"]["sample"][s]
        assert set(qtypes) == set(sample["types"]) and len(set(hist)) == sample["histories"]
        for group, n in sample["types"].items():
            weighted[si] += scores[si, np.array(qtypes) == group].mean(axis=0) * n / sample["n"]
        # Express each draw as question multiplicities, preserving history clusters.
        labels = list(dict.fromkeys(hist))
        ix = np.array([labels.index(h) for h in hist])
        draws = rng.integers(len(labels), size=(5000, len(labels)))
        weights = np.stack([np.bincount(v, minlength=len(labels)) for v in draws])[:, ix]
        resampled += 20 * (weights @ scores[si]) / weights.sum(axis=1, keepdims=True)

    def contrast(left, right, ref):
        i, j = METHODS.index(left), METHODS.index(right)
        delta = scores[:, :, i] - scores[:, :, j]
        same(delta.mean() * 100, ref["gain"])
        assert (int((delta > 0).sum()), int((delta < 0).sum())) == (ref["up"], ref["down"])
        same(np.quantile(resampled[:, i] - resampled[:, j], [0.025, 0.975]), ref["ci"])

    for mi, method in enumerate(METHODS):
        ref = summary["methods"][method]
        same(scores[:, :, mi].mean(axis=1) * 100, [ref["cells"][s] for s in SUITES])
        same(sizes[:, :, mi].mean(axis=1), [ref["byMemory"][s] for s in SUITES])
        same(
            [scores[:, :, mi].mean() * 100, sizes[:, :, mi].mean(), weighted[:, mi].mean() * 100],
            [ref["index"], ref["memory"], ref["weighted"]],
        )
        contrast(method, "none", ref)
        print(method, round(ref["index"], 4), round(ref["memory"], 1))
    assert len(summary["pairs"]) == 5
    for pair in summary["pairs"]:
        contrast(pair["a"], pair["b"], pair)
    print("3500 records, 25 cells, five control pairs and five method pairs verified")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    verify("--preflight" not in sys.argv)
