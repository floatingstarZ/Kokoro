"""Observer for Codex run timing and per-attempt usage, including validation failures."""

import csv
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from hs900_common import D, filehash, read, save
from hs900_weekly import guard


def path(raw: Path):
    return raw.parents[2] / "usage" / raw.parent.name / raw.name


def install(wire):
    """Observe only this process's frame wrapper. Do not change prompts or returned messages."""
    if getattr(wire.capture, "measured", False):
        return
    original = wire.capture
    recv = wire.Frames.recv

    @contextmanager
    def timed(folder, key, n):
        guard.take(folder.name)  # Before any attempt file or API call, including retries.
        with original(folder, key, n) as root:
            target = path(root)
            save(target / "start.json", dict(start=time.time(), pid=os.getpid()))
            try:
                yield root
            finally:
                save(target / "end.json", dict(end=time.time(), pid=os.getpid()))

    def observed(self, *args, **kwargs):
        frame = recv(self, *args, **kwargs)
        obj = json.loads(frame)
        guard.observe(obj)
        if obj.get("method") == "thread/tokenUsage/updated":
            # This event can also carry account metadata. Only store numeric token counts.
            totals = (obj["params"].get("tokenUsage") or {}).get("total") or {}
            values = {
                k: totals[k]
                for k in (
                    "inputTokens",
                    "cachedInputTokens",
                    "outputTokens",
                    "reasoningOutputTokens",
                    "totalTokens",
                )
                if type(totals.get(k)) is int
            }
            if values:
                save(path(self.root) / "tokens.json", values, update=True)
        return frame

    timed.measured = True
    wire.capture = timed
    wire.Frames.recv = observed


def receipt(raw, record):
    target = path(raw)
    a, b = read(target / "start.json"), read(target / "end.json")
    assert a["pid"] == b["pid"] and a["start"] <= b["end"]
    f = target / "tokens.json"
    usage = read(f) if f.exists() else {}
    if record.get("usage"):
        assert all(v == record["usage"].get(k) for k, v in usage.items()), raw
        usage = record["usage"]
    return usage, dict(
        pid=a["pid"],
        start=a["start"],
        end=b["end"],
        usage_sha=filehash(f) if f.exists() else None,
    )


def audit():
    qa = D / "qa"
    native = D / "audit/native/http.csv"
    with native.open(newline="") as f:
        previous = max(float(row["end"]) for row in csv.DictReader(f))
    result = {}
    for stage, target in (("infer", "answers.json"), ("judge", "scores.json")):
        d = qa / stage
        with (d / "ledger.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        sessions = {v["pid"]: v for v in map(read, d.glob("session-*.json"))}
        events = []
        for r in rows:
            p = int(r["pid"])
            assert p in sessions and 0 < sessions[p]["workers"] <= 16
            key, n = r["key"], int(r["attempt"])
            record = read(d / "calls" / (key + ".json"))["attempts"][n - 1]
            u, info = receipt(d / "raw" / key / str(n), record)
            assert all(str(info[k] or "") == r[k] for k in info)
            assert (u.get("inputTokens") or 0) == int(r["input"] or 0)
            assert info["start"] >= previous, (stage, key, info["start"], previous)
            events.extend([(info["start"], 1, p), (info["end"], -1, p)])
        depth = peak = 0
        for when, change, pid in sorted(events):
            depth += change
            peak = max(peak, depth)
            assert 0 <= depth <= sessions[pid]["workers"] <= 16
        assert depth == 0
        first = min(events)[0]
        last = max(events)[0]
        previous = (qa / target).stat().st_mtime
        assert last <= previous + 0.002
        result[stage] = dict(
            attempted=len(rows),
            peak=peak,
            first=first,
            last=last,
            sealed=previous,
            pid=sorted(sessions),
            usage_events=sum(bool(r["usage_sha"]) for r in rows),
            failed=sum(r["status"] != "ok" for r in rows),
            missing_usage=sum(not r["input"] for r in rows),
            ledger=filehash(d / "ledger.csv"),
        )
    save(D / "audit/qa-timing.json", result)
    print("Isolated QA intervals", result)


if __name__ == "__main__":
    os.umask(0o077)
    audit()
