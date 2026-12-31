"""Audit frozen artifacts and optionally regrade patches. No Reader/Judge calls."""

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import hsops_report as report
import sde_mini as s
import tiktoken


def replay(job):
    k, t, a = job
    dest = s.OUT / k / a
    answer = report.read(dest / "answer.json")
    orig = report.read(dest / "grade.json")
    ctx = report.read(dest.parent / "context.json")["context"][a]
    assert report.read(dest / "request.json") == dict(
        model=s.model, arm=a, history="full", prompt=s.prompt(t, ctx)
    )
    log = dest / answer["attempt"] / "response.jsonl"
    trace = [json.loads(l) for l in log.read_text().splitlines()]
    assert [x["type"] for x in trace if x["type"].startswith("turn.")] == [
        "turn.started",
        "turn.completed",
    ]
    assert trace[-1]["usage"]["input_tokens"] == answer["tokens"]["input"]
    assert orig["applied"] and answer["patch"]
    failures = [l for l in orig["output"].splitlines() if l.startswith("FAILED ")]
    assert all(l.startswith("FAILED tests/test_hidden.py::") for l in failures)
    assert bool(failures) != orig["resolved"]
    if "--regrade" in sys.argv:
        with tempfile.TemporaryDirectory(dir=s.D) as tmp:
            g = s.amb.grade(t, answer["patch"], Path(tmp))
            assert g["resolved"] == orig["resolved"] and g["applied"]
            assert [
                l for l in g["output"].splitlines() if l.startswith("FAILED ")
            ] == failures
    return (
        a,
        len(enc.encode(ctx, disallowed_special=())),
        answer["seconds"],
        answer["tokens"]["cache_read"],
        int(not failures),
    )


if __name__ == "__main__":
    enc = tiktoken.get_encoding("o200k_base")
    jobs = [(k, t, a) for k, t in s.inputs().items() for a in s.arms]
    with ThreadPoolExecutor(4) as pool:
        res = list(pool.map(replay, jobs))
    for arm in s.arms:
        part = [row for row in res if row[0] == arm]
        print(
            arm,
            "memory_tokens/seconds/cache_tokens/first_success",
            *[round(sum(v), 2) for v in list(zip(*part))[1:]],
        )
    for pat in ("reflect13", "mini12"):
        base = s.D / pat
        files = list(base.rglob("*.json")) + list(base.rglob("*.jsonl"))
        print(
            pat,
            "files",
            len(files),
            "wall seconds",
            round(
                max(x.stat().st_mtime for x in files)
                - min(x.stat().st_mtime for x in files),
                1,
            ),
        )
    rows = report.reflect()
    print("Reflect available tokens", rows["tokens"])
