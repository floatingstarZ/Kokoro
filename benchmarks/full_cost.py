"""Offline Full projection. No provider, CLI, retrieval, or ingestion calls."""

import argparse
import ast
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

import tiktoken
import codex_amb as amb
from codex_reader import digest, read, require, save, sha

BASE = amb.LAB / "alignment"
OUT = amb.LAB / "full_cost" / "inputs.json"
SITE = Path(__file__).parent / "leaderboard/references.js"
REV = "f98e7c5a78f61a1f63fbfde71189f4d21dfcfbf2"
NAMES = dict(
    long="longmemeval",
    locomo="locomo",
    replay="personamem",
    beam="beam",
    life="lifebench",
)
sys.path.insert(0, str(BASE / "src"))
from memory_bench.dataset import get_dataset


def git(*args):
    return subprocess.check_output(["git", "-C", BASE / "lineage", *args])


def verify_templates():
    keys = {}
    for name in ["dataset/" + n for n in NAMES.values()] + ["modes/rag", "judge"]:
        path = "src/memory_bench/" + name + ".py"

        def parts(body):
            tree = ast.parse(body)
            return [
                ast.dump(n)
                for n in ast.walk(tree)
                if (
                    isinstance(n, ast.FunctionDef)
                    and n.name
                    in {
                        "build_rag_prompt",
                        "get_judge_prompt_fn",
                        "build_judge_prompt",
                        "_rubric_item_score",
                        "score_result",
                        "score",
                        "_answer_open",
                        "_answer_mcq",
                    }
                )
                or (
                    isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", None)
                    in {"_OPEN_SCHEMA", "_MCQ_SCHEMA", "ANSWER_RULES", "_SCHEMA"}
                )
            ]

        old = parts((BASE / path).read_bytes())
        new = parts(git("show", REV + ":" + path))
        require(old == new and old, "prompt drift " + name)
        keys[name] = digest(new)
    return keys


def count():
    enc = tiktoken.get_encoding("o200k_base")
    rows = {}
    templates = verify_templates()
    beam, _ = amb.blob("data/beam/100k/queries.json.gz")
    rules = {q["id"]: q["meta"]["rubric"] for q in beam}
    for s, d in read(BASE / "manifest.json")["panels"].items():
        ds = get_dataset(NAMES[s])
        src, ref = amb.blob(d["ref"]["path"])
        require(
            ref == d["ref"]
            and ref["oid"]
            == git("rev-parse", REV + ":" + ref["path"]).decode().strip(),
            "archive drift",
        )
        rr = src["results"]
        require(
            len(rr) == src["total_queries"] and all(r["context"] for r in rr),
            "missing data",
        )
        if s == "beam":
            require(
                all(rules[r["query_id"]] == r["meta"]["rubric"] for r in rr),
                "rubric drift",
            )

        def tokens(r):
            def render(c):
                return ds.build_rag_prompt(
                    r["query"],
                    c,
                    ds.task_type,
                    src["split"],
                    None,
                    dict(r["meta"], _raw_response=None),
                )

            return len(enc.encode_ordinary(render(r["context"]))), len(
                enc.encode_ordinary(render(""))
            )

        with ThreadPoolExecutor(6) as pool:
            full, empty = zip(*pool.map(tokens, rr))
        calls = (
            sum(len(r["meta"]["rubric"]) or int(bool(r["gold_answers"])) for r in rr)
            if s == "beam"
            else 0
            if s == "replay"
            else len(rr)
        )
        rows[s] = dict(
            n=len(rr),
            judges=calls,
            archive=sum(r["context_tokens"] for r in rr),
            full=sum(full),
            empty=sum(empty),
            peak=max(full),
            ingest=src["ingestion_time_ms"] / 3600000,
            search=sum(r["retrieve_time_ms"] for r in rr) / 3600000,
            sha=ref["sha256"],
        )
        print(s, rows[s], flush=True)
    save(
        OUT,
        dict(templates=templates, rows=rows, rev=REV, tokenizer=tiktoken.__version__),
    )


def build():
    source = read(OUT)
    require(
        source["rev"] == REV and source["tokenizer"] == tiktoken.__version__, "source"
    )
    cells = source["rows"]
    old = read(amb.LAB / "reader02/answers.json")
    enc = tiktoken.get_encoding("o200k_base")
    from reader02 import inputs

    prompts = {(q, h): t.format(query=x, context=c) for q, h, x, c, t in inputs()[1]}
    overhead = []
    for f in (amb.LAB / "reader03/calls").glob("*.json"):
        log = read(f)
        cfg = log["spec"]
        if cfg["arm"] != "C":
            continue
        text = prompts[cfg["qid"], cfg["context"]]
        require(sha(text.encode()) == cfg["input"] and cfg["qid"] in old, "prompt")
        overhead.append(
            log["attempts"][-1]["usage"]["inputTokens"] - len(enc.encode_ordinary(text))
        )
    require(len(overhead) == 24, "calibration")
    totals = {}
    for s, r in cells.items():
        keys = read(BASE / "R" / (s + ".json"))["requests"]
        for role, n in [("reader", r["n"]), ("judge", r["judges"])]:
            records = [
                read(BASE / role / (k + ".json"))["attempts"][-1]
                for k in keys
                if (BASE / role / (k + ".json")).exists()
            ]
            require(
                len(records)
                == (
                    (20 if s == "replay" else 12)
                    if role == "reader"
                    else (0 if s == "replay" else 30 if s == "beam" else 12)
                ),
                "sample",
            )

            def estimate(fn):
                return round(n * mean(fn(y) for y in records)) if n else 0

            r[role + "Seconds"] = estimate(lambda x: x["seconds"])
            r[role + "Out"] = estimate(lambda x: x["usage"]["output_tokens"])
            if role == "judge":
                r["judgeIn"] = estimate(lambda x: x["usage"]["input_tokens"])
        r["readerIn"] = round(r["full"] + r["n"] * mean(overhead))
        r["noMemoryIn"] = round(r["empty"] + r["n"] * mean(overhead))
        r["tokens"] = sum(
            r[k] for k in ("readerIn", "readerOut", "judgeIn", "judgeOut")
        )
        r["seconds"] = r["readerSeconds"] + r["judgeSeconds"]
    for k in (
        "n",
        "judges",
        "archive",
        "tokens",
        "seconds",
        "readerIn",
        "readerOut",
        "judgeIn",
        "judgeOut",
        "readerSeconds",
        "judgeSeconds",
        "noMemoryIn",
        "ingest",
        "search",
    ):
        totals[k] = sum(r[k] for r in cells.values())
    require(totals["n"] == 5032 and totals["judges"] == 5094, "population")
    return dict(
        rows=cells,
        total=totals,
        revision=REV,
        overhead=mean(overhead),
        inputs=sha(OUT.read_bytes()),
        templates=source["templates"],
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    if args.count:
        count()
    info = build()
    print(info["total"], info["overhead"])
    catalog = json.loads(SITE.read_text()[18:-2])
    if args.write:
        catalog["fullCost"] = info
        SITE.write_text(
            "const CITATIONS = "
            + json.dumps(catalog, indent=2, ensure_ascii=False)
            + ";\n"
        )
    else:
        require(catalog.get("fullCost") == info, "site mismatch")
