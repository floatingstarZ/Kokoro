"""Recount public AMB replay from CLI attempts. Never call a model or EvalRunner."""

import argparse
import gzip
import hashlib
import json
import math
import subprocess
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

import tiktoken

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / ".kokoro/benchmarks"
ROOT = LAB / "alignment"
BOARD = HERE / "leaderboard/references.js"
REV = "9905feb48f7f0a820629ac06a88b75ecfef77b7f"
SUITES = dict(
    long="longmemeval",
    locomo="locomo",
    replay="personamem",
    beam="beam",
    life="lifebench",
)
sys.path.insert(0, str(ROOT / "src"))
from memory_bench.dataset import get_dataset


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(o):
    return sha(
        json.dumps(
            o, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    )


def load(p):
    return json.loads(p.read_text())


def pairs(values):
    n = len(values)
    a, b = zip(*values)
    same = sum(x == y for x, y in values)
    p = same / n
    chance = mean(a) * mean(b) + (1 - mean(a)) * (1 - mean(b))
    z = 1.95996398454
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return dict(
        n=n,
        same=same,
        agree=100 * p,
        kappa=None
        if chance == 1 or not set(a + b) <= {0, 1}
        else (p - chance) / (1 - chance),
        ci=[100 * (mid - radius), 100 * (mid + radius)],
        up=sum(y > x for x, y in values),
        down=sum(y < x for x, y in values),
        delta=100 * (mean(b) - mean(a)),
        mae=100 * mean(abs(x - y) for x, y in values),
    )


def audit(write):
    catalog = json.loads(BOARD.read_text()[18:-2])
    manifest = load(ROOT / "manifest.json")
    check(
        manifest["amb"] == REV
        and manifest["plan"] == sha((HERE / "ALIGNMENT_PLAN.md").read_bytes()),
        "wrong protocol",
    )
    for f, h in manifest["source"].items():
        check(sha((HERE / f).read_bytes()) == h, f)
    check(list(manifest["panels"]) == list(SUITES), "suites")
    enc = tiktoken.get_encoding("cl100k_base")
    logs = {}
    statuses = Counter()
    used = set()
    evidence = {}
    for role, model in [("reader", "gpt-6-luna"), ("judge", "gpt-6.1-sol")]:
        for f in (ROOT / role).glob("*.json"):
            x = load(f)
            cfg = x["spec"]
            attempts = x["attempts"]
            last = attempts[-1]
            flags = cfg["flags"]
            check(f.stem == digest(cfg) and x["sha"] == digest(attempts), "hash")
            check(
                cfg["amb"] == REV
                and cfg["cli"] == manifest["cli"]
                and cfg["plan"] == manifest["plan"],
                "config",
            )
            check(
                flags[flags.index("--model") + 1] == model
                and flags[flags.index("--effort") + 1] == "high",
                "model",
            )
            check(
                load(Path(flags[flags.index("--output-schema") + 1])) == cfg["schema"],
                "schema",
            )
            check(
                1 <= len(attempts) <= 3
                and last["status"] == "ok"
                and last["exit"] == 0
                and set(last["items"]) <= {"reasoning", "agent_message"},
                "bad CLI",
            )
            statuses.update(t["status"] for t in attempts)
            logs[role, cfg["input"]] = (f.stem, json.loads(last["answer"]))
            evidence[f.stem] = x["sha"]
    summary = {}
    binary = []
    changes = []
    matrix_hashes = {}
    for s, name in SUITES.items():
        d = get_dataset(name)
        entry = manifest["panels"][s]
        ref = entry["ref"]
        raw = subprocess.check_output(
            [
                "git",
                "-C",
                LAB / "hindsight-review/amb.git",
                "show",
                REV + ":" + ref["path"],
            ]
        )
        check(sha(raw) == ref["sha256"], "archive")
        source = json.loads(gzip.decompress(raw))
        check(source["split"] == entry["split"], "split")
        selected = {
            r["query_id"]: r for r in source["results"] if r["query_id"] in entry["ids"]
        }
        blind = load(
            LAB
            / ("codex-lab/replay" if s == "replay" else "matrix/" + s)
            / "blind.json"
        )
        check(
            selected.keys() == blind.keys()
            and len(selected) == (20 if s == "replay" else 12),
            "qid",
        )
        tokens = [len(enc.encode_ordinary(q["context"])) for q in selected.values()]
        old = {
            k: q["score"] if s == "beam" else int(q["correct"])
            for k, q in selected.items()
        }
        series = [old]
        for stage in ["J", "R"]:
            path = ROOT / stage / (s + ".json")
            out = load(path)
            matrix_hashes[stage + s] = sha(path.read_bytes())
            check(out["records"].keys() == selected.keys(), "incomplete")
            keys = []

            def lookup(role, prompt):
                key, response = logs[role, sha(prompt.encode())]
                used.add(key)
                keys.append(key)
                return response

            scores = {}
            for (qid, q), n in zip(selected.items(), tokens, strict=True):
                rec = out["records"][qid]
                query = q["query"]
                meta = q["meta"]
                gold = q["gold_answers"]
                ans = q["answer"]
                check(
                    n == q["context_tokens"] == rec["tokens"]
                    and sha(q["context"].encode()) == rec["context_sha"],
                    "context",
                )
                if stage == "R":
                    prompt = d.build_rag_prompt(
                        query,
                        q["context"],
                        d.task_type,
                        entry["split"],
                        None,
                        dict(meta, _raw_response=None),
                    )
                    check(query in prompt and q["context"] in prompt, "truncated")
                    result = lookup("reader", prompt)
                    ans = (
                        result["choice"].strip().lower().strip("(). ")[:1]
                        if s == "replay"
                        else result["answer"]
                    )
                check(ans == rec["answer"], "answer")
                if s == "replay":

                    def letter(x):
                        return x.strip().lower().strip("(). ")[:1]

                    score = int(letter(ans) in {letter(g) for g in gold})
                elif s == "beam":
                    points = []

                    class Collector:
                        def generate(self, prompt, schema):
                            response = lookup("judge", prompt)
                            check(response["score"] in (0, 0.5, 1), "off grid")
                            points.append(response["score"])
                            return response

                    for item in meta["rubric"]:
                        if (
                            meta["question_category"] == "event_ordering"
                            and "should" not in item.lower()
                        ):
                            item = "LLM response should mention: " + item
                        d._rubric_item_score(query, ans, item, Collector())
                    check(len(points) == len(meta["rubric"]), "missing point")
                    score = mean(points)
                else:
                    template = (
                        d.get_judge_prompt_fn(meta["question_type"], meta)
                        if s == "long"
                        else d.build_judge_prompt
                    )
                    response = lookup("judge", template(query, gold, ans))
                    check(
                        type(response["correct"]) is bool
                        and response["reason"] == rec["reason"],
                        "verdict",
                    )
                    score = int(response["correct"])
                check(score == rec["score"], "score")
                scores[qid] = score
            check(
                sorted(keys) == out["requests"]
                and math.isclose(mean(scores.values()), out["accuracy"]),
                "summary",
            )
            series.append(scores)
        comp = [tuple(t[k] for t in series) for k in old]
        a = [(x, y) for x, y, _ in comp]
        b = [(y, z) for _, y, z in comp]
        if s in ("long", "locomo", "life"):
            binary.extend(a)
        if s == "replay":
            check(old == series[1], "letter mismatch")
        if s == "beam":

            def beam_group(event):
                return pairs(
                    [
                        pair
                        for q, pair in zip(selected.values(), a, strict=True)
                        if (q["meta"]["question_category"] == "event_ordering") == event
                    ]
                )

            event_stats = [beam_group(True), beam_group(False)]
        summary[s] = dict(
            scores=[100 * mean(t.values()) for t in series],
            n=len(a),
            context=mean(tokens),
            judge=pairs(a),
            reader=pairs(b),
        )
        for k, (x, y, z) in zip(old, comp, strict=True):
            if x != y or y != z:
                changes.append([s, k, x, y, z])
    check(used == set(evidence), "untracked attempts")
    macro = [mean(v["scores"][i] for v in summary.values()) for i in range(3)]
    data = dict(
        revision=REV,
        plan=manifest["plan"],
        rows=summary,
        macro=macro,
        binary=pairs(binary),
        beam=event_stats,
        unique=len(used),
        attempts=dict(statuses),
        evidence=digest([manifest, matrix_hashes, evidence]),
    )
    print(json.dumps(data, indent=2, ensure_ascii=False))
    for row in changes:
        print(*row)
    if write:
        catalog["alignment"] = data
        BOARD.write_text(
            "const CITATIONS = "
            + json.dumps(catalog, indent=2, ensure_ascii=False)
            + ";\n"
        )
    else:
        check(catalog.get("alignment") == data, "site and records disagree")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    audit(parser.parse_args().write)
