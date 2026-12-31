"""Replay LongMemEval Table 9 K=V/session BM25, retaining both filter conventions."""

import argparse
import json
import math
from statistics import mean

import ijson
import numpy as np
from check import CACHE, digest, download, require
from rank_bm25 import BM25Okapi

ORIGINAL = {
    "repo": "xiaowu0162/longmemeval",
    "source": "hf",
    "revision": "2ec2a557f339b6c0369619b1ed5793734cc87533",
}
SHA = "08d8dad4be43ee2049a22ff5674eb86725d0ce5ff434cde2627e5e8e7e117894"
FILE = CACHE.parents[1] / "repro/original-s.json"


def sessions(row):
    texts, gold = [], set()
    for i, (key, turns) in enumerate(
        zip(row["haystack_session_ids"], row["haystack_sessions"], strict=True)
    ):
        user = [t for t in turns if t["role"] == "user"]
        texts.append(" ".join(t["content"] for t in user))
        if "answer" in key and any(t.get("has_answer") for t in user):
            gold.add(i)
    return texts, gold


def bm25(query, docs, k):
    model = BM25Okapi([doc.split(" ") for doc in docs])
    return np.argsort(model.get_scores(query.split(" ")))[::-1][:k].tolist()


def metrics(order, gold, k):
    # Upstream DCG uses unit gain for both first and second place.
    weights = [1 / math.log2(max(2, i + 1)) for i in range(k)]
    dcg = sum(w for w, idx in zip(weights, order[:k]) if idx in gold)
    selected = set(order[:k])
    return [
        int(bool(gold & selected)),
        int(gold <= selected),
        dcg / sum(weights[: len(gold)]) if gold else 0.0,
    ]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--size", choices=["s", "m"], default="s")
    args = cli.parse_args()
    path = FILE.with_name(f"original-{args.size}.json")
    expected = (
        SHA
        if args.size == "s"
        else "fb5413e3b077c62927daab794836991a2fcfa61ceacab57dc679fb02daaff2d9"
    )
    if args.fetch and not path.exists():
        download(ORIGINAL, "longmemeval_" + args.size, path, expected)
    require(digest(path) == expected, "original LongMemEval digest")
    with path.open("rb") as source:
        replay(ijson.items(source, "item"), args.size)


def replay(data, size):
    scores = {}
    for row in data:
        docs, gold = sessions(row)
        order = bm25(row["question"], docs, 10)
        scores[row["question_id"]] = {
            "rank": order,
            "targets": sorted(gold),
            "values": metrics(order, gold, 5) + metrics(order, gold, 10),
        }
    require(len(scores) == 500, "original denominator")
    for mode in ("2024-10", "2025-04", "post-hoc-500"):
        rows = [
            r["values"]
            for key, r in scores.items()
            if mode == "post-hoc-500"
            or (not key.endswith("_abs") and (mode == "2024-10" or r["targets"]))
        ]
        if size == "m" and mode == "post-hoc-500":
            values = [round(mean(x), 3) for x in zip(*rows)]
            require(
                [values[i] for i in (1, 2, 4, 5)] == [0.634, 0.516, 0.710, 0.540],
                "Table 9 drift",
            )
        print(
            mode,
            len(rows),
            "any/all/ndcg @5, @10",
            [round(mean(x), 6) for x in zip(*rows)],
        )
    FILE.with_name(f"bm25-{size}-replay.json").write_text(
        json.dumps(scores, sort_keys=True)
    )


if __name__ == "__main__":
    main()
