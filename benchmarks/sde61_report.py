"""Independently validate first submissions, cluster by task and optionally rerun pytest."""

import argparse, csv, json, statistics, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tiktoken
import numpy as np
from sde61 import s, ROOT, MINI, load, digest

NAMES = {
    "none": "No Memory",
    "workspace": "KoKoRo Workspace",
    "hindsight": "Hindsight Reflect 回放",
}
NOTES = s.HERE.parent / "research/memory/Notes"
ENC = tiktoken.get_encoding("o200k_base")


def check_sources(tasks, n):
    import gzip
    from mini700_data import digest as hash_object

    for r in range(1, n + 1):
        source = (
            s.D / f"amb/outputs/sdebench/hindsight-codex-{r}/coding/boltons.json.gz"
        )
        with gzip.open(source) as fh:
            upstream = json.load(fh)["results"]
        assert len(upstream) == 61 and {a["query_id"] for a in upstream} == set(tasks)
        empty = 0
        for item in upstream:
            q = item["query_id"]
            task = tasks[q]
            assert item["query"] == task["bug_report"]
            packet = load(ROOT / f"r{r}" / q / "context.json")
            assert (
                packet["workspace"]
                == load(ROOT / "r1" / q / "context.json")["workspace"]
            )
            assert (
                packet["context"]["none"] == ""
                and packet["context"]["workspace"] == packet["workspace"]["context"]
            )
            ctx = item["context"]
            if not ctx.startswith("## Memory (reflect)"):
                assert ctx == "memory=hindsight-coding arm=hscoding"
                empty += 1
                ctx = ""
            assert packet["context"]["hindsight"] == ctx
            texts = [
                [
                    "\n".join([commit[f] for f in ("subject", "body", "diff")]),
                    "user",
                    "",
                ]
                for commit in item["git_history"][::-1]
            ]
            chats = task.get("conversations", [])
            if chats and isinstance(chats[0], dict):
                chats = [chats]
            texts.extend(
                [entry["text"], entry.get("role", "user"), ""]
                for chat in chats
                for entry in chat
            )
            assert hash_object(texts) == packet["workspace"]["history"]
        assert empty == [6, 10, 12][r - 1]


def inspect(job):
    n, t, a = job
    q = t["task_id"]
    d = ROOT / f"r{n}" / q / a
    ctx = load(d.parent / "context.json")["context"][a]
    msg = t["bug_report"]
    if ctx:
        msg += "\n\nRelevant memory (surfaced for you by your memory system):\n" + ctx
    prompt = s.amb.PROMPT.format(
        repo=t["codebase"], bug_report=msg, instruction=s.amb.VARIANTS["base"]
    )
    assert load(d / "request.json") == dict(
        arm=a, model="gpt-6-luna", prompt=prompt, history="full"
    )
    ans = load(d / "answer.json")
    stream = d / ans["attempt"] / "response.jsonl"
    assert digest(stream) == ans["response_sha256"]
    events = [json.loads(l) for l in stream.read_text().splitlines()]
    assert [e["type"] for e in events if e["type"].startswith("turn.")] == [
        "turn.started",
        "turn.completed",
    ]
    usage = events[-1]["usage"]
    assert all(
        usage[x] == ans["tokens"][y]
        for x, y in [
            ("input_tokens", "input"),
            ("output_tokens", "output"),
            ("cached_input_tokens", "cache_read"),
        ]
    )
    grade = load(d / "grade.json")
    assert grade["answer_sha256"] == digest(d / "answer.json")
    status = grade["output"].strip().splitlines()[-1]
    assert status == grade["pytest"]
    passed = bool(
        grade["applied"]
        and "passed" in status
        and "failed" not in status
        and "error" not in status
    )
    assert passed == grade["resolved"]
    fails = [
        l.split(" - ")[0]
        for l in grade["output"].splitlines()
        if l.startswith("FAILED ")
    ]
    hidden = any(l.startswith("FAILED tests/test_hidden.py::") for l in fails)
    visible = any(not l.startswith("FAILED tests/test_hidden.py::") for l in fails)
    assert not passed or not fails
    reused = n == 1 and q in load(MINI / "selection.json")
    if reused:
        for name in ["request.json", "answer.json", "grade.json"]:
            assert digest(d / name) == digest(MINI / q / a / name)
    return dict(
        task=q,
        source=t["source"],
        tier=t["tier"],
        round=n,
        arm=a,
        reused=int(reused),
        success=int(passed),
        hidden=int(hidden),
        visible=int(visible),
        empty_patch=int(not ans["patch"].strip()),
        memory=len(ENC.encode(ctx, disallowed_special=())),
        seconds=ans["seconds"],
        input=usage["input_tokens"],
        output=usage["output_tokens"],
        cache=usage["cached_input_tokens"],
        attempts=len(list(d.glob("attempt-*"))),
        request=digest(d / "request.json"),
        response=digest(stream),
        answer=digest(d / "answer.json"),
        grade=digest(d / "grade.json"),
    )


def regrade(job, verify_only=False):
    n, t, a = job
    q = t["task_id"]
    d = ROOT / f"r{n}" / q / a
    dst = d / "replay.json"
    ref = load(d / "grade.json")
    if verify_only:
        assert dst.is_file(), str(dst)
    if not dst.exists():
        with tempfile.TemporaryDirectory(dir=s.D) as tmp:
            g = s.amb.grade(t, load(d / "answer.json")["patch"], Path(tmp))
            assert "passed" in g["pytest"] or "failed" in g["pytest"]
            s.put(dst, dict(**g, answer_sha256=digest(d / "answer.json")))
    current = load(dst)
    for field in ["answer_sha256", "applied", "resolved"]:
        assert current[field] == ref[field], (q, a, field)

    def summary(x):
        return x["pytest"].rsplit(" in ", 1)[0]

    assert summary(current) == summary(ref), (q, a, summary(current), summary(ref))


def interval(x, groups):
    rng = np.random.default_rng(6103)
    order = sorted(set(groups))
    sums = np.array([sum(v for g, v in zip(groups, x) if g == k) for k in order])
    counts = np.array([groups.count(k) for k in order])
    picks = rng.integers(0, len(order), (10000, len(order)))
    values = 100 * sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    return [round(float(v), 2) for v in np.percentile(values, [2.5, 97.5])]


def summarize(rows, families=None):
    arms = {k: [x for x in rows if x["arm"] == k] for k in NAMES}
    summary = {}
    for k, rr in arms.items():
        assert len(rr) == len(rows) // 3
        passed = [x["success"] for x in rr]
        qids = [families[x["task"]] if families else x["task"] for x in rr]

        def counts(**query):
            group = [r for r in rr if all(r[key] == v for key, v in query.items())]
            return [sum(g["success"] for g in group), len(group)]

        summary[k] = dict(
            n=len(rr),
            good=sum(passed),
            accuracy=round(100 * statistics.mean(passed), 2),
            ci=interval(passed, qids),
            bySource={
                v: counts(source=v)
                for v in ["history", "conversation", "conversation-amended"]
            },
            byTier={v: counts(tier=v) for v in ["planted", "real-function"]},
            byRound=[counts(round=n) for n in sorted(set(x["round"] for x in rr))],
            empty=sum(not x["memory"] for x in rr),
            hidden=sum(x["hidden"] for x in rr),
            visible=sum(x["visible"] for x in rr),
            tokens=sum(x["input"] + x["output"] for x in rr),
            cached=sum(x["cache"] for x in rr),
            memory=round(statistics.mean(x["memory"] for x in rr), 1),
            seconds=round(statistics.mean(x["seconds"] for x in rr), 1),
        )
    pairs = []
    for a, b in [
        ("workspace", "none"),
        ("hindsight", "none"),
        ("hindsight", "workspace"),
    ]:
        assert [(x["task"], x["round"]) for x in arms[a]] == [
            (x["task"], x["round"]) for x in arms[b]
        ]
        delta = [x["success"] - y["success"] for x, y in zip(arms[a], arms[b])]
        pairs.append(
            dict(
                a=a,
                b=b,
                up=delta.count(1),
                down=delta.count(-1),
                pp=round(statistics.mean(delta) * 100, 2),
                ci=interval(delta, qids),
            )
        )
    return dict(arms=summary, pairs=pairs)


def run(n, rerun=False, verify_only=False, workers=4):
    lock = load(ROOT / "frozen.json")
    assert lock["runner"] == digest(s.HERE / "sde_mini.py") and lock["plan"] == digest(
        s.HERE / "SDE61_PLAN.md"
    )
    assert lock["harness"] == digest(s.S / "harness/run.py")
    assert len(lock["contexts"]) == 183 and all(
        digest(ROOT / p) == v for p, v in lock["contexts"].items()
    )
    tasks = s.inputs(True)
    check_sources(tasks, n)
    jobs = [(r, t, a) for r in range(1, n + 1) for t in tasks.values() for a in NAMES]
    rows = [inspect(job) for job in jobs]
    assert sum(x["reused"] for x in rows) == 36
    assert len(rows) == 183 * n
    if rerun:
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(regrade, jobs))
    elif verify_only:
        for job in jobs:
            regrade(job, True)
    full = summarize(rows)
    hold = summarize(
        [x for x in rows if x["task"] not in load(MINI / "selection.json")]
    )
    assert hold["arms"]["workspace"]["n"] == 49 * n
    full.update(
        remaining49=hold,
        rounds=n,
        entries=len(rows),
        digest=s.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
        manifest=digest(ROOT / "frozen.json"),
    )
    if n == 3:
        # Exploratory sensitivity, after observing rounds one and two.
        families = {k: t["bug_report"] for k, t in tasks.items()}
        assert len(set(families.values())) == 28
        pilot = {families[k] for k in load(MINI / "selection.json")}
        assert len(pilot) == 12
        other = [row for row in rows if families[row["task"]] not in pilot]
        assert len(other) == 33 * n * 3
        full["cluster28"] = summarize(rows, families)
        full["remaining33"] = summarize(other, families)
        assert all(
            full["cluster28"]["arms"][k]["good"] == v["good"]
            for k, v in full["arms"].items()
        )
        for row in rows:
            row["report_sha"] = s.sha256(families[row["task"]].encode()).hexdigest()
            row["pilot_report"] = int(families[row["task"]] in pilot)
    ss = ROOT / f"summary-r{n}.json"
    s.put(ss, full)
    print(json.dumps(full["arms"], indent=1))
    print(full["pairs"])
    if n == 3:
        with (NOTES / "SDE61.csv").open("w", newline="") as fp:
            w = csv.DictWriter(fp, list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return full


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--rounds", type=int, default=3, choices=[1, 2, 3])
    p.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--regrade", action="store_true")
    action.add_argument("--verify-replay", action="store_true")
    args = p.parse_args()
    run(args.rounds, args.regrade, args.verify_replay, args.workers)
