"""PersonaMem Reader ablation. Explicit --run is the only model entry point."""

import argparse
import ast
import json
import math
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import mean

import alignment_amb as a
from matrix_reader import digest, read, require, save, sha
from memory_bench.runner import _score_mcq
from memory_bench.modes.rag import RAGMode

BASE = a.ROOT
ROOT = BASE.parent / "reader02"
REV = "7021c59c3497d1dd08d61f12fa4629be983fcfb1"
PICKS = [
    [111, 119],
    [3, 56, 81, 149],
    [93, 106, 108],
    [18, 35, 67, 159],
    [15, 65, 164],
    [27, 58, 106],
    [19, 103, 169, 170],
    [9, 74, 151],
    [115, 117, 119],
    [15, 75, 94, 115],
    [3, 21, 64, 85],
    [25, 58],
]
ARMS = ["R2", "R3", "R4", "R5"]
PLAN = sha((a.m.HERE / "READER02_PLAN.md").read_bytes())


def legacy():
    raw = subprocess.check_output(
        [
            "git",
            "-C",
            BASE / "lineage",
            "show",
            REV + ":src/memory_bench/dataset/base.py",
        ]
    )
    return next(
        ast.literal_eval(n.value)
        for n in ast.parse(raw).body
        if isinstance(n, ast.Assign)
        and getattr(n.targets[0], "id", "") == "_DEFAULT_MCQ_PROMPT"
    )


def inputs():
    p = a.m.load_panel("replay")
    ids = sorted(p, key=lambda k: sha(("reader-02/" + k).encode()))[:12]
    template = legacy()
    tasks = []
    for i, (k, picks) in enumerate(zip(ids, PICKS, strict=True)):
        r = p[k]
        h = r["history"]
        require(
            picks == sorted(set(picks))
            and all(h[x].startswith("[USER]") for x in picks),
            "turns",
        )
        contexts = [r["context"], "\n\n".join(h), "", "\n\n".join(h[x] for x in picks)]
        for j in range(4):
            n = (j + i) % 4
            tasks.append((k, ARMS[n], r["question"], contexts[n], template))
    return ids, tasks


def job(task, run):
    k, arm, q, ctx, template = task

    def render(query, context, **kw):
        return template.format(query=query, context=context)

    reader = a.Adapter("reader", run)
    r = RAGMode(reader).answer_from_context(q, ctx, "mcq", {"_prompt_fn": render})
    (key,) = reader.keys
    cached = read(ROOT / "reader" / (key + ".json"))
    raw = json.loads(cached["attempts"][-1]["answer"])["choice"]
    require(raw in list("abcdABCD") and raw.lower() == r.answer, "choice format")
    require(
        cached["spec"]["input"] == sha(render(q, ctx).encode()) and r.context == ctx,
        "input",
    )
    return (
        k,
        arm,
        dict(
            key=key,
            choice=r.answer,
            tokens=a.count_tokens(ctx),
            attempts=len(cached["attempts"]),
            hash=digest(cached),
        ),
    )


def run_trial(run):
    ids, tasks = inputs()
    manifest = dict(
        plan=PLAN,
        source=sha(Path(__file__).read_bytes()),
        prior=digest(read(BASE / "manifest.json")),
        ids=ids,
        template=digest(legacy()),
        source_rev=REV,
        tasks=[digest(t) for t in tasks],
    )
    if run:
        require(
            subprocess.check_output(["codex", "--version"], text=True).strip()
            == a.m.CLI,
            "cli",
        )
        ROOT.mkdir(exist_ok=True)
        if not (ROOT / "manifest.json").exists():
            save(
                ROOT / "manifest.json",
                dict(manifest, start=datetime.now().astimezone().isoformat()),
            )
    frozen = read(ROOT / "manifest.json")
    print("frozen", frozen.pop("start"), flush=True)
    require(manifest == frozen, "manifest drift")
    # Reuse the existing adapter and isolate its plan, schemas and request cache.
    a.ROOT = ROOT
    a.PLAN = PLAN
    data = {k: {} for k in ids}
    with ThreadPoolExecutor(4) as pool:
        for k, arm, r in pool.map(lambda task: job(task, run), tasks):
            data[k][arm] = r
            print(k[:8], arm, "verified", flush=True)
    a.frozen(ROOT / "answers.json", data)
    return ids, data


def interval(n, x):
    z = 1.96
    p = x / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * t, 1) for t in (mid - half, mid + half)]


def score(ids, data):
    q, _, out, _ = a.upstream.persona_data()
    rows = {r["query_id"]: r for r in out["results"]}
    panel = a.m.load_panel("replay")
    prev = read(BASE / "R/replay.json")
    ds = a.get_dataset("personamem")
    logs = {read(f)["spec"]["input"]: read(f) for f in (BASE / "reader").glob("*.json")}
    table = {}
    require(len({q[k]["user_id"] for k in ids}) == 12, "users")
    for k in ids:
        r = rows[k]
        ctx = r["context"]
        query = r["query"]
        require(
            query == panel[k]["question"] and ctx == panel[k]["context"], "upstream"
        )
        prompt = ds.build_rag_prompt(
            query, ctx, "mcq", "32k", None, dict(r["meta"], _raw_response=None)
        )
        cache = logs[sha(prompt.encode())]
        require(
            digest(cache["spec"]) in prev["requests"]
            and digest(cache["attempts"]) == cache["sha"],
            "R1 provenance",
        )
        first = json.loads(cache["attempts"][-1]["answer"])["choice"]
        require(first == prev["records"][k]["answer"], "R1 choice")
        choices = {
            "R0": r["answer"],
            "R1": first,
            **{arm: data[k][arm]["choice"] for arm in ARMS},
        }
        gold = r["gold_answers"]
        correct = {name: int(_score_mcq(ch, gold)[0]) for name, ch in choices.items()}
        require(
            correct["R0"] == r["correct"]
            and correct["R1"] == prev["records"][k]["score"],
            "old score",
        )
        table[k] = dict(gold=gold[-1], choices=choices, correct=correct)
    summary = {}
    for arm in ["R0", "R1", *ARMS]:
        ref = "R1" if arm == "R2" else "R2" if arm in ARMS else "R0"
        n = sum(t["correct"][arm] for t in table.values())
        delta = [t["correct"][arm] - t["correct"][ref] for t in table.values()]
        summary[arm] = dict(
            n=n,
            ci=interval(len(ids), n),
            ref=ref,
            up=delta.count(1),
            down=delta.count(-1),
            tokens=round(
                mean(data[k][arm if arm in ARMS else "R2"]["tokens"] for k in ids)
            ),
        )
    report = dict(
        summary=summary,
        rows=table,
        evidence=digest(data),
        attempts=sum(x["attempts"] for r in data.values() for x in r.values()),
    )
    a.frozen(ROOT / "results.json", report)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    score(*run_trial(parser.parse_args().run))
