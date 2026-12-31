"""Recount public AMB runs at the revision cited by Hindsight. Never invoke a model."""

import gzip
import hashlib
import json
import re
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".kokoro/benchmarks"
OUT = LAB / "codex-lab/amb/summary.json"
REVIEW = LAB / "hindsight-review"
REPO = "https://github.com/hindsightai/agent-memory-benchmark"
SHA = "9905feb48f7f0a820629ac06a88b75ecfef77b7f"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def blob(path, cache=None):
    """Reuse previously exported gzip files or the pinned upstream partial clone."""

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=REVIEW / "amb.git", timeout=150
        )

    spec = f"{SHA}:{path}"
    expected = git("rev-parse", "--verify", spec).decode().strip()
    if cache and (REVIEW / cache).is_file():
        raw = (REVIEW / cache).read_bytes()
    else:
        raw = git("show", spec)
    oid = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    check(oid == expected, f"unexpected Git object for {path}")
    return json.loads(gzip.decompress(raw)), {
        "path": path,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "oid": oid,
    }


def index(records, field):
    rows = {r[field]: r for r in records}
    check(len(rows) == len(records), "duplicate id")
    return rows


def persona_data():
    questions, qref = blob("data/personamem/32k/queries.json.gz")
    sessions, dref = blob("data/personamem/32k/documents.json.gz")
    results, ref = blob("outputs/personamem/hindsight/rag/32k.json.gz")
    docs = index(sessions, "id")
    source = index(questions, "id")
    records = index(results["results"], "query_id")
    check(
        len(docs) == 195 and len(source) == 589 and source.keys() == records.keys(),
        "AMB 32K population",
    )
    for qid, q in source.items():
        r = records[qid]
        check(
            q["query"] == r["query"] and q["gold_answers"] == r["gold_answers"],
            "question or target mismatch",
        )
        query = q["meta"]["retrieval_query"]
        check(
            query == r["meta"]["retrieval_query"]
            and q["query"].startswith(query + "\n\n"),
            "retrieval query",
        )
        check(r["context"].strip(), "empty Hindsight context")
        expected = {x for x, d in docs.items() if d["user_id"] == q["user_id"]}
        check(
            expected
            and expected == set(q["gold_ids"])
            and len(expected) == len(q["gold_ids"]),
            "history scope",
        )
    return source, docs, results, [qref, dref, ref]


def normalized(s):
    return " ".join(s.casefold().split())


def persona_check(questions, docs, refs):
    panel = json.loads((LAB / "lab/qa/blind/panel.json").read_bytes())
    digest = hashlib.sha256(
        json.dumps(
            panel, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()
    check(
        digest == "e204503941d3ffe11af4ab04cdb41c5e2144674e89269ddde5275f4cb03b83d5",
        "wrong local panel",
    )
    queries = {
        normalized(q["question"]) for q in panel["questions"].values() if "choices" in q
    }
    check(len(queries) == 14, "wrong local PersonaMem-v2 subset")
    upstream = set()
    ambiguous = set()
    for qid, q in questions.items():
        retrieval = q["meta"]["retrieval_query"]
        upstream.add(normalized(re.sub(r"^User: [^\n]*\n\n", "", retrieval)))
        choices = q["query"][len(retrieval) + 2 :]
        check(
            re.findall(r"(?m)^\(([abcd])\)", choices) == list("abcd"), "invalid letters"
        )
        options = re.split(r"(?m)^\([abcd]\)\s*", choices)[1:]
        letter = q["gold_answers"][-1]
        check(letter in list("abcd"), "invalid key")
        option = normalized(options["abcd".index(letter)])
        check(
            normalized(q["gold_answers"][0]) == f"({letter}) {option}",
            "gold text mismatch",
        )
        if list(map(normalized, options)).count(option) > 1:
            ambiguous.add(qid)
    lock = json.loads((ROOT / "benchmarks/extensions.lock.json").read_bytes())[
        "PersonaMem-v2"
    ]
    info = {
        "amb_dataset": "bowen-upenn/PersonaMem",
        "amb_questions": len(questions),
        "amb_sessions": len(docs),
        "amb_users": len({q["user_id"] for q in questions.values()}),
        "ambiguous_targets": len(ambiguous),
        "local_dataset": lock["repo"],
        "local_revision": lock["revision"],
        "local_panel_sha256": digest,
        "local_questions": len(queries),
        "normalized_query_overlap": len(queries & upstream),
        "files": refs[:2],
    }
    return info, ambiguous


def validate(d, dataset, split, mode, n):
    check(
        (d["dataset"], d["split"], d["mode"], d["oracle"])
        == (dataset, split, mode, False),
        "unexpected evaluation protocol",
    )
    check(len(d["results"]) == d["total_queries"] == n, "unexpected count")
    check(all(type(r["correct"]) is bool for r in d["results"]), "missing judgement")
    hits = sum(r["correct"] for r in d["results"])
    check(
        hits == d["correct"] and abs(hits / n - d["accuracy"]) < 1e-10,
        "mismatched headline",
    )
    return hits


def signature(q):
    return (q["query"], q["gold_answers"])


def qa_entry(dataset, split, n, label, provider, ambiguous):
    run = (
        "locomo-hindsight"
        if dataset == "locomo" and provider == "hindsight"
        else provider
    )
    cache = (
        f"{run}.gz" if dataset == "longmemeval" or run == "locomo-hindsight" else None
    )
    d, ref = blob(f"outputs/{dataset}/{run}/rag/{split}.json.gz", cache)
    hits = validate(d, dataset, split, "rag", n)
    check(
        d["memory_provider"] == provider and d["run_name"] == run, "unmatched provider"
    )
    records = index(d["results"], "query_id")
    context = round(statistics.mean(q["context_tokens"] for q in records.values()), 1)
    latency = round(statistics.mean(q["retrieve_time_ms"] for q in records.values()), 1)
    check(
        abs(context - d["avg_context_tokens"]) < 0.11
        and abs(latency - d["avg_retrieve_time_ms"]) < 0.11,
        "mismatched context or latency",
    )
    entry = {
        "id": f"{dataset}-{provider}",
        "benchmark": label,
        "method": "Hindsight" if provider == "hindsight" else "Hybrid Search",
        "reader": d["answer_llm"],
        "judge": d["judge_llm"],
        "metric": "accuracy",
        "hits": hits,
        "n": n,
        "score": round(100 * hits / n, 6),
        "context_tokens": context,
        "retrieve_ms": latency,
        "files": [ref],
    }
    if dataset == "personamem":
        entry["judge"] = "AMB MCQ"
        for r in records.values():
            norm = r["answer"].strip().lower().strip("(). ")[:1]
            check(
                r["correct"] == (bool(r["context"]) and norm == r["gold_answers"][-1]),
                "MCQ mismatch",
            )
        clean = [r for k, r in records.items() if k not in ambiguous]
        entry["distinct_target"] = {
            "hits": sum(r["correct"] for r in clean),
            "n": len(clean),
        }
    return entry, {k: (signature(r), r["correct"]) for k, r in records.items()}


def qa_rows(ambiguous):
    rows = []
    pairs = []
    for ds, split, n, label in [
        ("longmemeval", "s", 500, "LongMemEval-S"),
        ("locomo", "locomo10", 1540, "LoCoMo"),
        ("personamem", "32k", 589, "PersonaMem 32K"),
    ]:
        a, x = qa_entry(ds, split, n, label, "hindsight", ambiguous)
        b, y = qa_entry(ds, split, n, label, "hybrid-search", ambiguous)
        check(
            x.keys() == y.keys() and all(x[k][0] == y[k][0] for k in x),
            "unpaired QA panel",
        )
        check(
            a["reader"] == b["reader"] and a["judge"] == b["judge"],
            "different reader or judge",
        )
        wins = sum(x[k][1] and not y[k][1] for k in x)
        losses = sum(y[k][1] and not x[k][1] for k in x)
        check(wins - losses == a["hits"] - b["hits"], "pair mismatch")
        pairs.append(
            {"a": a["id"], "b": b["id"], "n": n, "wins": wins, "losses": losses}
        )
        rows.extend([a, b])
    return rows, pairs


def coding():
    reference = None
    for k, name in [
        ("vanilla", "Codex"),
        ("hindsight", "Codex + Hindsight (Flash-Lite)"),
        ("hindsight-gemma", "Codex + Hindsight (Gemma 4)"),
    ]:
        first = []
        final = []
        files = []
        for i in range(1, 4):
            run = f"{k}-codex-{i}"
            d, ref = blob(f"outputs/sdebench/{run}/coding/boltons.json.gz", f"{run}.gz")
            solved = validate(d, "sdebench", "boltons", "coding", 61)
            rows = index(d["results"], "query_id")
            sig = {qid: signature(q) for qid, q in rows.items()}
            if reference is None:
                reference = sig
            check(sig == reference, "unpaired SDE-Bench tasks")
            check(
                d["run_name"] == run and d["answer_llm"] == "codex:gpt-5.4-mini",
                "different coding agent",
            )
            meta = [r["meta"] for r in rows.values()]
            check(
                all(
                    type(x["interventions"]) is int and x["interventions"] >= 0
                    for x in meta
                ),
                "bad intervention count",
            )
            check(
                all(r["meta"]["solved"] == r["correct"] for r in rows.values()),
                "solved mismatches",
            )
            first.append(sum(x["solved"] and x["interventions"] == 0 for x in meta))
            final.append(solved)
            files.append(ref)
        yield {
            "id": f"sdebench-{k}",
            "benchmark": "SDE-Bench",
            "method": name,
            "reader": "codex:gpt-5.4-mini",
            "judge": "pytest",
            "metric": "first_try",
            "hits": sum(first),
            "n": 183,
            "score": round(100 * sum(first) / 183, 6),
            "context_tokens": None,
            "retrieve_ms": None,
            "tasks": 61,
            "repeats": 3,
            "first_by_run": first,
            "solved_by_run": final,
            "files": files,
        }


def main():
    questions, docs, _, refs = persona_data()
    meta, ambiguous = persona_check(questions, docs, refs)
    rows, pairs = qa_rows(ambiguous)
    rows.extend(coding())
    data = {
        "version": 1,
        "repo": REPO,
        "sha": SHA,
        "rows": rows,
        "pairs": pairs,
        "persona_match": meta,
    }
    OUT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    buf = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    if OUT.exists():
        check(OUT.read_bytes() == buf, "summary differs from prior run")
    else:
        with OUT.open("xb") as f:
            f.write(buf)
    print(
        len(rows),
        "entries",
        len(pairs),
        "paired QA tasks",
        hashlib.sha256(buf).hexdigest(),
    )


if __name__ == "__main__":
    main()
