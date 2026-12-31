"""Recompute the matched reranking ablation from local receipts without model calls."""

import argparse
import csv
import hashlib
import json

import numpy as np
from verify_five import LAB, LEDGER, ROOT, SUITES

DENSE = LAB.parent / "ablation700"
ASSET = ROOT / "benchmarks/leaderboard/references.js"


def ledger(path, method):
    with path.open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["method"] == method]
    index = {(r["suite"], r["qid"]): r for r in rows}
    assert len(rows) == len(index) == 700
    return index


def load(path):
    return json.loads(path.read_bytes())


def suite_rows(suite, ids, dense, raw):
    source = LAB.parent / "hsops/rawrag140" if suite == "locomo" else LAB / "rawrag" / suite
    original = load(source / "receipt.json")
    control = load(DENSE / "inputs" / suite / "receipt.json")
    assert original["spec"] == control["spec"]
    assert set(ids) == set(original["rows"]) == set(control["rows"])
    for qid in ids:
        d, r = dense[suite, qid], raw[suite, qid]
        assert all(d[k] == r[k] for k in ("user", "group"))
        assert d["invalid"] == r["invalid"] == "0"
        entry = original["rows"][qid]
        folder = source / "rows" if suite == "locomo" else source
        file = (folder / entry["row"]).resolve()
        assert file.is_relative_to(folder)
        blob = file.read_bytes()
        assert hashlib.sha256(blob).hexdigest() == entry["sha256"]
        record = json.loads(blob)["record"]
        reranked = record["ranking"]
        saved = control["rows"][qid]
        assert record.get("query_sha", record.get("query")) == saved["query_sha"]
        initial = sorted(reranked, key=lambda x: x["embedding_rank"])
        assert len(initial) == len(saved["ranking"]) >= 15
        for a, b in zip(initial, saved["ranking"], strict=True):
            assert all(a[k] == v for k, v in b.items())
        first = [x["chunk_index"] for x in initial[:15]]
        assert first == saved["top15"] and int(d["memory"]) == saved["cl100k"]
        overlap = len(set(first) & {x["chunk_index"] for x in reranked[:15]})
        yield (
            d["user"],
            float(d["score"]) * 100,
            float(r["score"]) * 100,
            int(d["memory"]),
            int(r["memory"]),
            overlap * 100 / 15,
            record["dense_seconds"] * 1000,
            record["rerank_seconds"],
        )


def metrics(values, draws):
    dense, raw, dmem, rmem, overlap, ms, seconds = values.T
    assert np.isfinite(values).all() and (values >= 0).all() and (values[:, :2] <= 100).all()
    return dict(
        dense=dense.mean(),
        raw=raw.mean(),
        delta=(raw - dense).mean(),
        ci=np.quantile(draws, [0.025, 0.975]).tolist(),
        up=int((raw > dense).sum()),
        down=int((raw < dense).sum()),
        overlap=overlap.mean(),
        denseMemory=dmem.mean(),
        rawMemory=rmem.mean(),
        denseMs=np.median(ms),
        rerankSeconds=np.median(seconds),
    )


def compute():
    lock = load(ROOT / "benchmarks/mini700.lock.json")
    path = DENSE / "qa/ledger.csv"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == "75c3e75b4ddf6b286274a3ba3377e49de257c96d2cab05c1c7121cae4fd0d705"
    dense, raw = ledger(path, "dense15"), ledger(LEDGER, "rawrag")
    rng = np.random.default_rng(700)
    parts = {}
    overall = np.zeros(5000)
    frame = []
    for s in SUITES:
        rows = list(suite_rows(s, lock["panels"][s]["ids"], dense, raw))
        groups = list(dict.fromkeys(r[0] for r in rows))
        values = np.array([r[1:] for r in rows])
        delta = values[:, 1] - values[:, 0]
        freq = rng.integers(len(groups), size=(5000, len(groups)))
        counts = np.stack([np.bincount(x, minlength=len(groups)) for x in freq])
        weights = counts[:, [groups.index(r[0]) for r in rows]]
        draws = (weights @ delta) / weights.sum(axis=1)
        parts[s] = metrics(values, draws)
        frame.append(values)
        overall += draws / len(SUITES)
    return dict(suites=parts, total=metrics(np.concatenate(frame), overall), ledger=digest)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    data = compute()
    text = ASSET.read_text()
    page = json.loads(text[18:-2])
    if parser.parse_args().write and page.get("rerank700") != data:
        key = '"rerank700": '
        block = json.dumps(data, separators=(",", ":"))
        if key in text:
            prefix, suffix = text.split(key)
            _, end = json.JSONDecoder().raw_decode(suffix)
            text = prefix + key + block + suffix[end:]
        else:
            text = text.rstrip().removesuffix("};").rstrip() + ",\n  " + key + block + "\n};\n"
        page["rerank700"] = data
        assert json.loads(text[18:-2]) == page
        ASSET.write_text(text)
    assert page["rerank700"] == data
    print("Verified 700 matched candidate rankings and scores", data["total"])
