"""Blind full-history QA payloads and separate local grading. No model or service calls."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, read, require, rows
from lab_sources import BASE, offline, save
from mini import fingerprint
from panels import OUT, L, S, load

ROOT = BASE / "blind"
VERSION = "history-v1"


def selected():
    parts = read(OUT / "panels.json")
    locked = read(HERE / "mini-v1.lock.json")["samples"]
    require({k: fingerprint(v) for k, v in parts.items()} == locked, "panel drift")
    return parts


def flat(groups):
    return {i for values in groups.values() for i in values}


def examples(parts):
    s = set(parts[S] + parts["qa-abstain"] + parts["qa-no-user-target"])
    for r in read(load(S) / "longmemeval_s_cleaned.json"):
        key = r["question_id"]
        if key not in s:
            continue
        history = [
            {
                "date": date,
                "turns": [{"role": t["role"], "content": t["content"]} for t in turns],
            }
            for date, turns in zip(
                r["haystack_dates"], r["haystack_sessions"], strict=True
            )
        ]
        label = (
            "abstain"
            if key in parts["qa-abstain"]
            else "unmarked"
            if key in parts["qa-no-user-target"]
            else "core"
        )
        yield (
            S,
            key,
            history,
            {"question": r["question"], "date": r["question_date"]},
            label,
            r["answer"],
        )
    wanted = set(parts[L] + parts["qa-adversarial"])
    for r in read(load(L) / "data/locomo10.json"):
        c = r["conversation"]
        history = [
            {
                "date": c[k + "_date_time"],
                "turns": [{"role": t["speaker"], "content": t["text"]} for t in turns],
            }
            for k, turns in c.items()
            if isinstance(turns, list)
        ]
        for i, q in enumerate(r["qa"]):
            key = f"{r['sample_id']}/{i}"
            if key in wanted:
                label = "abstain" if q["category"] == 5 else "core"
                yield (
                    L,
                    key,
                    history,
                    {"question": q["question"]},
                    label,
                    q.get("answer"),
                )
    wanted = flat(parts["cognoscenti"])
    seen = []
    file = load("cognoscenti") / "datasets/generated/team-seed-0/stream.jsonl"
    for r in rows(file):
        if r["kind"] == "event":
            seen.append(r)
        elif r["id"] in wanted:
            available = [
                t
                for t in seen
                if t["timestamp"] <= r["asked_at"]
                and (t["scope"]["kind"] == "org" or t["scope"] == r["asked_by"])
            ]
            history = [
                {k: t[k] for k in ("content", "timestamp", "actor", "scope", "source")}
                for t in available
            ]
            require(
                set(r["gold_event_ids"]) <= {t["id"] for t in available},
                "inaccessible source",
            )
            yield (
                "cognoscenti",
                r["id"],
                history,
                {k: r[k] for k in ("query", "asked_at", "asked_by", "as_of") if k in r},
                "core",
                r["gold_answer"],
            )
    wanted = set().union(*(flat(group) for group in parts["groupassist"]))
    path = load("groupassist") / "dataset"
    contexts = read(path / "contexts.json")
    for r in rows(path / "items.jsonl"):
        if r["iid"] not in wanted:
            continue
        history = [
            {"role": user, "content": text}
            for i, user, text in contexts[r["group"]]
            if i < r["cut_idx"]
        ]
        yield (
            "groupassist",
            r["iid"],
            history,
            {"question": r["query"]},
            "review",
            r.get("gt", r.get("criteria")),
        )


def build():
    histories, queries, private = {}, {}, {}
    for suite, key, history, query, label, target in examples(selected()):
        token = fingerprint([VERSION, suite, key])
        h = fingerprint(history)
        histories[h] = history
        queries[token] = {"history": h, "query": query}
        private[token] = {"suite": suite, "group": label, "target": target}
    require(
        Counter(r["suite"] for r in private.values())
        == {S: 60, L: 70, "cognoscenti": 24, "groupassist": 30},
        "coverage",
    )
    public = {
        "version": VERSION,
        "histories": histories,
        "questions": dict(sorted(queries.items())),
    }
    return public, private


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate key")
    return d


def grade(public, private, response):
    require(response.get("sample") == fingerprint(public), "wrong sample")
    answers = response["outputs"]
    require(answers.keys() == private.keys(), "missing or extra answers")
    results = defaultdict(Counter)
    for key, r in private.items():
        a = answers[key]
        k = results[r["suite"] + "/" + r["group"]]
        k["n"] += 1
        require(a is None or isinstance(a, str), "expect string or null")
        if a is None or not a.strip():
            k["failed"] += 1
        elif r["group"] == "review":
            k["to_review"] += 1
        elif r["group"] == "abstain":
            k["explicit_abstain"] += int(a.strip() == "<ABSTAIN>")
        else:
            k["false_abstain"] += int(a.strip() == "<ABSTAIN>")
            k["exact"] += int(
                " ".join(a.casefold().split())
                == " ".join(str(r["target"]).casefold().split())
            )
    return results


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--score", type=Path)
    opt = cli.parse_args()
    offline()
    visible, private = build()
    if opt.score:
        submission = json.loads(opt.score.read_text(), object_pairs_hook=unique)
        result = grade(visible, private, submission)
        save(ROOT / "results" / (fingerprint(submission) + ".json"), result)
        print(json.dumps(result))
        return
    sample = fingerprint(visible)
    blank = {"sample": sample, "outputs": dict.fromkeys(private)}
    save(ROOT / "public" / "inputs.json", visible)
    save(ROOT / "public" / "template.json", blank)
    save(ROOT / "judge" / "key.json", private)
    require(
        sum(v["failed"] for v in grade(visible, private, blank).values()) == 184,
        "failures",
    )
    test = {
        key: "<ABSTAIN>" if r["group"] == "abstain" else str(r["target"])
        for key, r in private.items()
    }
    check = grade(visible, private, {"sample": sample, "outputs": test})
    require(
        sum(v["explicit_abstain"] for v in check.values()) == 16
        and sum(v["exact"] for v in check.values()) == 138,
        "round trip",
    )
    print(sample, len(private), "blind cases verified")


if __name__ == "__main__":
    main()
