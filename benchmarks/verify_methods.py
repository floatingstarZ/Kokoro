"""Independent offline audit of deposited judgments and optional component traces."""

import argparse
import re
from collections import Counter

from check import HERE, digest, read, require
from lab_sources import BASE, offline, source
from panels import L, S, load


def questions():
    locomo = read(load(L) / "data/locomo10.json")
    cleaned = read(load(S) / "longmemeval_s_cleaned.json")
    return {
        "locomo": {
            f"conv{i}_q{j}": (item["question"], str(item["answer"]))
            for i, history in enumerate(locomo)
            for j, item in enumerate(history["qa"])
            if item["category"] != 5
        },
        "longmemeval": {
            item["question_id"]: (item["question"], str(item["answer"]))
            for item in cleaned
        },
    }


def audit():
    repo = source("memory-benchmarks")
    text = (repo / "README.md").read_text()
    for name, local in questions().items():
        block = text.split(
            "#### " + {"locomo": "LoCoMo", "longmemeval": "LongMemEval"}[name] + "\n", 1
        )[1]
        table = block.split("<details>", 1)[0]
        require(table.index("Top 200") < table.index("Top 50"), "column order")
        expected = re.findall(r"\((\d+)/(\d+)\)", table)
        require(len(expected) == 2, "README schema")
        pair = []
        for cutoff, (headline, total) in zip((200, 50), expected, strict=True):
            suffix = "_top50" if cutoff == 50 else ""
            data = read(repo / f"results/platform/{name}{suffix}_results.json")
            key = f"top_{cutoff}"
            rows = data["evaluations"]
            require(len(rows) == int(total) == len(local), name)
            items = {
                r["question_id"]: (r["question"], str(r["ground_truth_answer"]))
                for r in rows
            }
            require(items.keys() == local.keys(), "ID mismatch")
            require(
                all(gold == local[k][1] for k, (_, gold) in items.items()),
                "reference mismatch",
            )
            delta = {k for k in items if items[k] != local[k]}
            require(
                delta == ({"eac54add"} if name == "longmemeval" else set()),
                "question drift",
            )
            if delta:
                require(
                    local["eac54add"][0].replace("buisiness", "business")
                    == items["eac54add"][0],
                    "typo drift",
                )
            votes = {}
            for r in rows:
                decision = r["cutoff_results"][key]
                require(decision["memories_evaluated"] == cutoff, key)
                votes[r["question_id"]] = decision["judgment"]
            counts = Counter(votes.values())
            require(
                set(counts) <= {"PASS", "FAIL", "CORRECT", "WRONG", "ERROR"},
                "unknown verdict",
            )
            n = counts["PASS"] + counts["CORRECT"]
            summary = data["metrics_by_cutoff"][key]["overall"]
            require(
                summary["total"] == len(local)
                and summary.get("correct", summary.get("passed")) == n,
                "summary mismatch",
            )
            print(
                name,
                key,
                "README",
                headline,
                "trace",
                n,
                "/",
                total,
                "error",
                counts["ERROR"],
            )
            pair.append((items, votes))
        require(pair[0][0] == pair[1][0], "different input or reference")
        print(
            "paired judgments (200, 50)",
            Counter((pair[0][1][k], pair[1][1][k]) for k in local),
        )


def compare(run):
    require(run.isalnum(), "simple run ID")
    root = BASE / "runs" / run
    group = ("mem0-local", "a-mem-cos", "light-qdrant", "memos-cos")
    from mini import MINI_SIZES, eligible, fingerprint
    from panels import draw

    lock = HERE / "mini-v1.lock.json"
    require(
        read(root / "inputs.json")["sample"] == digest(lock), "different sample version"
    )
    for suite, expected in MINI_SIZES.items():
        picked = draw(suite, eligible(suite), expected)
        require(
            fingerprint(picked) == read(lock)["samples"][suite], "different sample IDs"
        )
        rows = [r for file in (root / suite).glob("*.json") for r in read(file)["rows"]]
        require(
            len(rows) == expected and {r["key"] for r in rows} == set(picked),
            "incomplete run",
        )
        same = sum(
            "error" not in r
            and all(len(r["rank"][m]) == 5 for m in group)
            and len({tuple(r["rank"][m]) for m in group}) == 1
            for r in rows
        )
        print(run, suite, "four identical top fives", same, "/", expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*")
    offline()
    audit()
    for run_id in parser.parse_args().runs:
        compare(run_id)
