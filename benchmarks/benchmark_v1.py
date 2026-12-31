"""Resume or audit the prepared local SDE61 and Mini700 LoCoMo experiments."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from sync_guides import ASSET, collect, verify_notes

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ROOT = REPO / ".kokoro/benchmarks/hsops"
LAB = ROOT.parent / "lab/bench/bin/python"
NOTES = REPO / "research/memory/Notes"
CATALOG = "const CITATIONS = "
MAIN = ("none", "workspace", "upstream")
EXTRA = ("mem0", "rawrag")


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def execute(name, *args, lab=False):
    subprocess.run(
        [LAB if lab else sys.executable, "-B", HERE / (name + ".py"), *map(str, args)],
        cwd=REPO,
        check=True,
    )


def resume(workers):
    # Serial stages. Each method has its own locked inference and judge manifests.
    sde = ROOT / "sde61"
    if len(list(sde.glob("r?/*/*/grade.json"))) != 549:
        execute("sde61", "run", "--workers", workers)
    if len(list(sde.glob("r?/*/*/replay.json"))) != 549:
        execute("sde61_report", "--regrade", "--workers", min(workers, 4))
    execute("mem0_140", "--run", "--workers", min(workers, 10), lab=True)
    execute("rawrag140", lab=True)
    execute("locomo140", "parity")
    for method in EXTRA:
        execute("locomo140", "run", method, "--workers", workers)


def audit():
    # Never issue a model request in this path.
    execute("sde61_report", "--verify-replay")
    execute("mem0_replay", lab=True)
    execute("rawrag140", "--verify", lab=True)
    execute("rawrag140_audit", lab=True)
    execute("locomo140", "parity")
    for method in EXTRA:
        execute("locomo140", "check", method)
    execute("locomo140_report")


def compare(data, sde, qa):
    assert sde["rounds"] == 3 and sde["entries"] == 549
    assert sde["arms"]["hindsight"]["empty"] == 28
    assert qa["mem0"]["ingestion"] == 272 and qa["mem0"]["turns"] == 5882
    assert qa["rawrag"]["candidates"] == 15900
    assert set(qa["methods"]) == set(MAIN + EXTRA)
    for method in MAIN:
        assert (
            round(data["mini700"]["methods"][method]["cells"]["locomo"], 2)
            == qa["methods"][method]["accuracy"]
        )
    with (NOTES / "SDE61.csv").open() as f:
        tasks = list(csv.DictReader(f))
    assert len({(v["round"], v["task"], v["arm"]) for v in tasks}) == len(tasks) == 549
    for method, row in sde["arms"].items():
        subset = [v for v in tasks if v["arm"] == method]
        assert len(subset) == row["n"] == 183
        assert (
            sum(int(v["success"]) for v in subset)
            == row["good"]
            == sum(x[0] for x in row["byRound"])
        )
    with (NOTES / "LoCoMo140.csv").open() as f:
        qa_rows = list(csv.DictReader(f))
    assert len({(v["qid"], v["method"]) for v in qa_rows}) == len(qa_rows) == 700
    for method, row in qa["methods"].items():
        subset = [v for v in qa_rows if v["method"] == method]
        assert len(subset) == row["n"] == 140
        assert (
            sum(int(v["score"]) for v in subset)
            == row["good"]
            == sum(row["groups"].values())
        )
        assert round(100 * row["good"] / 140, 2) == row["accuracy"]
    for group in (sde, sde["remaining49"], sde["cluster28"], sde["remaining33"]):
        for pair in group["pairs"]:
            assert (
                pair["up"] - pair["down"]
                == group["arms"][pair["a"]]["good"] - group["arms"][pair["b"]]["good"]
            )


def posthoc():
    """Exploratory contrasts only. Primary comparisons remain in the frozen report."""
    import numpy as np

    with (NOTES / "LoCoMo140.csv").open() as f:
        rows = list(csv.DictReader(f))
    by_method = {
        m: {r["qid"]: r for r in rows if r["method"] == m}
        for m in ("rawrag", "mem0", "upstream")
    }
    output = []
    for left, right in [
        ("rawrag", "mem0"),
        ("upstream", "rawrag"),
        ("upstream", "mem0"),
    ]:
        a, b = by_method[left], by_method[right]
        keys = sorted(a)
        users = sorted({x["user"] for x in a.values()})
        assert (
            a.keys() == b.keys()
            and len(users) == 10
            and all(a[k]["user"] == b[k]["user"] for k in keys)
        )
        delta = np.array([int(a[k]["score"]) - int(b[k]["score"]) for k in keys])
        ix = [users.index(a[k]["user"]) for k in keys]
        draw = np.random.default_rng(140).integers(
            0, len(users), size=(10000, len(users))
        )
        dist = (
            100
            * np.bincount(ix, weights=delta)[draw].sum(1)
            / np.bincount(ix)[draw].sum(1)
        )
        output.append(
            dict(
                left=left,
                right=right,
                up=int((delta > 0).sum()),
                down=int((delta < 0).sum()),
                pp=round(float(100 * delta.mean()), 2),
                ci=np.percentile(dist, [2.5, 97.5]).round(2).tolist(),
            )
        )
    return output


def catalog(stage):
    sde = load(ROOT / "sde61/summary-r3.json")
    qa = load(ROOT / "qa140/report.json")
    data = json.loads(ASSET.read_text().removeprefix(CATALOG).removesuffix(";\n"))
    compare(data, sde, qa)
    qa["exploratory"] = posthoc()
    stamps = {
        p.name: sha(p)
        for p in (
            NOTES / "SDE61.csv",
            NOTES / "LoCoMo140.csv",
            HERE / "SDE61_PLAN.md",
            HERE / "SDE61_SENSITIVITY.md",
            HERE / "LOCOMO140_PLAN.md",
            HERE / "sde61.py",
            HERE / "sde_mini.py",
            HERE / "mem0_140.py",
            HERE / "mem0_replay.py",
            HERE / "mem0_extract.py",
            HERE / "rawrag140.py",
            HERE / "rawrag140_audit.py",
            HERE / "locomo140.py",
            HERE / "sde61_report.py",
            HERE / "locomo140_report.py",
        )
    }
    if stage == "export":
        data.update(sde61=sde, locomo140=qa, benchmarkV1=stamps)
        for k in ["mem0-local", "raw-rerank"]:
            record = data["registry"]["methods"][k]
            record.update(
                unified="改编",
                doc="BenchmarkV1",
                gap=(HERE / "methods" / (k + ".md"))
                .read_text()
                .split("## 缺口与下一步\n\n")[1]
                .split("\n## ")[0]
                .strip(),
            )
        data["methodNotes"] = collect(data)
        verify_notes(data)
        tmp = ASSET.with_suffix(".tmp")
        tmp.write_text(CATALOG + json.dumps(data, indent=2, ensure_ascii=False) + ";\n")
        tmp.replace(ASSET)
    if stage in {"export", "check"}:
        assert (
            data["sde61"] == sde
            and data["locomo140"] == qa
            and data["benchmarkV1"] == stamps
        )
        verify_notes(data)
    print("SDE61 and LoCoMo140 verified", sde["digest"], qa["ledger"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=("run", "verify", "export", "check"),
        nargs="?",
        default="check",
        help="Only run may start model calls. Export updates the local HTML data.",
    )
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=16)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Checks require Python without optimization")
    os.umask(0o077)
    with (ROOT / "benchmark-v1.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.stage == "run":
            resume(args.workers)
        audit()
        catalog(args.stage)


if __name__ == "__main__":
    main()
