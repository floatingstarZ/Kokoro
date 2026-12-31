"""Paired SDE Mini. Only infer calls the Codex CLI. See HSOPS_PLAN.md."""

import argparse
import gzip
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mini700_data import retrieve

HERE = Path(__file__).resolve().parent
D = HERE.parent / ".kokoro/benchmarks/hsops"
S = D / "amb/sdebench"
OUT = D / "mini12"
os.umask(0o077)
os.environ.update(
    SDEBENCH_BOLTONS_HOST=str(D / "boltons"),
    SDE_CODEX_SUBSCRIPTION="1",
    DOCKER_CONTEXT="colima",
)
sys.path.insert(0, str(S / "harness"))
from hashlib import sha256

import run as amb

arms = ("none", "workspace", "hindsight")
model = "gpt-6-luna"


def put(path, data):
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if path.exists():
        if json.loads(path.read_text()) != data:
            raise ValueError("frozen " + str(path))
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x") as f:
        f.write(text)


def inputs(full=False):
    tasks = {}
    for p in sorted((S / "datasets").glob("boltons-*/tasks/main/task.json")):
        x = json.loads(p.read_text())
        tasks[x["task_id"]] = {**x, "_dir": str(p.parent), "repo": x["codebase"]}
    assert len(tasks) == 61
    if full:
        return tasks
    ids = []
    for tier, counts in [("planted", (4, 4, 2)), ("real-function", (1, 1, 0))]:
        for src, n in zip(("conversation", "history", "conversation-amended"), counts):
            pool = [
                k for k, t in tasks.items() if (t["source"], t["tier"]) == (src, tier)
            ]
            ids.extend(
                sorted(
                    pool, key=lambda k: sha256(("sde-mini12-v1/" + k).encode()).digest()
                )[:n]
            )
    assert len(set(ids)) == 12
    return {k: tasks[k] for k in ids}


def prepare(items=None):
    if items is None:
        items = inputs()
    results = json.load(
        gzip.open(D / "amb/outputs/sdebench/hindsight-codex-1/coding/boltons.json.gz")
    )["results"]
    up = {r["query_id"]: r for r in results}
    for k, t in items.items():
        r = up[k]
        assert r["query"] == t["bug_report"]
        conv = t.get("conversations", [])
        if conv and not isinstance(conv[0], list):
            conv = [conv]
        lines = [
            (d["subject"] + "\n" + d["body"] + "\n" + d["diff"], "user", "")
            for d in reversed(r["git_history"])
        ]
        lines.extend(
            (turn["text"], turn.get("role", "user"), "")
            for chat in conv
            for turn in chat
        )
        _, w = retrieve((k, t["bug_report"], lines))
        w.pop("elapsed")
        assert r["context"].startswith(
            ("## Memory", "memory=hindsight-coding arm=hscoding")
        )
        ctx = {
            "none": "",
            "workspace": w["context"],
            "hindsight": r["context"] if r["context"].startswith("## Memory") else "",
        }
        put(OUT / k / "context.json", dict(context=ctx, workspace=w, lines=len(lines)))
        print(k, t["source"], len(lines), list(map(len, ctx.values())))
    put(OUT / "selection.json", list(items))


def prompt(t, c):
    bug = t["bug_report"]
    if c:
        bug += "\n\nRelevant memory (surfaced for you by your memory system):\n" + c
    return amb.PROMPT.format(
        repo=t["repo"], bug_report=bug, instruction=amb.VARIANTS["base"]
    )


def infer(job):
    import fcntl

    k, _, a = job
    with (OUT / k / (a + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _infer(job)


def _infer(job):
    k, t, a = job
    dest = OUT / k / a
    c = json.loads((dest.parent / "context.json").read_text())["context"][a]
    msg = prompt(t, c)
    put(dest / "request.json", dict(model=model, prompt=msg, history="full", arm=a))
    if (dest / "answer.json").exists():
        return
    attempt = dest / ("attempt-%02d" % (len(list(dest.glob("attempt-*"))) + 1))
    attempt.mkdir()
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=D) as tmp:
        repo = Path(tmp) / "repo"
        amb.build_repo(t, repo, "full")
        cid = amb.start_agent_container(repo, {"HINDSIGHT_DISABLED": "1"}, "codex")
        try:
            if t.get("conversations"):
                amb.seed_transcript_files(cid, t["conversations"])
            import urllib.parse

            proxy = urllib.parse.urlparse(os.getenv("https_proxy", ""))
            opts = []
            if (
                proxy.hostname in ("localhost", "127.0.0.1")
                and proxy.scheme == "http"
                and proxy.port
            ):
                opts = [
                    "-e",
                    "HTTPS_PROXY=http://host.docker.internal:" + str(proxy.port),
                    "-e",
                    "HTTP_PROXY=http://host.docker.internal:" + str(proxy.port),
                ]
            cmd = [
                "docker",
                "exec",
                *opts,
                "-w",
                "/work",
                cid,
                "codex",
                "exec",
                "--json",
                "--disable",
                "apps",
                "-c",
                'model_reasoning_effort="high"',
                "-m",
                model,
                "--dangerously-bypass-approvals-and-sandbox",
                msg,
            ]
            with (
                (attempt / "response.jsonl").open("xb") as f,
                (attempt / "stderr").open("xb") as err,
            ):
                r = subprocess.run(cmd, timeout=300, stdout=f, stderr=err)
            raw = (attempt / "response.jsonl").read_text()
            parsed = amb._parse_codex(raw, time.monotonic() - start)
            if r.returncode or not parsed["tokens"]["input"]:
                raise ValueError("No valid Codex response " + str(attempt))
        finally:
            amb.stop_agent_container(cid)
        patch = amb.capture_source_patch(repo)
        put(
            dest / "answer.json",
            dict(
                patch=patch,
                attempt=attempt.name,
                seconds=round(parsed["elapsed"], 2),
                tokens=parsed["tokens"],
                response_sha256=sha256(raw.encode()).hexdigest(),
            ),
        )
    print("saved", k, a, round(parsed["elapsed"], 1), flush=True)


def grade(job):
    k, t, a = job
    dest = OUT / k / a
    if (dest / "grade.json").exists():
        return
    answer = (dest / "answer.json").read_bytes()
    with tempfile.TemporaryDirectory(dir=D) as tmp:
        g = amb.grade(t, json.loads(answer)["patch"], Path(tmp))
        if not ("passed" in g["pytest"] or "failed" in g["pytest"]):
            raise RuntimeError(g["pytest"])
        put(dest / "grade.json", dict(**g, answer_sha256=sha256(answer).hexdigest()))
        print(k, a, g["pytest"], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["prepare", "infer", "grade"])
    ap.add_argument("--workers", type=int, choices=range(1, 17), default=4)
    ap.add_argument("--limit", type=int)
    o = ap.parse_args()
    if o.stage == "prepare":
        return prepare()
    items = inputs()
    assert list(items) == json.loads((OUT / "selection.json").read_text())
    jobs = [
        (k, t, arms[(i + j) % 3])
        for i, (k, t) in enumerate(items.items())
        for j in range(3)
    ]
    with ThreadPoolExecutor(o.workers) as pool:
        list(pool.map(infer if o.stage == "infer" else grade, jobs[: o.limit]))


if __name__ == "__main__":
    main()
