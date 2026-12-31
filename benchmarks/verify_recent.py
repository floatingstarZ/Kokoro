"""Check the quick run against a full run and exercise both time boundaries."""

import sys
from pathlib import Path

from check import read, require
from recent import DSH, FROZEN, KIN, SHARE, fingerprint, history, summary


def verify(full, quick):
    require(
        not full["quick"] and quick["quick"] and full["code"] == quick["code"],
        "incompatible runs",
    )
    for name, count in ((DSH, 37), (KIN, 80), (SHARE, 2622)):
        a, b = full[name], quick[name]
        require(len({r["id"] for r in a["rows"]}) == len(a["rows"]) == count, name)
        require(
            fingerprint(b["sample"]) == a["digest"] == b["digest"] == FROZEN[name], name
        )
        expected = [r for r in a["rows"] if r["id"] in b["sample"]]
        require(
            expected == b["rows"] and summary(expected) == a["quick"] == b["summary"],
            name,
        )
        require(not any(s["errors"] for s in summary(a["rows"]).values()), name)
    messages = [{"ts": "2026-01-02T00:00:00Z"}] * 375 + [{"ts": "2026-01-01T00:00:00Z"}]
    q = {"asked_at": "2026-01-02T00:00:00Z", "checkpoint": "C1"}
    require(not history(messages, q), "exact-time and post-checkpoint leakage")
    q["asked_at"] = "2026-01-03T00:00:00Z"
    require(len(history(messages, q)) == 375, "checkpoint")
    s = full[SHARE]["summary"]
    require(
        s["share-all"]["judge_leak"] == 123 and s["block-all"]["human_block"] == 193,
        "negative controls",
    )
    print(
        "OK: all three samples identical to full replay, zero errors, both cutoff guards passed"
    )


if __name__ == "__main__":
    verify(*(read(Path(f)) for f in sys.argv[1:]))
