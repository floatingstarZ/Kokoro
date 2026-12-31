"""Verify score provenance, registry coverage and attribution before freezing a release."""

import json
from datetime import date
from pathlib import Path

from check import require
from provenance import inspect
from sync_guides import verify_notes

ROOT = Path(__file__).resolve().parent / "leaderboard"


def payload(filename, variable):
    text = (ROOT / filename).read_text()
    return json.loads(text.removeprefix(f"const {variable} = ").removesuffix(";\n"))


def validate(board, catalog):
    verify_notes(catalog)
    scores = board["scores"]
    registry = catalog["registry"]
    refs = catalog["refs"]
    methods = registry["methods"]
    benchmarks = registry["benchmarks"]
    require(registry["protocol"] == "1.0", "unexpected procedure version")
    require(
        scores.keys() == methods.keys() == catalog["methods"].keys(),
        "method registration missing",
    )
    require(
        {str(i) for i in catalog["benchmarks"].values()} <= benchmarks.keys(),
        "benchmark registration missing",
    )
    for r in refs.values():
        date.fromisoformat(r["date"])
        require(
            r["authors"]
            and r["title"]
            and r["url"].startswith(("https://", "http://127.0.0.1:8792/Notes/")),
            "incomplete reference",
        )
    for rid, entry in benchmarks.items():
        require(
            rid in refs
            and all(
                entry.get(k)
                for k in (
                    "name",
                    "data",
                    "judge",
                    "baseline",
                    "mini",
                    "full",
                    "gap",
                    "doc",
                )
            )
            and type(entry["calibrated"]) is bool,
            "benchmark incomplete",
        )
    for entry in registry["pending"]:
        require(
            str(entry["ref"]) in refs and entry["name"] and entry["gap"],
            "pending method incomplete",
        )
    for name, r in methods.items():
        require(
            str(catalog["methods"][name]) in refs
            and all(r.get(k) for k in ("code", "original", "unified", "gap", "doc"))
            and r["level"] in {"L0", "L1", "L2", "L3"},
            "method incomplete",
        )
        if r["original"] == "已复现":
            require(
                r["level"] == "L3"
                and r["code"] != "未取得"
                and r.get("replicationEvidence"),
                "missing replication evidence",
            )
        if r["unified"] != "未跑":
            require(r["level"] == "L3" and scores[name], "missing unified results")
    seen = set()
    for t in board["traces"].values():
        record = inspect(t["sha"])
        require(
            all(t[k] == record[k] for k in ("name", "sample", "command", "scope"))
            and len(record["files"]) == t["files"],
            "wrong receipt metadata",
        )
        require(
            {m: list(row) for m, row in record["cells"].items()} == t["cells"],
            "wrong matrix mapping",
        )
        for m, row in record["cells"].items():
            for col, value in row.items():
                require(
                    (m, col) not in seen and value == scores[m][col],
                    "duplicated or unsupported score",
                )
                seen.add((m, col))
    require(
        seen == {(m, c) for m, row in scores.items() for c in row}, "untraced score"
    )
    print(
        len(methods),
        "scored configurations,",
        len(benchmarks),
        "benchmarks,",
        len(seen),
        "traced values",
    )


if __name__ == "__main__":
    validate(payload("scores.js", "BOARD"), payload("references.js", "CITATIONS"))
