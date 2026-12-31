"""Independent replay from original public data and CLI responses. No model requests."""

import argparse
import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path
from statistics import mean
import tiktoken

from codex_amb import LAB, persona_data, check

HERE = Path(__file__).resolve().parent
BASE = LAB / "alignment"
ROOT = LAB / "reader02"
SITE = HERE / "leaderboard/references.js"


def load(p):
    return json.loads(p.read_text())


def sha(x):
    return hashlib.sha256(x).hexdigest()


def norm(x):
    return " ".join(x.lower().split())


def audit(write):
    manifest = load(ROOT / "manifest.json")
    check(sha((HERE / "reader02.py").read_bytes()) == manifest["source"], "script")
    check(sha((HERE / "READER02_PLAN.md").read_bytes()) == manifest["plan"], "plan")
    q, docs, out, _ = persona_data()
    original = {r["query_id"]: r for r in out["results"]}
    people = {}
    for k in sorted(q, key=lambda k: sha(("amb20-v1/" + k).encode())):
        people.setdefault(q[k]["user_id"], k)
        if len(people) == 20:
            break
    ids = sorted(people.values(), key=lambda k: sha(("reader-02/" + k).encode()))[:12]
    check(ids == manifest["ids"], "selection")
    picks = next(
        ast.literal_eval(n.value)
        for n in ast.parse((HERE / "reader02.py").read_bytes()).body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PICKS"
    )
    code = subprocess.check_output(
        [
            "git",
            "-C",
            BASE / "lineage",
            "show",
            "7021c59:src/memory_bench/dataset/base.py",
        ]
    )
    old = next(
        ast.literal_eval(n.value)
        for n in ast.parse(code).body
        if isinstance(n, ast.Assign)
        and getattr(n.targets[0], "id", "") == "_DEFAULT_MCQ_PROMPT"
    )
    result = load(ROOT / "results.json")
    attempts = load(ROOT / "answers.json")
    prev = load(BASE / "R/replay.json")
    enc = tiktoken.get_encoding("cl100k_base")
    keys = set()
    counts = {}
    repeats = {}
    for i, k in enumerate(ids):
        r = original[k]
        gold = q[k]["gold_answers"][-1].lower()
        row = result["rows"][k]
        check(
            row["gold"] == gold
            and row["choices"]["R0"] == r["answer"]
            and row["choices"]["R1"] == prev["records"][k]["answer"],
            "prior",
        )
        check(
            len({norm(t) for t in re.split(r"(?m)^\([abcd]\)\s*", r["query"])[1:]})
            == 4,
            "options",
        )
        history = "\n\n".join(
            docs[n]["content"]
            for n in sorted(q[k]["gold_ids"], key=lambda t: int(t.split("_")[-1]))
        )
        h = re.split(r"\n\n(?=\[(?:SYSTEM|USER|ASSISTANT)\] )", history)
        text = norm(
            re.sub(
                r"^(?:User: [^\n]+\n\n)?(?:User: )?",
                "",
                q[k]["meta"]["retrieval_query"],
            )
        )
        for arm, c in zip(
            ("R2", "R3", "R4", "R5"),
            (r["context"], history, "", "\n\n".join(h[idx] for idx in picks[i])),
            strict=True,
        ):
            log = attempts[k][arm]
            keys.add(log["key"])
            call = load(ROOT / "reader" / (log["key"] + ".json"))
            spec = call["spec"]
            flags = spec["flags"]
            check(
                spec["input"] == sha(old.format(context=c, query=r["query"]).encode()),
                "task",
            )
            check(
                flags[flags.index("--model") + 1] == "gpt-6-luna"
                and flags[flags.index("--effort") + 1] == "high",
                "model",
            )
            final = call["attempts"][-1]
            check(
                final["status"] == "ok"
                and set(final["items"]) <= {"agent_message", "reasoning"},
                "CLI",
            )
            x = json.loads(final["answer"])["choice"].lower()
            check(x in ("a", "b", "c", "d") and x == row["choices"][arm], "answer")
            counts.setdefault(arm, []).append(len(enc.encode_ordinary(c)))
            repeats.setdefault(arm, []).append(int(text in norm(c)))
        check(
            row["correct"]
            == {arm: int(v.lower() == gold) for arm, v in row["choices"].items()},
            "grade",
        )
    check(len(keys) == 48 and len(result["rows"]) == 12, "coverage")
    for arm, v in result["summary"].items():
        rows = [r["correct"] for r in result["rows"].values()]
        diffs = [r[arm] - r[v["ref"]] for r in rows]
        check(
            v["n"] == sum(r[arm] for r in rows)
            and v["up"] == diffs.count(1)
            and v["down"] == diffs.count(-1),
            "paired",
        )
        check(v["tokens"] == round(mean(counts.get(arm, counts["R2"]))), "length")
    info = dict(
        summary=result["summary"],
        n=12,
        plan=manifest["plan"],
        evidence=sha((ROOT / "results.json").read_bytes()),
        repeats={k: sum(v) for k, v in repeats.items()},
    )
    catalog = json.loads(SITE.read_text()[18:-2])
    print(json.dumps(info, ensure_ascii=False))
    if write:
        catalog["reader02"] = info
        SITE.write_text(
            "const CITATIONS = "
            + json.dumps(catalog, indent=2, ensure_ascii=False)
            + ";\n"
        )
    else:
        check(catalog.get("reader02") == info, "board")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    audit(parser.parse_args().write)
