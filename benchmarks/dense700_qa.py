"""One isolated Dense15 queue. Only 'run' invokes the original Mini700 transport."""
import argparse
import fcntl
import json
import logging
import os
import random
import statistics
import subprocess
import tempfile
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import complete_qa as c
import mini700_run as m
from mini700_data import HERE, LOCK, OUT, digest, fixed, read, require, save, sha

D = OUT.parent / "ablation700"
QA = D / "qa"
ARM = "dense15"
ORDER = ("locomo", "replay", "beam", "long", "life")
PLAN = sha((HERE / "ABLATION700_PLAN.md").read_bytes())
CODE = sha(Path(__file__).read_bytes())
SUITE_LOCK = "e84a41e6d4fb5ef6a4669d35ef5b23043e6066ca1f91e80e49c3da20fb71c17d"
FATAL = ("usage limit", "quota", "unauthorized", "authentication", "invalid schema", "workspace routing discovery failed")
RATE = ("429", "rate limit", "overloaded", "503")


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "duplicate key")
    return data


def inputs(s):
    path = D / "inputs" / s
    raw = (path / "context.json").read_bytes()
    ready = (path / "ready.json").read_bytes()
    notice = json.loads(ready, object_pairs_hook=unique)
    require(notice["suite"] == s and notice["n"] == 140 and notice["context_sha256"] == sha(raw), "bad ready " + s)
    ctx = json.loads(raw, object_pairs_hook=unique)
    with patch.object(m, "SUITES", [s]):
        ((_, conf, original),) = m.cases()
    require(isinstance(ctx, dict) and ctx.keys() == original.keys() and all(type(v) is str for v in ctx.values()), "context IDs")
    rows = {k: {**{a: r[a] for a in ("user", "group", "query", "meta")}, ARM: ctx[k]} for k, r in original.items()}
    return [(s, conf, rows)], {"ready": sha(ready), "context": sha(raw), "ids": digest(conf["ids"])}


def prepare(s, stage, bundles, evidence, answers):
    model = m.READER if stage == "infer" else m.JUDGE
    profile = digest(m.profile("C"))
    records, jobs = [], {}
    with (patch.object(m, "ARMS", [ARM]), patch.object(m, "cases", lambda: bundles),
          patch.object(m, "answers", lambda: answers)):
        tasks = m.reader_jobs() if stage == "infer" else m.judge_jobs()
        for (suite, qid, method), extra, requests in tasks:
            keys = []
            for prompt, schema in requests:
                spec = dict(model=model, schema=schema, input=sha(prompt.encode()), profile=profile,
                            cli=m.a.m.CLI, amb=m.a.upstream.SHA, effort="high", stage=stage)
                key = digest(spec)
                jobs[key] = spec, prompt
                keys.append(key)
            records.append(dict(suite=suite, id=qid, arm=method, keys=keys, **extra))
    require([r["id"] for r in records] == bundles[0][1]["ids"] and len(records) == 140, "coverage")
    manifest = dict(stage=stage, panel=digest(read(LOCK)), model=model, records=records, plan=m.PLAN,
                    extension=PLAN, transport=c.TRANSPORT, evidence=evidence, arm=ARM,
                    inputs=answers["digest"] if answers else None)
    return manifest, jobs


def append(file, obj):
    with file.open("a") as f:
        print(json.dumps(obj, ensure_ascii=False), file=f)


def status(event, **kw):
    msg = dict(at=m.stamp(), pid=os.getpid(), event=event, **kw)
    print(json.dumps(msg, ensure_ascii=False), flush=True)
    append(QA / "progress.jsonl", msg)
    body = ["# Dense15 QA", "", f"{msg['at']} · PID {os.getpid()} · {event}",
            json.dumps(kw, ensure_ascii=False), "", "|套件|输入|Reader|Judge|已核对均分|", "|---|---|---|---|---|"]
    for s in ORDER:
        dest = QA / s
        stages = []
        for st, target in (("infer", "answers.json"), ("judge", "scores.json")):
            if (dest / target).exists():
                stages.append("140 题已封存")
            elif (dest / st / "manifest.json").exists():
                stages.append(f"{len(list((dest / st / 'calls').glob('*.json')))} 份请求回执")
            else:
                stages.append("待处理")
        score = f"{read(dest / 'audit.json')['score']:.3f}%" if (dest / "audit.json").exists() else "—"
        ready = "就绪" if (D / "inputs" / s / "ready.json").exists() else "等待"
        body.append(f"| {s} | {ready} | {stages[0]} | {stages[1]} | {score} |")
    body += ["", "在途数含启动及收尾。回执数按去重请求计，含技术失败及精确复用。判分以逐套核验为准。"]
    temp = QA / "status.tmp"
    temp.write_text("\n".join(body) + "\n")
    temp.replace(D / "qa-status.md")


def classify(error):
    why = str(error).lower()
    return next((x for x in (*FATAL, *RATE, "502", "turn failed", "timeout") if x in why),
                "authentication" if "auth.json" in why or "401" in why else "transport")


def call(folder, key, job):
    spec, prompt = job
    path = folder / "calls" / (key + ".json")
    attempts = m.cached(path, spec)
    require(len(attempts) < 2 and (not attempts or attempts[-1]["status"] == "failed"), "duplicate request")
    started = time.monotonic()
    begin = m.stamp()
    with m.wire.capture(folder, key, len(attempts) + 1) as raw:
        try:
            result = m.invoke(prompt, spec["schema"], spec["model"])
        except Exception as e:
            code = classify(e)
            result = dict(status="failed", error=type(e).__name__, code=code)
            if isinstance(e, ValueError) and code == "transport":
                result["code"] = str(e)[:48]
        result["frames"] = m.wire.hashes(raw)
        if "failure" in result["frames"]:
            result["code"] = read(raw / "failure.json")["code"]
    result.update(started=begin, ended=m.stamp(), wall=round(time.monotonic()-started, 3))
    attempts.append(result)
    save(path, dict(spec=spec, attempts=attempts, digest=digest(attempts)))
    c.verify_frames(raw, result, spec)
    if result["status"] == "ok":
        c.isolation(result, spec)
    return key, result, len(attempts)


def ready_order():
    paths = {s: D / "inputs" / s / "ready.json" for s in ORDER}
    return sorted((s for s,p in paths.items() if p.is_file()), key=lambda s: paths[s].stat().st_mtime_ns)


class Queue:
    def __init__(self, workers, pool):
        self.workers = workers
        self.pool = pool
        self.limit = min(workers, 8)
        self.clean = self.streak = 0
        self.hold = 0

    def run(self, s, stage, folder, jobs):
        c.resume(folder, jobs, s, stage)
        pending, retry = [], {}
        for k, (spec, _) in jobs.items():
            old = m.cached(folder / "calls" / (k + ".json"), spec)
            if not old:
                pending.append(k)
            elif len(old) == 1 and old[-1]["status"] == "failed":
                retry[k] = time.monotonic() + 30
        random.Random(700).shuffle(pending)
        active = {}
        n = len(jobs)-len(pending)-len(retry)
        tick = n
        stop = None
        append(folder / "sessions.jsonl", dict(at=m.stamp(), workers=self.workers, limit=self.limit, code=CODE,
            manifest=digest(read(folder/"manifest.json")), runner=m.RUNNER_HASH,
            capture=sha((HERE / "mini700_capture.py").read_bytes())))
        def report(event):
            status(event, suite=s, stage=stage, complete=n, total=len(jobs), active=len(active),
                   pending=len(pending), retry=len(retry), limit=self.limit)
        report("阶段就绪")
        while active or pending or retry:
            now = time.monotonic()
            preempt = stage == "judge" and any(not (QA / name / "answers.json").exists() for name in ready_order())
            if not stop and not preempt and now >= self.hold:
                new = not active
                while len(active) < self.limit:
                    if pending:
                        k = pending.pop()
                    else:
                        k = next((r for r, t in retry.items() if t <= now), None)
                        if k is None:
                            break
                        del retry[k]
                    active[self.pool.submit(call, folder, k, jobs[k])] = k
                if new and active:
                    report("在途")
            if not active:
                require(not stop, str(stop))
                if preempt:
                    report("转入新套件推理")
                    return False
                time.sleep(max(0.05, min(3, max(self.hold, min(retry.values(), default=0) if not pending else 0)-now)))
                continue
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                del active[future]
                k, result, attempt = future.result()
                if result["status"] == "ok":
                    n += 1
                    self.clean += 1
                    self.streak = 0
                    if self.clean >= 8 and self.limit < self.workers and time.monotonic() >= self.hold:
                        self.limit = min(self.workers, self.limit + max(1, self.limit))
                        self.clean = 0
                        report("干净回执后升速")
                else:
                    self.streak += 1
                    self.clean = 0
                    self.limit = max(1, self.limit//2)
                    code = result["code"]
                    delay = (60 if code in RATE else 30) * min(3, self.streak)
                    self.hold = time.monotonic() + delay
                    if attempt == 1:
                        retry[k] = self.hold
                    else:
                        n += 1
                    if code in FATAL or self.streak >= 3:
                        stop = code
                    status("异常停发" if stop else "退避降速", suite=s, stage=stage, key=k, code=code, attempt=attempt,
                           seconds=delay, active=len(active), limit=self.limit)
            if n-tick >= 8 or not active:
                report("已落盘")
                tick = n
            if stop and not active:
                raise RuntimeError("provider stop: " + str(stop))
        return True


def usage(folder, jobs):
    totals = {"live": Counter(), "reuse": Counter()}
    for k, (spec, _) in jobs.items():
        group = "reuse" if (folder / "reuse" / (k + ".json")).exists() else "live"
        for attempt in m.cached(folder / "calls" / (k + ".json"), spec):
            totals[group].update(attempt.get("usage") or {})
    return {k: dict(v) for k, v in totals.items()}


def run_stage(s, stage, bundles, evidence, answers, queue):
    dest = QA / s
    folder = dest / stage
    target = dest / ("answers.json" if stage == "infer" else "scores.json")
    live = queue is not None and not target.exists() and not (dest / "audit.json").exists()
    manifest, jobs = prepare(s, stage, bundles, evidence, answers)
    c.seal(folder / "manifest.json", manifest, live)
    if live and not (folder / "audit.json").exists() and not queue.run(s, stage, folder, jobs):
        return None
    calls, stats = c.audit_calls(folder, jobs)
    result = c.decode(manifest, calls)
    stats.update(manifest=digest(manifest), result=result["digest"],
                 invalid=sum(bool(r.get("invalid")) for r in result["rows"]),
                 usage=usage(folder, jobs))
    c.seal(folder / "audit.json", stats, live)
    c.seal(target, result, live)
    if live:
        status("阶段已核验封存", suite=s, stage=stage, complete=len(jobs), reused=stats["reused"],
               invalid=stats["invalid"], active=0)
    return result, calls, stats


def suite(s, queue, infer_only=False):
    bundles, evidence = inputs(s)
    ans, readers, rs = run_stage(s, "infer", bundles, evidence, None, queue)
    if infer_only:
        return
    grade = run_stage(s, "judge", bundles, evidence, ans, queue)
    if grade is None:
        return
    scores, judges, js = grade
    with patch.object(c, "SUITES", (s,)):
        rows = c.ledger(bundles, ans, scores, readers, judges)
    dest = QA / s
    write = queue is not None and not (dest / "audit.json").exists()
    csv = c.csv_bytes(rows)
    c.immutable_bytes(dest / "ledger.csv", csv, write)
    report = dict(suite=s, method=ARM, n=len(rows), invalid=sum(r["invalid"] for r in rows),
                  score=100*statistics.mean(r["score"] for r in rows),
                  memory=statistics.mean(r["memory"] for r in rows),
                  inputs=evidence, infer=rs, judge=js, ledger=sha(csv))
    c.seal(dest / "audit.json", report, write)
    if write:
        status("分套核验完成", suite=s, score=report["score"], invalid=report["invalid"], active=0)
    return rows, report


def aggregate(write):
    rows, reports = [], {}
    for s in ORDER:
        data, report = suite(s, None)
        reports[s] = report
        rows.extend(data)
    require(len({(r["suite"], r["qid"]) for r in rows}) == len(rows) == 700, "coverage")
    csv = c.csv_bytes(rows)
    result = dict(method=ARM, n=len(rows), plan=PLAN, panel=digest(read(LOCK)), ledger=sha(csv),
                  invalid=sum(r["invalid"] for r in rows),
                  score=statistics.mean(r["score"] for r in reports.values()), suites=reports)
    c.immutable_bytes(QA / "ledger.csv", csv, write)
    c.seal(QA / "audit.json", result, write)
    return result


def work(queue):
    waiting = False
    while True:
        ready = ready_order()
        infer = [s for s in ready if not (QA / s / "answers.json").exists()]
        judge = [s for s in ready if not (QA / s / "audit.json").exists()]
        if infer or judge:
            waiting = False
            suite((infer or judge)[0], queue, bool(infer))
        elif len(ready) == len(ORDER):
            result = aggregate(True)
            status("全量验算通过", n=700, score=result["score"], invalid=result["invalid"], active=0)
            return
        else:
            require(not (D / "context-blocked.txt").exists(), "context-blocked.txt")
            if not waiting:
                status("等待输入", missing=[s for s in ORDER if s not in ready], active=0)
                waiting = True
            time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "check"))
    parser.add_argument("--suite", choices=ORDER)
    parser.add_argument("--workers", type=int, choices=range(1,16), default=15)
    args = parser.parse_args()
    logging.getLogger("memory_bench.dataset.beam").setLevel(logging.WARNING)
    os.umask(0o077)
    require(PLAN == (D / "plan.sha256").read_text().split()[0]
            == "af9b11243290fa887a4a18db323db4987250be1eabf895935c7c9a907c98c009", "plan")
    require(sha(LOCK.read_bytes()) == SUITE_LOCK, "Mini700 drift")
    for name, folder in (("TMPDIR", "qa-tmp"), ("TIKTOKEN_CACHE_DIR", "qa-tokens")):
        os.environ[name] = str(D / folder)
    if args.action == "check":
        result = suite(args.suite, None)[1] if args.suite else aggregate(False)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    require(args.suite is None, "run handles all suites")
    QA.mkdir(parents=True, exist_ok=True)
    with (QA / "process.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            import kokoro.codex.client as client
            scratch = D / "qa-tmp"
            scratch.mkdir(exist_ok=True)
            (D / "qa-tokens").mkdir(exist_ok=True)
            tempfile.tempdir = str(scratch)
            def private_tmp(**opts):
                return tempfile.TemporaryDirectory(**{**opts, "dir":str(scratch)})
            m.wire.install(m.experiment)
            status("独立池启动", workers=args.workers, code=CODE, active=0)
            with (patch.object(client, "tempfile", SimpleNamespace(TemporaryDirectory=private_tmp)),
                  ThreadPoolExecutor(max_workers=args.workers) as pool):
                work(Queue(args.workers, pool))
        except BaseException as exc:
            status("停发待核查", error=type(exc).__name__, detail=str(exc)[:180], active=0)
            raise


if __name__ == "__main__":
    main()
