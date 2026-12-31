"""Reconstruct prompts from frozen data and independently score receipts. Never runs Codex."""

import argparse
import csv
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime

import numpy as np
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
    sha,
)
from mini700_sample import sample_check
from verify_alignment import SUITES as NAMES
from verify_alignment import get_dataset

# The alignment module adds the pinned AMB source tree to sys.path.
from memory_bench.utils import count_tokens

BOARD = HERE / "leaderboard/references.js"


def identity(r):
    return r["suite"], r["id"], r["arm"]


def table(obj):
    rows = obj["rows"]
    index = {identity(r): r for r in rows}
    require(
        len(index) == len(rows) == 2100
        and obj["digest"] == digest(rows)
        and obj["panel"] == digest(read(LOCK)),
        "frozen rows",
    )
    return index


def receipts(folder, stage, model):
    manifest = read(folder / "manifest.json")
    start = read(folder / "start.json")
    require(
        start["manifest"] == digest(manifest)
        and manifest["plan"] == PLAN
        and manifest["panel"] == digest(read(LOCK))
        and manifest["stage"] == stage,
        "manifest",
    )
    require(
        manifest["transport"] == sha((HERE / "mini700_transport.py").read_bytes()),
        "adapter",
    )
    if stage == "judge":
        require(
            manifest["inputs"] == read(OUT / "answers.json")["digest"], "answer linkage"
        )
    expected = {k for r in manifest["records"] for k in r["keys"]}
    logs = {}
    hashes = {}
    cost = Counter()
    ends = []
    for f in (folder / "calls").glob("*.json"):
        obj = read(f)
        spec = obj["spec"]
        attempts = obj["attempts"]
        require(
            digest(spec) == f.stem and obj["digest"] == digest(attempts), "bad receipt"
        )
        require(
            spec["model"] == model
            and spec["effort"] == "high"
            and spec["stage"] == stage
            and spec["cli"] == "codex-cli 0.180.0",
            "cfg",
        )
        require(
            len(attempts) in (1, 2)
            and all(t["status"] == "failed" for t in attempts[:-1]),
            "unexpected rerun",
        )
        last = attempts[-1]
        ends.append(last["ended"])
        if last["status"] == "ok":
            m = last["meta"]
            require(
                m["model"] == model
                and m["base"] == m["developer"] == ""
                and m["isolated"]
                and m["ephemeral"]
                and m["effort"] == "high"
                and not (m["memory"] or m["mcp"] or m["skills"]),
                "isolation",
            )
            require(
                set(last["items"]) <= {"agentMessage", "userMessage", "reasoning"}
                and last["usage"]["inputTokens"] > 0,
                "capabilities",
            )
            require(set(last["output"]) == set(spec["schema"]["required"]), "schema")
            cost.update(last["usage"])
        else:
            require(
                len(attempts) == 2 and last["status"] == "failed", "premature failure"
            )
        cost["failedAttempts"] += sum(x["status"] != "ok" for x in attempts)
        cost["retries"] += len(attempts) - 1
        cost["invalid"] += last["status"] != "ok"
        hashes[f.stem] = obj["digest"]
        logs[f.stem] = (spec["input"], last)
    require(expected == logs.keys(), "call coverage")
    throughput = [
        json.loads(t) for t in (folder / "throughput.jsonl").read_text().splitlines()
    ]
    if (folder / "exchange.json").exists():
        exchange = read(folder / "exchange.json")
        require(
            digest(exchange["files"]) == exchange["totals"]["evidence"], "exchange log"
        )
        for slot, h in exchange["files"].items():
            key, num = slot.split("/")
            entry = read(folder / "exchange" / key / (num + ".json"))
            require(
                digest(entry) == h and entry["inputSHA256"] == logs[key][0],
                "exchange entry",
            )
            for item, expected_sha in entry["originalFrames"].items():
                require(
                    sha((folder / "raw" / key / num / (item + ".json")).read_bytes())
                    == expected_sha,
                    "raw bytes",
                )
        require(len(exchange["files"]) == len(logs) + cost["retries"], "attempt count")
    return logs, dict(
        cost,
        unique=len(logs),
        references=sum(len(x["keys"]) for x in manifest["records"]),
        evidence=digest(hashes),
        started=start["at"],
        ended=max(ends),
        seconds=int(
            (
                datetime.fromisoformat(max(ends)) - datetime.fromisoformat(start["at"])
            ).total_seconds()
        ),
        concurrency=max(t["limit"] for t in throughput),
    )


def bootstrap(pairs):
    rng = np.random.default_rng(700)
    delta = np.zeros(5000)
    for s in SUITES:
        groups = list(pairs[s].values())
        n = len(groups)
        sums = np.array([sum(l) for l in groups])
        counts = np.array([len(l) for l in groups])
        sel = rng.integers(0, n, (5000, n))
        delta += 20 * sums[sel].sum(axis=1) / counts[sel].sum(axis=1)
    return np.percentile(delta, [2.5, 97.5]).tolist()


def verify(revision, write=False):
    require(revision.isalnum(), "revision")
    sample = sample_check()
    base = OUT / ("judge-" + revision)
    before = read(OUT / "answers.json")
    after = read(base / "scores.json")
    answers = table(before)
    scores = table(after)
    R, usageR = receipts(OUT / "inference", "infer", "gpt-6-luna")
    J, usageJ = receipts(base, "judge", "gpt-6.1-sol")
    usedR = set()
    usedJ = set()
    details = []
    for s in SUITES:
        cfg = read(LOCK)["panels"][s]
        ds = get_dataset(NAMES[s])
        blind = read(OUT / s / "blind.json")
        gold = read(OUT / s / "gold.json")
        for k, c in blind.items():
            q = c["query"]
            meta = gold[k]["meta"]
            target = gold[k]["answers"]
            for arm in ARMS:
                r = answers[s, k, arm]
                j = scores[s, k, arm]
                ctx = c[arm]
                (rk,) = r["keys"]
                h, log = R[rk]
                usedR.add(rk)
                prompt = ds.build_rag_prompt(
                    q,
                    ctx,
                    ds.task_type,
                    cfg["split"],
                    None,
                    dict(meta, _raw_response=None),
                )
                require(
                    h == sha(prompt.encode())
                    and q in prompt
                    and ctx in prompt
                    and r["context"] == sha(ctx.encode())
                    and r["memory"] == count_tokens(ctx),
                    "reader input",
                )
                output = log.get("output", {})
                ans = (
                    output.get("answer")
                    if "choice" not in output
                    else output["choice"].strip().strip("(). ").lower()
                )
                require(ans == r["answer"] and j["reader"] == rk, "reader output")
                keys = j["keys"]
                points = []

                def judge(text):
                    key = keys[len(points)]
                    stored, v = J[key]
                    usedJ.add(key)
                    require(stored == sha(text.encode()), "judge input")
                    return v.get("output", {})

                if ans is None or (not ctx and arm != "none"):
                    score = 0
                elif s == "replay":
                    score = int(ans == target[-1].strip().strip("(). ").lower())
                elif s == "beam":

                    class Collector:
                        def generate(self, prompt, schema):
                            value = judge(prompt).get("score")
                            require(value in (None, 0, 0.5, 1), "grade")
                            points.append(value)
                            return {"score": value or 0}

                    rules = meta["rubric"] or [
                        "LLM response should contain: " + target[0]
                    ]
                    for item in rules:
                        if (
                            meta["question_category"] == "event_ordering"
                            and "should" not in item.lower()
                        ):
                            item = "LLM response should mention: " + item
                        ds._rubric_item_score(q, ans, item, Collector())
                    require(len(points) == len(rules), "criterion")
                    score = statistics.mean(points) if None not in points else 0
                else:
                    render = (
                        ds.get_judge_prompt_fn(meta["question_type"], meta)
                        if s == "long"
                        else ds.build_judge_prompt
                    )
                    value = judge(render(q, target, ans)).get("correct")
                    points.append(value)
                    score = int(bool(value))
                require(
                    len(keys) == len(points)
                    and abs(score - j["score"]) < 1e-10
                    and bool(j.get("invalid")) == (ans is None or None in points),
                    "rescore",
                )
                details.append(
                    dict(
                        suite=s,
                        qid=k,
                        user=c["user"],
                        group=c["group"],
                        method=arm,
                        score=score,
                        invalid=int(bool(j.get("invalid"))),
                        memory=r["memory"],
                        seconds=log.get("seconds"),
                        reader=rk,
                        judge=" ".join(keys),
                        input=log.get("usage", {}).get("inputTokens", 0),
                        output=log.get("usage", {}).get("outputTokens", 0),
                    )
                )
    require(usedR == R.keys() and usedJ == J.keys(), "unlinked")
    index = {(r["suite"], r["qid"], r["method"]): r["score"] for r in details}
    methods = {}
    for arm in ARMS:
        rows = [r for r in details if r["method"] == arm]
        pairs = {s: defaultdict(list) for s in SUITES}
        cells = {}
        corrected = {}
        changes = []
        for s in SUITES:
            part = [x for x in rows if x["suite"] == s]
            cells[s] = 100 * statistics.mean(x["score"] for x in part)
            stats = sample[s]
            corrected[s] = (
                100
                * sum(
                    v * statistics.mean(x["score"] for x in part if x["group"] == g)
                    for g, v in stats["types"].items()
                )
                / stats["n"]
            )
            for x in part:
                d = x["score"] - index[s, x["qid"], "none"]
                pairs[s][x["user"]].append(d)
                changes.append(d)
        lat = [r["seconds"] for r in rows if r["seconds"] is not None]
        methods[arm] = dict(
            cells=cells,
            index=statistics.mean(cells.values()),
            weighted=statistics.mean(corrected.values()),
            gain=100 * statistics.mean(changes),
            ci=bootstrap(pairs),
            up=sum(x > 0 for x in changes),
            down=sum(x < 0 for x in changes),
            invalid=sum(x["invalid"] for x in rows),
            memory=statistics.mean(x["memory"] for x in rows),
            p50=float(np.percentile(lat, 50)),
            p95=float(np.percentile(lat, 95)),
            tokens=sum(x["input"] + x["output"] for x in rows),
        )
        print(arm, methods[arm], flush=True)
    report = dict(
        revision=revision,
        panel=before["panel"],
        answers=before["digest"],
        scores=after["digest"],
        sample=sample,
        inference=usageR,
        judge=usageJ,
        methods=methods,
    )
    fixed(base / "report.json", report)
    with (base / "ledger.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)
    print(usageR, usageJ)
    if write:
        require(revision == "v1", "only primary results go to leaderboard")
        catalog = json.loads(BOARD.read_text()[18:-2])
        catalog["mini700"] = report
        BOARD.write_text(
            "const CITATIONS = "
            + json.dumps(catalog, ensure_ascii=False, indent=2)
            + ";\n"
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--revision", default="v1")
    p.add_argument("--write", action="store_true")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    result = verify(args.revision, args.write)
    if args.check:
        require(
            json.loads(BOARD.read_text()[18:-2])["mini700"] == result, "board drift"
        )
