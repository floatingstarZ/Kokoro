"""Re-score frozen V2 predictions, with the archived manifest as parent. Never call a model."""

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from check import HERE, digest, read, require

ROOT = HERE.parent
CACHE = ROOT / ".kokoro/benchmarks"


def main():
    from provenance import inspect

    board = json.loads(
        (HERE / "leaderboard/scores.js")
        .read_text()
        .removeprefix("const BOARD = ")
        .removesuffix(";\n")
    )
    parent = board["traces"]["v2"]["sha"]
    rec = inspect(parent)
    selected = {
        name: sha
        for name, sha in rec["files"].items()
        if name.startswith(".kokoro/") or name == "benchmarks/v2-mc10.lock.json"
    }
    spec = read(HERE / "v2-mc10.lock.json")["config"]
    cfg = {
        "dataset": "v2-mc10",
        "model": spec["reader"] + "@" + spec["digest"],
        "budget": spec["options"],
        "seed": spec["options"]["seed"],
        "parent": parent,
        "expected": selected,
        "inputs": sorted(selected),
        "dependencies": ["benchmarks/check.py", "benchmarks/2026-12.lock.json"],
        "outputs": ["rescore.json"],
    }
    config = CACHE / "records" / ("v2-" + parent + ".json")
    config.write_text(json.dumps(cfg, sort_keys=True))
    return subprocess.call(
        [
            sys.executable,
            "-B",
            str(HERE / "run_record.py"),
            "--config",
            str(config.relative_to(ROOT)),
            *sys.argv[1:],
            "benchmarks/rescore_v2.py",
        ],
        cwd=ROOT,
    )


def score():
    cfg = json.loads(os.environ["RUN_CONFIG"])
    for name, sha in cfg["expected"].items():
        require(digest(ROOT / name) == sha, "changed parent evidence")
    lock = read(HERE / "v2-mc10.lock.json")
    spec = lock["config"]
    sha = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
    base = CACHE / "v2"
    source = base / "qa_eval_metrics.py"
    require(
        digest(source)
        == "f8ba659e237c4282a07a92538090ea500ce8483820b390b1d19af187c01417ac",
        "unreviewed scorer",
    )
    tree = ast.parse(source.read_text())
    tree.body = [
        f
        for f in tree.body
        if isinstance(f, ast.FunctionDef)
        and f.name in ("extract_boxed_answer", "mc_choice_match")
    ]
    scope = {"Any": Any, "List": list, "re": re}
    exec(compile(tree, str(source), "exec"), scope)  # noqa: S102 - two pinned, reviewed scoring functions
    keyfile = CACHE / "data/2026-12/longmemeval-v2/questions.jsonl"
    answers = {
        r["id"]: r["answer"] for r in map(json.loads, keyfile.read_text().splitlines())
    }
    hits = {}
    totals = {}
    selected = None
    for arm in ("none", "BM25", "Workspace"):
        rows = {}
        for f in sorted((base / "mc1").glob(arm + "-*.json")):
            r = read(f)
            require(
                r == read(base / "mc2" / f.name)
                and r["spec"] == sha
                and r["arm"] == arm,
                "unexpected run",
            )
            rows[r["key"]] = r
        require(
            len(rows) == 10 and (selected is None or selected == set(rows)),
            "incorrect sample",
        )
        selected = set(rows)
        hits[arm] = {
            k
            for k, r in rows.items()
            if "error" not in r
            and scope["mc_choice_match"](
                scope["extract_boxed_answer"](r["text"]), answers[k]
            )
        }
        totals[arm] = [
            len(hits[arm]),
            len(hits[arm] - hits["none"]),
            len(hits["none"] - hits[arm]),
            sum("error" in r for r in rows.values()),
        ]
    require(totals == lock["scores"], "rescore drift")
    Path("rescore.json").write_text(
        json.dumps({"parent": cfg["parent"], "scores": totals}, sort_keys=True)
    )


if __name__ == "__main__":
    if "RUN_CONFIG" in os.environ:
        score()
    else:
        raise SystemExit(main())
