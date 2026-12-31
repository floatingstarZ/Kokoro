"""Run a frozen Mini700 inference stage and an independently cached judging stage."""

import argparse
import fcntl
import json
import logging
import os
import random
import subprocess
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from types import SimpleNamespace

import alignment_amb as a
from memory_bench.runner import _score_mcq
from mini700_data import (
    ARMS,
    HERE,
    LOCK,
    OUT,
    PLAN,
    SUITES,
    digest,
    fixed,
    read,
    require,
    save,
    sha,
)
from mini700_transport import check_output, invoke, profile, experiment
import mini700_capture as wire

RUNNER_HASH = sha((HERE / "mini700_run.py").read_bytes())
READER = "gpt-6-luna"
JUDGE = "gpt-6.1-sol"


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def schema_for(schema):
    props = dict(schema.properties)
    if "reasoning" in props:
        props["reasoning"] = dict(
            type="string",
            description="Only a brief public evidence citation or an empty string. No private reasoning.",
        )
    return dict(
        type="object",
        properties=props,
        required=schema.required,
        additionalProperties=False,
    )


class Capture:
    def __init__(self):
        self.tasks = []

    def generate(self, prompt, schema):
        self.tasks.append((prompt, schema_for(schema)))
        return dict(
            reasoning="",
            answer="placeholder",
            choice="a",
            score=0,
            correct=False,
            reason="placeholder",
        )


def cases():
    lock = read(LOCK)
    require(lock["plan"] == PLAN, "plan drift")
    for s in SUITES:
        data = read(OUT / s / "blind.json")
        conf = lock["panels"][s]
        require(
            list(data) == conf["ids"]
            and len(data) == 140
            and digest(
                {
                    k: {a: b for a, b in c.items() if a != "trace"}
                    for k, c in data.items()
                }
            )
            == conf["blind"],
            "panel drift",
        )
        yield s, conf, data


def reader_jobs():
    for s, conf, data in cases():
        ds = a.get_dataset(a.NAMES[s])
        for k, c in data.items():
            for arm in ARMS:
                ctx = c[arm]

                def render(query, context, meta=None, ds=ds, conf=conf):
                    return ds.build_rag_prompt(
                        query, context, ds.task_type, conf["split"], None, meta
                    )

                cap = Capture()
                a.RAGMode(cap).answer_from_context(
                    c["query"], ctx, ds.task_type, dict(c["meta"], _prompt_fn=render)
                )
                (job,) = cap.tasks
                yield (
                    (s, k, arm),
                    dict(memory=a.count_tokens(ctx), context=sha(ctx.encode())),
                    [job],
                )


def answers():
    obj = read(OUT / "answers.json")
    require(
        obj["digest"] == digest(obj["rows"])
        and obj["panel"] == digest(read(LOCK))
        and len(obj["rows"]) == 2100,
        "answers",
    )
    return obj


def judge_jobs():
    rows = {(r["suite"], r["id"], r["arm"]): r for r in answers()["rows"]}
    for s, conf, data in cases():
        ds = a.get_dataset(a.NAMES[s])
        gold = read(OUT / s / "gold.json")
        require(digest(gold) == conf["gold"], "key drift")
        for k, c in data.items():
            g = gold[k]
            meta = g["meta"]
            for arm in ARMS:
                r = rows[s, k, arm]
                ans = r["answer"]
                cap = Capture()
                extra = dict(reader=r["keys"][0])
                if ans is None:
                    extra.update(score=0, invalid=True)
                elif not c[arm] and arm != "none":
                    extra.update(score=0, empty=True)
                elif ds.task_type == "mcq":
                    extra["score"] = int(_score_mcq(ans, g["answers"])[0])
                elif s == "beam":
                    ds.score_result(
                        SimpleNamespace(
                            query=c["query"],
                            answer=ans,
                            gold_answers=g["answers"],
                            meta=meta,
                            query_id=k,
                        ),
                        cap,
                    )
                    require(
                        len(cap.tasks) == (len(meta["rubric"]) or 1), "rubric count"
                    )
                else:
                    fn = (
                        ds.get_judge_prompt_fn(
                            meta.get("question_type") or meta.get("category"), meta=meta
                        )
                        if hasattr(ds, "get_judge_prompt_fn")
                        else ds.build_judge_prompt
                    )
                    a.GeminiJudge(llm=cap).score(c["query"], ans, g["answers"], fn)
                    require(len(cap.tasks) == 1, "judge")
                yield (s, k, arm), extra, cap.tasks


def cached(path, spec):
    if not path.exists():
        return []
    data = read(path)
    require(
        data["spec"] == spec and data["digest"] == digest(data["attempts"]),
        "corrupt receipt",
    )
    attempts = data["attempts"]
    require(
        1 <= len(attempts) <= 2 and all(z["status"] == "failed" for z in attempts[:-1]),
        "attempts",
    )
    if attempts[-1]["status"] == "ok":
        check_output(spec["schema"], attempts[-1]["output"])
    return attempts


def batch(folder, jobs, workers, live):
    require(1 <= workers <= 16, "maximum concurrency is 16")
    pending = []
    retries = []
    finished = {}
    for key, (spec, prompt) in jobs.items():
        path = folder / "calls" / (key + ".json")
        attempts = cached(path, spec)
        if attempts and (attempts[-1]["status"] == "ok" or len(attempts) == 2):
            finished[key] = attempts[-1]
        else:
            pending.append(key)
            if attempts:
                retries.append(key)
    print(
        stamp(), folder.name, len(jobs), "unique", len(pending), "pending", flush=True
    )
    if not pending:
        return finished
    require(live, "missing requests, use --run to execute")
    require(
        subprocess.check_output(["codex", "--version"], text=True).strip() == a.m.CLI,
        "CLI",
    )
    random.Random(700).shuffle(pending)
    retry_keys = set(retries)
    # Re-establish a clean service window on untouched jobs before spending final attempts.
    pending.sort(key=lambda key: key not in retry_keys)

    def call(key):
        spec, prompt = jobs[key]
        path = folder / "calls" / (key + ".json")
        attempts = cached(path, spec)
        start = time.monotonic()
        with wire.capture(folder, key, len(attempts) + 1) as raw:
            try:
                result = invoke(prompt, spec["schema"], spec["model"])
            except Exception as e:
                result = dict(
                    status="failed",
                    error=type(e).__name__,
                    code=str(e)[:48] if type(e) == ValueError else "transport",
                )
            result["frames"] = wire.hashes(raw)
            if "failure" in result["frames"]:
                result["code"] = read(raw / "failure.json")["code"]
            if result["status"] == "ok" and getattr(experiment.start, "mini700", False):
                require(
                    set(result["frames"]) == {"request", "response"},
                    "missing raw frames",
                )
        result.update(ended=stamp(), wall=round(time.monotonic() - start, 3))
        attempts.append(result)
        save(path, dict(spec=spec, attempts=attempts, digest=digest(attempts)))
        return key, result, len(attempts)

    start = time.monotonic()
    limit = min(12, workers)
    active = set()
    count = bad = 0
    tick = start
    with ThreadPoolExecutor(workers) as pool:
        while active or pending:
            while pending and len(active) < limit:
                if pending[-1] in retry_keys and len(active) >= min(12, workers):
                    break
                active.add(pool.submit(call, pending.pop()))
            done, active = wait(active, return_when=FIRST_COMPLETED)
            for f in done:
                k, r, num = f.result()
                count += 1
                if r["status"] == "failed":
                    print(
                        stamp(), "error", k[:10], num, r["error"], r["code"], flush=True
                    )
                    require(
                        r["code"]
                        not in (
                            "workspace routing discovery failed",
                            "usage limit",
                            "quota",
                            "unauthorized",
                            "invalid schema",
                        ),
                        "provider stopped",
                    )
                    bad += 1
                    if bad >= 3:
                        limit = min(limit, 4)
                        require(bad < 5, "repeated errors, stop before final retries")
                    if num == 1:
                        pending.insert(0, k)
                    if r["code"] in ("rate limit", "429", "overloaded", "503"):
                        time.sleep(12)
                if r["status"] == "ok" or num == 2:
                    finished[k] = r
            if count >= max(10, limit) or not active:
                now = time.monotonic()
                rate = count / (now - tick)
                msg = dict(
                    at=stamp(),
                    limit=limit,
                    complete=len(finished),
                    total=len(jobs),
                    failedAttempts=bad,
                    rps=round(rate, 2),
                    elapsed=round(now - start, 1),
                )
                print(json.dumps(msg), flush=True)
                with (folder / "throughput.jsonl").open("a") as f:
                    print(json.dumps(msg), file=f)
                require(
                    count < 5 or bad < count * 0.6, "excess failures, inspect receipts"
                )
                # A burst after server queuing is a poor reference for sustained throughput.
                # Step down on errors or >18 seconds per slot, otherwise probe capacity.
                seconds_per_slot = limit / rate
                if bad > count * 0.04:
                    limit = max(1, limit // 2)
                elif seconds_per_slot > 18 and limit > 8:
                    limit = max(8, limit - 4)
                elif not bad and (limit < 8 or seconds_per_slot < 12):
                    limit = min(workers, limit + min(limit, 12))
                tick = now
                count = bad = 0
    return finished


def run(stage, workers, live, revision):
    folder = OUT / ("inference" if stage == "infer" else "judge-" + revision)
    folder.mkdir(exist_ok=True, parents=True)
    target = OUT / "answers.json" if stage == "infer" else folder / "scores.json"
    # A sealed stage is read-only. Lost receipts need to be restored, never regenerated.
    if target.exists():
        live = False
    model = READER if stage == "infer" else JUDGE
    records = []
    jobs = {}
    profile_id = digest(profile("C"))
    for (s, k, arm), extra, requests in (
        reader_jobs() if stage == "infer" else judge_jobs()
    ):
        keys = []
        for prompt, schema in requests:
            spec = dict(
                model=model,
                schema=schema,
                input=sha(prompt.encode()),
                profile=profile_id,
                cli=a.m.CLI,
                amb=a.upstream.SHA,
                effort="high",
                stage=stage,
            )
            key = digest(spec)
            jobs[key] = (spec, prompt)
            keys.append(key)
        records.append(dict(suite=s, id=k, arm=arm, keys=keys, **extra))
    require(len(records) == 2100, "coverage")
    manifest = dict(
        stage=stage,
        panel=digest(read(LOCK)),
        model=model,
        records=records,
        plan=PLAN,
        transport=sha((HERE / "mini700_transport.py").read_bytes()),
        inputs=answers()["digest"] if stage == "judge" else None,
    )
    if live and not (folder / "manifest.json").exists():
        save(folder / "manifest.json", manifest)
        save(
            folder / "start.json",
            dict(
                at=stamp(),
                code=RUNNER_HASH,
                manifest=digest(manifest),
            ),
        )
    require(
        read(folder / "manifest.json") == manifest
        and read(folder / "start.json")["manifest"] == digest(manifest),
        "manifest drift",
    )
    if live:
        with (folder / "sessions.jsonl").open("a") as log:
            print(
                json.dumps(
                    dict(
                        at=stamp(),
                        code=RUNNER_HASH,
                        workers=workers,
                        capture=sha((HERE / "mini700_capture.py").read_bytes()),
                    )
                ),
                file=log,
            )
    results = batch(folder, jobs, workers, live)
    for r in records:
        calls = [results[k] for k in r["keys"]]
        valid = all(x["status"] == "ok" for x in calls)
        if not valid:
            r["invalid"] = True
        if stage == "infer":
            response = calls[0].get("output", {})
            r["answer"] = (
                response.get("choice", "").strip().lower().strip("(). ")
                if valid and "choice" in response
                else response.get("answer")
            )
        elif calls:
            scores = [
                x["output"].get("score", x["output"].get("correct"))
                for x in calls
                if x["status"] == "ok"
            ]
            r["score"] = sum(scores) / len(scores) if valid else 0
    obj = dict(panel=manifest["panel"], digest=digest(records), rows=records)
    fixed(target, obj)
    print(
        stamp(),
        target.name,
        obj["digest"],
        sum(bool(r.get("invalid")) for r in records),
        "invalid",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["infer", "judge", "all"])
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--run", action="store_true")
    p.add_argument("--revision", default="v1")
    args = p.parse_args()
    if not (1 <= args.workers <= 16 and args.revision.isalnum()):
        p.error("workers must be 1–16 and revision must be alphanumeric")
    logging.getLogger("memory_bench.dataset.beam").setLevel(logging.WARNING)
    os.umask(0o077)
    wire.install(experiment)
    with (OUT / "run.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for phase in ["infer", "judge"]:
            if args.stage in (phase, "all"):
                run(phase, args.workers, args.run, args.revision)
