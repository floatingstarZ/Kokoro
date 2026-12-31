"""Check cross-stage coverage and seal the local immutable evidence set, excluding live PG storage."""

import argparse
from collections import Counter
import csv
import os

from hs900_common import (
    D,
    HERE,
    ROOT,
    LOCK,
    PLAN,
    TOTAL,
    digest,
    filehash,
    load_inputs,
    owner,
    read,
    save,
)

N = D / "audit/native"
R = D / "result"
Q = D / "qa"
CHECKSUM = R / "checksums.sha256"


def table(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def crosscheck():
    m = load_inputs()
    assert not (D / "data/postmaster.pid").exists()
    native = read(N / "native.json")
    http = read(N / "http.json")
    pg = read(D / "audit/pg/pg.json")
    matches = read(N / "reconciliation.json")
    trace = read(N / "trace.json")
    assert (
        native["manifest"]
        == http["manifest"]
        == pg["manifest"]
        == trace["panel"]
        == m["summary"]
    )
    assert native["counts"] == TOTAL and native["views"] == trace["views"] == 309
    assert (
        sum(native["counts"].values()) == pg["questions"] == trace["questions"] == 900
    )
    assert native["documents"] == sum(v["n"] for v in m["banks"]) == 12939
    assert (
        http["planned"] == http["successful"] and not http["anomalies"] and http["sse"]
    )
    assert http["coverage"] == {"expected": http["planned_total"], "missing": 0}
    assert pg["completed"] == len(m["banks"]) == 253 and pg["observations"] == 0
    for row in pg["histories"]:
        assert row["extra_recall_traces"] == 0
        base = D / "audit/pg" / row["bank"]
        assert filehash(base / "vectors.bin") == row["vectors"]
        assert filehash(base / "operations.json.gz") == row["calls"]
        assert (base / "vectors.bin").stat().st_size == 4116 * row["units"]
    assert not matches["exceptions"] and not matches["issues"]
    c = matches["counts"]
    assert (
        c["success"] == c["matched_json"] == c["matched_usage"] == http["planned_total"]
    )
    assert (
        c["matched_input"]
        == c["native_attempts"]
        == c["success"] + matches["recovered"]
    )
    assert (
        matches["recovered"]
        == len(matches["retries"])
        == pg["operations"].get("failed", 0)
    )
    assert (
        pg["operations"]["rerank"] + native["empty"]
        == pg["operations"]["embedding_query"]
        == 900
    )
    for name, expected in (
        ("http.csv", http["ledger"]),
        ("matched.csv", matches["matched_sha"]),
        ("selected.csv", trace["selected_sha"]),
        ("budgets.csv", trace["budgets_sha"]),
    ):
        assert filehash(N / name) == expected
    calls = {w["attempt"]: w for w in table(N / "http.csv")}
    assert len(calls) == c["native_attempts"] + http["by_suite"]["initialize"]["n"]
    for h in matches["retries"]:
        a, b = calls[h["attempt"]], calls[h["recovered"]]
        assert a["status"] != "ok" and b["status"] == "ok" and a["scope"] == b["scope"]
        assert a["request"] == b["request"] == h["request"] and float(
            a["end"]
        ) <= float(b["start"])
    assert http["peak"] <= 11 and read(D / "ops/protocol.json")["onnx_threads"] <= 5
    info = read(R / "summary.json")
    label = read(R / "label-audit.json")
    assert info["scores"] == label["scores"] == filehash(Q / "scores.json")
    assert info["answers"] == filehash(Q / "answers.json")
    assert info["panel"] == filehash(LOCK) and info["ledger"] == filehash(
        R / "ledger.csv"
    )
    assert label["mab"] == filehash(R / "mab-items.csv") and label["meme"] == filehash(
        R / "meme-items.csv"
    )
    assert len(table(R / "ledger.csv")) == 900
    timing = read(D / "audit/qa-timing.json")
    stats = {}
    for stage, target in (("infer", "answers.json"), ("judge", "scores.json")):
        ref = read(Q / target)
        folder = Q / stage
        assert ref["digest"] == digest(ref["rows"]) and ref["manifest"] == digest(
            read(folder / "manifest.json")
        )
        assert Counter(z["suite"] for z in ref["rows"]) == TOTAL
        keys = [key for r in ref["rows"] for key in r["keys"]]
        assert (
            len(keys) == len(set(keys)) == len(list((folder / "calls").glob("*.json")))
        )
        assert filehash(folder / "ledger.csv") == timing[stage]["ledger"]
        attempts = table(folder / "ledger.csv")
        assert set(keys) == {r["key"] for r in attempts}
        assert (
            len(attempts) == timing[stage]["attempted"] == info["cost"][stage]["calls"]
        )
        assert len(attempts) == len(list((folder / "usage").glob("*/*/end.json")))
        assert len(attempts) == len(list((folder / "usage").glob("*/*/start.json")))
        assert 0 < timing[stage]["peak"] <= 16
        for p in folder.glob("session-*.json"):
            for name, expected in read(p)["code"].items():
                # Runtime sources and the exact originals used by earlier sessions are retained.
                assert filehash(HERE / name) == expected or any(
                    filehash(v) == expected for v in (D / "ops").glob("*/" + name)
                ), name
        good = [row for row in attempts if row["status"] == "ok"]
        assert all(r["request"] and r["response"] for r in good)
        stats[stage] = dict(
            logical=len(keys),
            attempts=len(attempts),
            paired=len(good),
            failed=len(attempts) - len(good),
            peak=timing[stage]["peak"],
        )
    assert (
        read(Q / "judge/manifest.json")["source"] == read(Q / "answers.json")["digest"]
    )
    report = dict(
        manifest=m["summary"],
        plan=filehash(PLAN),
        panel=filehash(LOCK),
        summary=filehash(R / "summary.json"),
        label=filehash(R / "label-audit.json"),
        raw_attempts=len(calls),
        recovered=matches["recovered"],
        qa=stats,
    )
    save(R / "validation.json", report)
    print("Cross-stage verification", report)


def files():
    for name in ("inputs", "banks", "raw", "ops", "audit", "qa", "logs", "result"):
        for p in (D / name).rglob("*"):
            if (
                p == CHECKSUM
                or p.is_relative_to(D / "ops/partial")
                or p == D / "ops/status.json"
            ):
                continue
            assert not p.is_symlink()
            if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store":
                yield p
    yield from HERE.glob("hs900_*.py")
    yield from [PLAN, LOCK, HERE / "mini700.lock.json"]


def seal(write):
    paths = sorted(files())
    assert len(set(paths)) == len(paths)
    if write:
        assert (R / "report.md").is_file()
    buf = []
    total = 0
    for path in paths:
        total += path.stat().st_size
        name = str(path.relative_to(ROOT))
        assert "\n" not in name and "\\" not in name
        buf.append(f"{filehash(path)}  {name}\n")
    content = "".join(buf).encode()
    if write and not CHECKSUM.exists():
        tmp = CHECKSUM.with_suffix(".pending")
        with tmp.open("xb") as f:
            f.write(content)
        tmp.replace(CHECKSUM)
    assert CHECKSUM.read_bytes() == content, "evidence list or digest changed"
    print(len(paths), "files", total, "bytes", filehash(CHECKSUM))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    with owner():
        crosscheck()
        if not args.check_only:
            seal(args.write)
