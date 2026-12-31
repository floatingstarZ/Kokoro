"""Blind paired inputs, strict local scoring and non-model controls."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from check import CACHE, HERE, digest, read, require, rows
from lab_sources import BASE, offline, save
from mini import fingerprint
from panels import load

ROOT = BASE / "paired"
DC = "dc-retail"
REF = "referent"
CONDITIONS = {"L1": ("A", "B"), "L2": ("A", "B"), REF: ("relative", "explicit")}


def selected(full):
    lock = read(HERE / "mini-v1.lock.json")
    require(lock["base"] == digest(HERE / "2026-12.lock.json"), "source lock")
    panels = read(CACHE.parents[1] / "mini-v1/panels.json")
    picks = {}
    for suite in (DC, REF):
        require(
            fingerprint(panels[suite]) == lock["samples"][suite], "selection digest"
        )
        picks[suite] = {k for ids in panels[suite].values() for k in ids}
        require(len(picks[suite]) == (16 if suite == DC else 9), "selection size")
    return picks if not full else None


def examples(full=False):
    panels = selected(full)
    for level, kind in (("L1", "probes"), ("L2", "arms")):
        for row in rows(load(DC) / f"retaildesk/retaildesk_release_{kind}.jsonl"):
            key = row["pair_id"]
            if panels and key not in panels[DC]:
                continue
            if level == "L2":
                require(
                    hashlib.sha256(row["prompt"].encode()).hexdigest()
                    == row["prompt_sha256"],
                    "prompt digest",
                )
                options = row["answer_map"]
            else:
                options = {k: k for k in row["action_set"]}
            valid = {k for k, v in options.items() if v in row["correct"]}
            require(
                valid and all(k in row["prompt"] for k in options), "unknown option"
            )
            yield (
                level,
                key,
                row["arm"],
                "-",
                {"prompt": row["prompt"]},
                valid,
                min(options),
            )
    for row in rows(load(REF) / "data/probes/main/histories.jsonl"):
        key = row["base_id"]
        if panels and key not in panels[REF]:
            continue
        sessions = [
            {
                "date": s["date"],
                "turns": [
                    {"speaker": t["speaker"], "text": t["text"]} for t in s["turns"]
                ],
            }
            for s in row["sessions"]
        ]
        for q in row["questions"]:
            yield (
                REF,
                key,
                row["wording"],
                q["qid"],
                {"sessions": sessions, "question": q["text"]},
                {q["gold"]},
                "no",
            )


def bundle(full=False):
    inputs, labels, control = {}, {}, {}
    for task, pair, arm, qid, payload, gold, constant in examples(full):
        token = fingerprint(["paired-v1", task, pair, arm, qid])
        require(token not in labels and all(gold), "nonunique or empty target")
        inputs[token] = payload
        labels[token] = (task, pair, arm, qid, gold)
        control[token] = constant
    require(len(inputs) == (1780 if full else 136), "row count")
    for token, (task, pair, arm, qid, gold) in labels.items():
        if task in ("L1", "L2") and arm == "A":
            twin = fingerprint(["paired-v1", task, pair, "B", qid])
            require(
                control[token] == control[twin]
                and not gold.intersection(labels[twin][4]),
                "incompatible DC pair",
            )
    return inputs, labels, control


def score(labels, pred):
    require(
        isinstance(pred, dict) and pred.keys() <= labels.keys(),
        "unknown prediction keys",
    )
    paired = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for token, (task, pair, arm, qid, accepted) in labels.items():
        answer = pred.get(token)
        hit = isinstance(answer, str) and answer.strip() in accepted
        paired[task][pair][arm][qid] = int(hit)
    report = {"total": len(labels), "missing": len(labels) - len(pred)}
    for task, groups in paired.items():
        a, b = CONDITIONS[task]
        metrics = defaultdict(list)
        for sides in groups.values():
            require(
                set(sides) == {a, b} and sides[a].keys() == sides[b].keys(),
                "unpaired history",
            )
            trials = [(v, sides[b][k]) for k, v in sides[a].items()]
            for side in (a, b):
                metrics[side].append(mean(sides[side].values()))
            metrics["both"].append(mean(x * y for x, y in trials))
            metrics[a + "_only"].append(mean(x * (1 - y) for x, y in trials))
            metrics[b + "_only"].append(mean(y * (1 - x) for x, y in trials))
        report[task] = {
            "pairs": len(groups),
            "matched_questions": sum(len(s[a]) for s in groups.values()),
            **{k: round(mean(v), 6) for k, v in metrics.items()},
        }
    return report


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate prediction")
    return dict(pairs)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--full", action="store_true")
    cli.add_argument("--predictions", type=Path)
    args = cli.parse_args()
    offline()
    inputs, labels, constant = bundle(args.full)
    folder = ROOT / ("full" if args.full else "mini")
    save(folder / "blind.json", {k: inputs[k] for k in sorted(inputs)})
    checks = {"constant": score(labels, constant), "empty": score(labels, {})}
    perfect = {key: min(gold) for key, (*_, gold) in labels.items()}
    checks["positive"] = score(labels, perfect)
    one_side = score(
        labels, {k: v for k, v in perfect.items() if labels[k][2] in ("relative", "A")}
    )
    for task, (a, b) in CONDITIONS.items():
        require(
            checks["empty"][task]["both"] == 0
            and checks["positive"][task]["both"] == 1
            and one_side[task]["both"] == 0
            and one_side[task][a + "_only"] == 1,
            "score invariants",
        )
    for task in ("L1", "L2"):
        require(checks["constant"][task]["both"] == 0, "constant paired success")
    checks["blind_sha256"] = digest(folder / "blind.json")
    save(folder / "checks.json", checks)
    if args.predictions:
        pred = json.loads(args.predictions.read_text(), object_pairs_hook=unique)
        report = score(labels, pred)
        save(
            folder / (fingerprint(pred) + ".json"),
            {"blind_sha256": checks["blind_sha256"], "score": report},
        )
        print(json.dumps(report))
    else:
        print(folder, checks["constant"], checks["blind_sha256"])


if __name__ == "__main__":
    main()
