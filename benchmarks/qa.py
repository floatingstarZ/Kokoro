"""Offline QA panels. Only the blind/ directory is intended for answering."""

import argparse
import ast
import csv
import hashlib
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pyarrow.parquet as pq
from check import read, require
from lab_sources import BASE, LOCK, offline, save, source
from reproduce import bm25

MAB = "MemoryAgentBench"
BEAM = "BEAM"
PERSONA = "PersonaMem-v2"
OUT = BASE / "qa"
SUITES = (MAB, PERSONA, BEAM)
PANEL_SHA = "e204503941d3ffe11af4ab04cdb41c5e2144674e89269ddde5275f4cb03b83d5"
KEY_SHA = "c0468a5ce503e1761958dca6b217001beb7ca852280f2619c37b0d5e3796b455"


def sha(x):
    return hashlib.sha256(x.encode()).hexdigest()


def fingerprint(x):
    return sha(json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def choose(items, k, salt):
    return sorted(items, key=lambda i: sha(f"{salt}/{i}"))[:k]


def history(turns):
    return [
        {"role": t["role"], "content": t["content"]}
        for t in turns
        if t["role"] in ("user", "assistant")
    ]


def build():
    histories, questions, keys = {}, {}, {}

    def add(suite, label, context, question, gold, choices=None):
        key = sha(f"qa-v1/{suite}/{label}")[:20]
        require(key not in keys and context and question, "empty or duplicate question")
        h = fingerprint(context)
        histories[h] = context
        questions[key] = {"history": h, "question": question}
        if choices:
            questions[key]["choices"] = choices
        keys[key] = {"suite": suite, "ref": label, "gold": gold}

    def parquet(name):
        return pq.read_table(
            next((source(name) / "data").glob("*.parquet"))
        ).to_pylist()

    for r in parquet(MAB):
        group = r["metadata"]["source"]
        require(len(r["questions"]) == len(r["answers"]) == 100, "conflict panel")
        for i in choose(range(100), 4, "qa-v1/" + group):
            add(MAB, f"{group}/{i}", r["context"], r["questions"][i], r["answers"][i])
    folder = source(PERSONA)
    csv.field_size_limit(2**28)
    with (folder / "benchmark/text/benchmark.csv").open(
        encoding="utf-8", newline=""
    ) as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 5000, "persona pool")
    for kind in sorted({r["pref_type"] for r in rows}):
        for i in choose(
            [j for j, r in enumerate(rows) if r["pref_type"] == kind], 2, "v2-persona"
        ):
            r = rows[i]
            path = r["chat_history_32k_link"]
            require(path in LOCK[PERSONA]["files"], "unlocked history")
            turns = history(read(folder / path)["chat_history"])
            question = ast.literal_eval(r["user_query"])["content"]
            choices = [r["correct_answer"], *ast.literal_eval(r["incorrect_answers"])]
            require(len(choices) == len(set(choices)) == 4, "options")
            require(
                all(
                    question != t["content"] and choices[0] != t["content"]
                    for t in turns
                ),
                "answer leak",
            )
            order = choose(range(4), 4, "qa-v1/choices/" + str(i))
            add(
                PERSONA,
                str(i),
                turns,
                question,
                "ABCD"[order.index(0)],
                {c: choices[j] for c, j in zip("ABCD", order, strict=True)},
            )
    data = {r["conversation_id"]: r for r in parquet(BEAM)}
    require(len(data) == 20, "beam population")
    for cid in choose(data, 2, "qa-v1/beam"):
        r = data[cid]
        chats = [history(session) for session in r["chat"]]
        ids = [t["id"] for session in r["chat"] for t in session]
        require(ids == list(range(sum(map(len, chats)))), "BEAM source offsets")
        probes = ast.literal_eval(r["probing_questions"])
        require(len(probes) == 10, "beam types")
        for kind, items in probes.items():
            i = choose(range(len(items)), 1, f"qa-v1/{cid}/{kind}")[0]
            q = items[i]
            add(
                BEAM,
                f"{cid}/{kind}/{i}",
                chats,
                q["question"],
                {k: v for k, v in q.items() if k != "question"},
            )
    require(
        Counter(k["suite"] for k in keys.values()) == {MAB: 32, PERSONA: 14, BEAM: 20},
        "panel size",
    )
    panel = {"histories": histories, "questions": dict(sorted(questions.items()))}
    require(
        fingerprint(panel) == PANEL_SHA and fingerprint(keys) == KEY_SHA,
        "QA panel drift",
    )
    return panel, keys


def tokens(text):
    return set(re.findall(r"[^\W_]+", text.casefold()))


@lru_cache(maxsize=1)
def facts(context):
    return [(tokens(line), line) for line in context.splitlines()[1:] if line.strip()]


def answer(q, context):
    words = tokens(q["question"])
    if "choices" in q:
        # Match the answer against a small number of user utterances only.
        user = [tokens(t["content"]) for t in context if t["role"] == "user"]
        selected = sorted(user, key=lambda x: len(words & x), reverse=True)[:5]
        clues = set().union(*selected) - words

        def overlap(letter):
            option = tokens(q["choices"][letter]) - words
            return len(clues & option) / max(1, len(option))

        return max(q["choices"], key=overlap)
    if isinstance(context, str):
        # Lexical single-fact heuristic, last seen wins on equal overlap.
        _, (_, line) = max(
            enumerate(facts(context)), key=lambda x: (len(words & x[1][0]), x[0])
        )
        return re.split(r"\b(?:is|was|in|at|to)\b", line)[-1].strip(" .")
    # Do not manufacture a rubric score.
    return None


def beam_evidence(panel, keys):
    ranks = {}
    counts = Counter()
    for key, q in panel["questions"].items():
        if keys[key]["suite"] != BEAM:
            continue
        docs = [
            t["content"]
            for session in panel["histories"][q["history"]]
            for t in session
        ]
        ranks[key] = bm25(q["question"], docs, 5)
        refs = keys[key]["gold"].get("source_chat_ids", [])
        gold = (
            {i for ids in refs.values() for i in ids}
            if isinstance(refs, dict)
            else set(refs)
        )
        require(gold <= set(range(len(docs))), "unknown source")
        if not gold:
            counts["no_refs"] += 1
            continue
        counts["scored"] += 1
        counts["over_budget"] += len(gold) > 5
        counts["any@5"] += bool(gold.intersection(ranks[key]))
        counts["all@5"] += gold.issubset(ranks[key])
    return counts, ranks


def norm(x):
    return " ".join(x.casefold().split())


def score(panel, keys, submission):
    require(submission["sample"] == fingerprint(panel), "wrong sample")
    outputs = submission["outputs"]
    require(
        isinstance(outputs, dict) and not outputs.keys() - keys.keys(),
        "unknown prediction",
    )
    report = {}
    for suite in SUITES:
        ids = [k for k in keys if keys[k]["suite"] == suite]
        valid = correct = 0
        for k in ids:
            y = outputs.get(k)
            if not isinstance(y, str) or not y.strip():
                continue
            if suite == PERSONA and y not in list("ABCD"):
                continue
            valid += 1
            gold = keys[k]["gold"]
            if suite == MAB:
                correct += any(norm(y) == norm(s) for s in gold)
            elif suite == PERSONA:
                correct += y == gold
        result = {"total": len(ids), "valid": valid}
        if suite == BEAM:
            result["status"] = "ungraded"
        else:
            result.update(correct=correct, accuracy=correct / len(ids))
        report[suite] = result
    return report


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate key")
    return d


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", type=Path)
    args = parser.parse_args()
    offline()
    panel, keys = build()
    digest = fingerprint(panel)
    if args.score:
        submission = json.loads(args.score.read_text(), object_pairs_hook=unique)
    else:
        save(OUT / "blind" / "panel.json", panel)
        save(
            OUT / "blind" / "template.json",
            {"sample": digest, "outputs": dict.fromkeys(panel["questions"])},
        )
        save(OUT / "judge" / "key.json", keys)
        outputs = {
            k: answer(q, panel["histories"][q["history"]])
            for k, q in panel["questions"].items()
        }
        submission = {"sample": digest, "outputs": outputs}
        save(OUT / "baseline.json", submission)
        counts, ranks = beam_evidence(panel, keys)
        save(
            OUT / "beam-retrieval.json",
            {"sample": digest, "metrics": counts, "rank": ranks},
        )
        print("BEAM retrieval only", dict(counts))
    report = {
        "sample": digest,
        "histories": len(panel["histories"]),
        "scores": score(panel, keys, submission),
    }
    save(OUT / "reports" / (fingerprint(submission) + ".json"), report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
