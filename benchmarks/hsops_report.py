"""Offline verification and export. No API calls."""

import csv
import gzip
import hashlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = HERE.parent / ".kokoro/benchmarks/hsops"
NOTES = HERE.parent / "research/memory/Notes"


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def gz(name):
    p = D / "amb/outputs" / name
    return json.load(gzip.open(p))["results"]


def upstream():
    schema = read(D / "eval-structure.json")
    assert schema["hindsight_commit"] == read(D / "hs.json")["sha"]
    ops = schema["operations"]
    assert list(ops) == ["retain", "consolidation", "reflect", "refresh_pages"]
    counts = [sum(len(c["cases"]) for c in t["categories"]) for t in ops.values()]
    assert counts == [42, 25, 17, 20]
    models = {}
    for r in read(D / "results.json")["rows"]:
        if r["decision"]:
            continue
        v = [r["operations"][n] for n in ops]
        ok = all(
            sum(c[field] for c in x["categories"].values()) == x[field]
            for x in v
            for field in ["passed", "total"]
        )
        if not ok:
            assert r["model"] == "gpt-5.6-sol"
            continue
        assert [x["total"] for x in v] == [2 * n for n in counts]
        raw = [x["passed"] for x in v]
        avg = statistics.mean(50 * p / n for p, n in zip(raw, counts))
        models[r["model"]] = dict(
            passed=raw,
            mean=round(avg, 2),
            calls=sum(x["calls"] for x in v),
            tokens=sum(x["input_tokens"] + x["output_tokens"] for x in v),
        )
    assert len(models) == 20
    models = dict(sorted(models.items(), key=lambda a: -a[1]["mean"]))
    code = read(D / "coding-agents.json")
    conv = read(D / "conversations.json")
    assert code["amb_commit"] == conv["amb_commit"] == read(D / "amb.json")["sha"]
    coding = {}
    ids = None
    for row in code["rows"]:
        if row["agent"] != "codex":
            continue
        name = row["memory"]
        rr = [
            gz(f"sdebench/{name}-codex-{i}/coding/boltons.json.gz") for i in range(1, 4)
        ]
        for rep in rr:
            keys = {x["query_id"] for x in rep}
            assert len(rep) == len(keys) == 61 and (ids is None or ids == keys)
            ids = keys
        ts = [x["meta"] for rep in rr for x in rep]
        passed = [
            sum(
                bool(x["meta"]["solved"]) and x["meta"]["interventions"] == 0
                for x in rep
            )
            for rep in rr
        ]
        assert round(100 * sum(passed) / 183, 1) == row["first_try"]
        assert (
            round(statistics.mean(x["interventions"] for x in ts), 2)
            == row["corrections"]
        )
        assert round(statistics.mean(x["wall_s"] for x in ts), 1) == row["wall_s"]
        coding[name] = dict(
            first=passed,
            seconds=row["wall_s"],
            solved=sum(t["solved"] for t in ts),
            corrections=row["corrections"],
        )
    lc = gz("locomo-fixed/hindsight-gemma4/agent/locomo10.json.gz")
    v = conv["rows"][0]
    assert len(lc) == v["questions"] == 1502
    assert (
        round(statistics.mean(x["retrieve_time_ms"] for x in lc) / 1000, 1)
        == v["answer_s"]
    )
    for name, value in v["by_type"].items():
        assert (
            round(
                100
                * statistics.mean(
                    x["correct"] for x in lc if x["meta"]["category"] == name
                ),
                1,
            )
            == value
        )
    good = sum(x["correct"] for x in lc)
    assert round(100 * good / len(lc), 1) == v["accuracy"]
    return dict(
        models=models,
        counts=counts,
        coding=coding,
        locomo=[good, len(lc)],
        board=(D / "board.commit").read_text(),
    )


def reflect():
    root = D / "reflect13"
    tokens = 0
    calls = 0

    def check(key):
        nonlocal tokens, calls
        r = read(root / key / "result.json")
        raw = root / "raw" / key / str(r["attempt"])
        for name in ["request", "response"]:
            assert sha(raw / (name + ".json")) == r["raw"][name]
        assert (
            json.loads(read(raw / "response.json")["params"]["item"]["text"])
            == r["output"]
        )
        assert (
            read(raw / "request.json")["params"]["input"][0]["text"]
            == read(root / key / "input.json")["prompt"]
        )
        if r["usage"]:
            tokens += r["usage"]["inputTokens"] + r["usage"]["outputTokens"]
        calls += 1
        return r["output"]

    records = []
    for k, r in read(root / "cases.json").items():
        for a in ["none", "workspace", "full"]:
            key = k + "-" + a
            answer = check("infer/" + key)["answer"]
            must = check("judge/" + key + "-must")["meets_criteria"]
            trap = bool(r["trap"]) and check("judge/" + key + "-trap")["meets_criteria"]
            records.append(
                [k, r["category"], a, int(must and not trap), int(must), int(trap)]
            )
    assert len(records) == 39
    return dict(rows=records, tokens=tokens, calls=calls)


def mini():
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")
    root = D / "mini12"
    rows = []
    for k in read(root / "selection.json"):
        t = read(
            D
            / "amb/sdebench/datasets"
            / k.removesuffix("-001")
            / "tasks/main/task.json"
        )
        assert t["task_id"] == k
        for a, c in read(root / k / "context.json")["context"].items():
            p = root / k / a
            x = read(p / "answer.json")
            assert sha(p / x["attempt"] / "response.jsonl") == x["response_sha256"]
            g = read(p / "grade.json")
            assert g["answer_sha256"] == sha(p / "answer.json")
            assert g["resolved"] == (
                g["applied"]
                and "passed" in g["pytest"]
                and "failed" not in g["pytest"]
                and "error" not in g["pytest"]
            )
            rows.append(
                [
                    k,
                    t["source"],
                    a,
                    int(g["resolved"]),
                    len(c),
                    x["seconds"],
                    x["tokens"]["input"],
                    x["tokens"]["output"],
                    len(enc.encode(c, disallowed_special=())),
                ]
            )
    assert len(rows) == 36
    return rows


def export(obj):
    for k, fields, rows in [
        ("Reflect13", "qid category arm passed must trap", obj["reflect"]["rows"]),
        (
            "SDE12",
            "qid source arm first_success characters seconds input output memory_tokens",
            obj["mini"],
        ),
    ]:
        with (NOTES / (k + ".csv")).open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(fields.split())
            w.writerows(rows)
    js = HERE / "leaderboard/references.js"
    data = json.loads(
        js.read_text().removeprefix("const CITATIONS = ").removesuffix(";\n")
    )
    data["operations"] = obj
    js.write_text(
        "const CITATIONS = " + json.dumps(data, indent=2, ensure_ascii=False) + ";\n"
    )


if __name__ == "__main__":
    obj = upstream()
    print(obj["coding"], obj["locomo"], obj["models"]["gpt-6-luna"])
    if "upstream" not in sys.argv:
        obj["reflect"] = reflect()
        print(
            "reflect",
            Counter(x[2] for x in obj["reflect"]["rows"] if x[3]),
            obj["reflect"]["calls"],
        )
        if "reflect" not in sys.argv:
            obj["mini"] = mini()
            print("sde", Counter(x[2] for x in obj["mini"] if x[3]))
            if "--export" in sys.argv:
                export(obj)
            else:
                assert (
                    json.loads(
                        (HERE / "leaderboard/references.js").read_text()[
                            len("const CITATIONS = ") : -2
                        ]
                    )["operations"]
                    == obj
                )
