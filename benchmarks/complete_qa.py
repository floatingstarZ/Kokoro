"""Mini700 extension: four frozen suites per method. Only infer and judge are live."""

import argparse
import csv
import fcntl
import io
import json
import logging
import os
import statistics
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import mini700_run as m
from locomo140 import LAB as V017
from mini700_data import HERE, LOCK, OUT, digest, fixed, read, require, save, sha
from mini700_io import verify_frames

ROOT = OUT.parent / "complete"
QA = ROOT / "qa"
METHODS = ("mem0", "rawrag")
SUITES = ("long", "replay", "beam", "life")
LEGACY = {"infer": OUT / "inference", "judge": OUT / "judge-v1"}
TRANSPORT = sha((HERE / "mini700_transport.py").read_bytes())
EXTENSION = sha((HERE / "COMPLETE_PLAN.md").read_bytes())


def panels(methods, legacy=False):
    bundles = []
    for suite, conf, original in m.cases():
        if suite not in SUITES:
            continue
        additions = {}
        for arm in methods:
            if not legacy:
                ctx = read(ROOT / arm / suite / "context.json")
                require(
                    isinstance(ctx, dict)
                    and ctx.keys() == original.keys()
                    and all(type(t) is str for t in ctx.values()),
                    f"bad contexts {arm} {suite}",
                )
                additions[arm] = ctx
        rows = {
            k: {**r, **{a: data[k] for a, data in additions.items()}}
            for k, r in original.items()
        }
        bundles.append((suite, conf, rows))
    require(tuple(s for s, _, _ in bundles) == SUITES, "suite order")
    return bundles


def prepare(stage, methods, bundles, answers):
    # Only substitute the inputs to the frozen generators, before starting any workers.
    model = m.READER if stage == "infer" else m.JUDGE
    profile = digest(m.profile("C"))
    jobs = {}
    records = []
    with (
        patch.object(m, "ARMS", methods),
        patch.object(m, "cases", lambda: bundles),
        patch.object(m, "answers", lambda: answers),
    ):
        tasks = m.reader_jobs() if stage == "infer" else m.judge_jobs()
        for (s, k, arm), extra, requests in tasks:
            keys = []
            for prompt, schema in requests:
                spec = {
                    "model": model,
                    "schema": schema,
                    "input": sha(prompt.encode()),
                    "profile": profile,
                    "cli": m.a.m.CLI,
                    "amb": m.a.upstream.SHA,
                    "effort": "high",
                    "stage": stage,
                }
                key = digest(spec)
                jobs[key] = (spec, prompt)
                keys.append(key)
            records.append(dict(suite=s, id=k, arm=arm, keys=keys, **extra))
    require(len(records) == 560 * len(methods), "incomplete manifest")
    manifest = {
        "stage": stage,
        "panel": digest(read(LOCK)),
        "model": model,
        "records": records,
        "plan": m.PLAN,
        "transport": TRANSPORT,
        "inputs": answers["digest"] if stage == "judge" else None,
    }
    return manifest, jobs


def immutable_bytes(path, data, write):
    if write and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(data)
        Path(temp.name).replace(path)
    require(path.read_bytes() == data, f"changed {path.name}")


def seal(path, data, write):
    if write:
        fixed(path, data)
    require(read(path) == data, f"drift {path}")


def sources(method, stage):
    return [
        LEGACY[stage],
        *(V017 / method_id / stage for method_id in METHODS),
        *(QA / other / stage for other in METHODS if other != method),
    ]


def resume(folder, jobs, method, stage):
    """Complete interrupted copies first. Count interrupted live requests as attempts."""
    for key, (spec, _) in jobs.items():
        name = Path("calls") / f"{key}.json"
        proof = folder / "reuse" / f"{key}.json"
        if not (folder / name).exists():
            for src in sources(method, stage):
                if not (src / name).exists():
                    continue
                history = m.cached(src / name, spec)
                if (
                    len(history) != 1
                    or history[0]["status"] != "ok"
                    or set(history[0].get("frames", {})) != {"request", "response"}
                ):
                    continue
                relative = str(src.relative_to(OUT.parent))
                if proof.exists() and read(proof)["source"] != relative:
                    continue
                raw = Path("raw") / key / "1"
                if (folder / raw).exists() and not proof.exists():
                    break
                verify_frames(src / raw, history[0], spec)
                body = (src / name).read_bytes()
                fixed(proof, {"source": relative, "sha": sha(body)})
                for frame in ("request.json", "response.json"):
                    immutable_bytes(
                        folder / raw / frame, (src / raw / frame).read_bytes(), True
                    )
                immutable_bytes(folder / name, body, True)
                break
        require(not proof.exists() or (folder / name).exists(), "incomplete reuse")
        attempts = m.cached(folder / name, spec)
        if len(attempts) >= 2 or (attempts and attempts[-1]["status"] == "ok"):
            continue
        raw = folder / "raw" / key / str(len(attempts) + 1)
        if raw.exists():
            # No completed, isolated turn/usage receipt exists. Do not recover an answer
            # from a response frame alone or silently discard the consumed attempt.
            attempts.append(
                {
                    "status": "failed",
                    "error": "Interrupted",
                    "code": "unpaired frames",
                    "frames": m.wire.hashes(raw),
                    "ended": m.stamp(),
                    "wall": None,
                }
            )
            save(
                folder / name,
                {"spec": spec, "attempts": attempts, "digest": digest(attempts)},
            )


def isolation(call, spec):
    meta = call["meta"]
    require(
        meta["model"] == spec["model"]
        and meta["effort"] == "high"
        and meta["isolated"]
        and meta["ephemeral"]
        and meta["base"] == meta["developer"] == ""
        and not (meta["memory"] or meta["skills"] or meta["mcp"])
        and set(call["items"]) <= {"agentMessage", "userMessage", "reasoning"}
        and call["usage"]["inputTokens"] > 0,
        "reader or judge isolation",
    )


def audit_calls(folder, jobs, parity=False):
    calls = {}
    evidence = {}
    reuse = {}
    counts = Counter()
    if not parity:
        require(
            {f.stem for f in (folder / "calls").glob("*.json")} == jobs.keys(),
            "unlinked receipts",
        )
    for key, (spec, prompt) in jobs.items():
        require(
            sha(prompt.encode()) == spec["input"] and digest(spec) == key, "request"
        )
        path = folder / "calls" / f"{key}.json"
        attempts = m.cached(path, spec)
        require(
            attempts
            and (
                attempts[-1]["status"] == "ok"
                or len(attempts) == 2
                and attempts[-1]["status"] == "failed"
            ),
            "unfinished call",
        )
        for i, attempt in enumerate(attempts, 1):
            raw = folder / "raw" / key / str(i)
            if attempt.get("error") == "Interrupted":
                require(
                    attempt["status"] == "failed"
                    and m.wire.hashes(raw) == attempt["frames"],
                    "interrupted frames",
                )
                counts["interrupted"] += 1
            else:
                frames = verify_frames(raw, attempt, spec)
                if attempt["status"] == "ok":
                    require(
                        parity or set(frames) == {"request", "response"},
                        "expected original frames",
                    )
                    isolation(attempt, spec)
            counts[attempt["status"]] += 1
        proof = folder / "reuse" / f"{key}.json"
        if proof.exists():
            link = read(proof)
            src = OUT.parent / link["source"]
            require(
                src in sources(folder.parent.name, folder.name)
                and len(attempts) == 1
                and attempts[0]["status"] == "ok"
                and sha(path.read_bytes()) == link["sha"]
                and (src / "calls" / path.name).read_bytes() == path.read_bytes(),
                "reuse source",
            )
            reuse[key] = link
        evidence[key] = digest(attempts)
        calls[key] = {**attempts[-1], "inputHash": spec["input"]}
    return calls, {
        "unique": len(jobs),
        "reused": len(reuse),
        "reusedFrom": dict(Counter(x["source"] for x in reuse.values())),
        "attempts": dict(counts),
        "receiptHash": digest(evidence),
        "reuseHash": digest(reuse),
    }


def decode(manifest, calls):
    rows = []
    for entry in manifest["records"]:
        row = entry.copy()
        logs = [calls[k] for k in row["keys"]]
        valid = all(c["status"] == "ok" for c in logs)
        if not valid:
            row["invalid"] = True
        if manifest["stage"] == "infer":
            response = logs[0].get("output", {})
            row["answer"] = (
                response["choice"].strip().lower().strip("(). ")
                if "choice" in response
                else response.get("answer")
            )
        elif logs:
            row["score"] = (
                sum(c["output"].get("score", c["output"].get("correct")) for c in logs)
                / len(logs)
                if valid
                else 0
            )
        rows.append(row)
    return {"panel": manifest["panel"], "digest": digest(rows), "rows": rows}


def run_stage(method, stage, bundles, answers, workers, live):
    dest = QA / method
    folder = dest / stage
    target = dest / ("answers.json" if stage == "infer" else "scores.json")
    live = live and not target.exists()
    manifest, jobs = prepare(stage, [method], bundles, answers)
    manifest["extension"] = EXTENSION
    manifest["contexts"] = {
        s: digest({k: r[method] for k, r in rows.items()}) for s, _, rows in bundles
    }
    seal(folder / "manifest.json", manifest, live)
    if live:
        resume(folder, jobs, method, stage)
        with (folder / "sessions.jsonl").open("a") as f:
            print(
                json.dumps(
                    {
                        "at": m.stamp(),
                        "workers": workers,
                        "manifest": digest(manifest),
                        "code": sha(Path(__file__).read_bytes()),
                        "runner": m.RUNNER_HASH,
                        "capture": sha((HERE / "mini700_capture.py").read_bytes()),
                    }
                ),
                file=f,
            )
        m.batch(folder, jobs, workers, True)
    calls, stats = audit_calls(folder, jobs)
    result = decode(manifest, calls)
    stats.update(
        manifest=digest(manifest),
        result=result["digest"],
        invalid=sum(bool(r.get("invalid")) for r in result["rows"]),
    )
    seal(folder / "audit.json", stats, live)
    seal(target, result, live)
    print(method, stage, stats, flush=True)
    return result, calls, stats


def ledger(bundles, ans, grades, readers, judges):
    """Independently reconstruct raw prompts, marks and the legacy CSV shape."""
    records = []
    lookup = {(s, k): (cfg, row) for s, cfg, rows in bundles for k, row in rows.items()}
    keys = {s: read(OUT / s / "gold.json") for s in SUITES}
    datasets = {s: m.a.get_dataset(m.a.NAMES[s]) for s in SUITES}
    for r, j in zip(ans["rows"], grades["rows"], strict=True):
        s, k, arm = r["suite"], r["id"], r["arm"]
        cfg, c = lookup[s, k]
        ds = datasets[s]
        ctx = c[arm]
        question = c["query"]
        g = keys[s][k]
        target, meta = g["answers"], g["meta"]
        (rk,) = r["keys"]
        log = readers[rk]
        prompt = ds.build_rag_prompt(
            question,
            ctx,
            ds.task_type,
            cfg["split"],
            None,
            dict(meta, _raw_response=None),
        )
        require(
            r["context"] == sha(ctx.encode())
            and m.a.count_tokens(ctx) == r["memory"]
            and log["inputHash"] == sha(prompt.encode())
            and question in prompt
            and ctx in prompt,
            "reader reconstruction",
        )
        output = log.get("output", {})
        text = (
            output["choice"].strip().strip("(). ").lower()
            if "choice" in output
            else output.get("answer")
        )
        require(
            text == r["answer"]
            and j["reader"] == rk
            and (j["suite"], j["id"], j["arm"]) == (s, k, arm),
            "answer linkage",
        )
        marks = []

        def consume(prompt, field, j=j, marks=marks):
            call = judges[j["keys"][len(marks)]]
            require(call["inputHash"] == sha(prompt.encode()), "judge reconstruction")
            marks.append(call.get("output", {}).get(field))

        if text is None or (not ctx and arm != "none"):
            score = 0
        elif s == "replay":
            score = int(text in {t.strip().strip("(). ").lower()[:1] for t in target})
        elif s == "beam":

            class Collector:
                def generate(self, prompt, schema, marks=marks, consume=consume):
                    consume(prompt, "score")
                    return {"score": marks[-1] or 0}

            for item in meta["rubric"] or ["LLM response should contain: " + target[0]]:
                if (
                    meta["question_category"] == "event_ordering"
                    and "should" not in item.lower()
                ):
                    item = "LLM response should mention: " + item
                ds._rubric_item_score(question, text, item, Collector())
            score = statistics.mean(marks) if None not in marks else 0
        else:
            render = (
                ds.get_judge_prompt_fn(meta["question_type"], meta)
                if s == "long"
                else ds.build_judge_prompt
            )
            consume(render(question, target, text), "correct")
            score = int(bool(marks[0]))
        invalid = text is None or None in marks
        require(
            invalid == bool(j.get("invalid"))
            and len(marks) == len(j["keys"])
            and abs(score - j["score"]) < 1e-10,
            "score mismatch",
        )
        records.append(
            {
                "suite": s,
                "qid": k,
                "user": c["user"],
                "group": c["group"],
                "method": arm,
                "score": score,
                "invalid": int(invalid),
                "memory": r["memory"],
                "seconds": log.get("seconds"),
                "reader": rk,
                "judge": " ".join(j["keys"]),
                "input": log.get("usage", {}).get("inputTokens", 0),
                "output": log.get("usage", {}).get("outputTokens", 0),
            }
        )
    return records


def csv_bytes(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def parity():
    bundles = panels(m.ARMS, legacy=True)
    results = []
    for stage, folder in LEGACY.items():
        manifest, jobs = prepare(
            stage, m.ARMS, bundles, results[0] if results else None
        )
        old = read(folder / "manifest.json")
        require(read(folder / "start.json")["manifest"] == digest(old), "old stage")
        scoped = [r for r in old["records"] if r["suite"] in SUITES]
        require(manifest["records"] == scoped, "legacy request keys")
        for fld in ("model", "stage", "panel", "plan", "transport"):
            require(manifest[fld] == old[fld], "legacy " + fld)
        calls, stats = audit_calls(folder, jobs, parity=True)
        result = decode(manifest, calls)
        original = read(
            OUT / "answers.json" if stage == "infer" else folder / "scores.json"
        )
        require(
            digest(original["rows"]) == original["digest"]
            and [r for r in original["rows"] if r["suite"] in SUITES] == result["rows"],
            "legacy score drift",
        )
        results.extend([result, calls])
        print(
            "parity",
            stage,
            len(scoped),
            "rows",
            stats["unique"],
            "unique requests",
            flush=True,
        )
    a, rc, j, jc = results
    rows = ledger(bundles, a, j, rc, jc)
    with (LEGACY["judge"] / "ledger.csv").open(newline="") as f:
        baseline = [r for r in csv.DictReader(f) if r["suite"] in SUITES]
    require(csv_bytes(rows) == csv_bytes(baseline), "legacy ledger")
    print("parity", len(rows), "rows identical", sha(csv_bytes(rows)), flush=True)


def run(stage, method, workers):
    bundles = panels([method])
    answers, readers, rstats = run_stage(
        method, "infer", bundles, None, workers, stage == "infer"
    )
    if stage == "infer":
        return
    scores, judges, jstats = run_stage(
        method, "judge", bundles, answers, workers, stage == "judge"
    )
    rows = ledger(bundles, answers, scores, readers, judges)
    out = QA / method
    data = csv_bytes(rows)
    immutable_bytes(out / "ledger.csv", data, stage == "judge")
    summary = {
        "method": method,
        "panel": answers["panel"],
        "inference": rstats,
        "judge": jstats,
        "ledger": sha(data),
        "n": len(rows),
        "invalid": sum(r["invalid"] for r in rows),
        "cells": {
            s: 100 * statistics.mean(r["score"] for r in rows if r["suite"] == s)
            for s in SUITES
        },
    }
    seal(out / "audit.json", summary, stage == "judge")
    print("verified", method, len(rows), summary["ledger"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["infer", "judge", "check", "parity"])
    parser.add_argument("method", choices=METHODS, nargs="?")
    parser.add_argument("--workers", type=int, default=15, choices=range(1, 17))
    args = parser.parse_args()
    logging.getLogger("memory_bench.dataset.beam").setLevel(logging.WARNING)
    os.umask(0o077)
    if args.stage == "parity":
        parity()
        return
    if not args.method:
        parser.error("select method")
    if args.stage == "check":
        run(args.stage, args.method, args.workers)
        return
    QA.mkdir(parents=True, exist_ok=True)
    m.wire.install(m.experiment)
    with (QA / "process.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.stage, args.method, args.workers)


if __name__ == "__main__":
    main()
