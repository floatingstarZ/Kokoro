"""Paper-derived sparse IMPRINT scoring on the existing development panels."""

import argparse
import math
from collections import Counter
from functools import lru_cache

from check import HERE, digest, download, read, require
from components import select
from lab_sources import BASE, offline, save
from mini import MINI_SIZES, eligible, fingerprint
from panels import L, S
from tokenizers import Tokenizer

ROOT = BASE.parent / "imprint"
LOCK = HERE / "imprint.lock.json"
TOKENIZER = {
    "repo": "facebook/contriever",
    "source": "model",
    "revision": "2bd46a25019aeea091fd42d1f0fd4801675cf699",
    "sha256": "5fd1c882abbd30517dced455a2c9768945ec726b96727927e4959348d9de550b",
}


def weight(n, df, specificity):
    if df == n:
        return 0.0
    p = df / n
    entropy = -p * math.log2(p) - (1 - p) * math.log2(1 - p)
    return math.log((n + 1) / (df + 1)) * (1 - entropy / 2 if specificity else 1)


def rank(q, docs, specificity):
    df = Counter()
    for doc in docs:
        df.update(doc.keys())
    coeff = {t: weight(len(docs), df[t], specificity) for t in sorted(set(q)) if df[t]}
    scores = [
        math.fsum(w * math.log1p(counts[t]) for t, w in coeff.items())
        for counts in docs
    ]
    return sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])[
        :5
    ]


def evaluate(tok):
    @lru_cache(8192)
    def terms(t):
        return tuple(tok.encode(t, add_special_tokens=False).ids)

    scores = {}
    sigs = {}
    for suite, prefix in ((S, "s"), (L, "l")):
        cases = select(suite)
        require(len(cases) == MINI_SIZES[suite], "sample changed")
        pool = Counter(r["kind"] for r in eligible(suite))
        kinds = Counter(r[1] for r in cases)
        for method in ("imprint", "idf"):
            ranks = {}
            counts = Counter()
            totals = Counter()
            for key, kind, _, q, texts, gold in cases:
                ids = rank(
                    terms(q), [Counter(terms(t)) for t in texts], method == "imprint"
                )
                require(gold and key not in ranks and len(ids) <= 5, "bad panel")
                ranks[key] = ids
                w = (
                    pool[kind] / pool.total() / kinds[kind]
                    if suite == S
                    else 1 / len(cases)
                )
                for m, hit in (
                    ("All", gold.issubset(ids)),
                    ("Any", bool(gold.intersection(ids))),
                ):
                    counts[m] += hit
                    totals[m] += w * hit
            scores.setdefault(method, {}).update(
                {
                    prefix + m: [round(100 * totals[m], 6), counts[m], len(cases)]
                    for m in counts
                }
            )
            sigs[method + "-" + prefix] = fingerprint(ranks)
            save(ROOT / (method + "-" + prefix + ".json"), ranks)
    return {
        "tokenizer": TOKENIZER,
        "panel": digest(HERE / "mini-v1.lock.json"),
        "scores": {"imprint": scores["imprint"]},
        "idf_only": scores["idf"],
        "rank_hashes": sigs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    path = ROOT / "tokenizer.json"
    if parser.parse_args().fetch and not path.exists():
        download(TOKENIZER, path.name, path, TOKENIZER["sha256"])
    offline()
    require(digest(path) == TOKENIZER["sha256"], "tokenizer drift")
    tok = Tokenizer.from_file(str(path))
    tok.no_padding()
    tok.enable_truncation(128)
    require(
        weight(8, 8, True) == 0
        and math.isclose(weight(8, 4, True), 0.5 * math.log(9 / 5)),
        "incorrect weights",
    )
    require(
        rank([1, 1], [Counter([1, 2]), Counter([1, 1]), Counter([3])], True) == [1, 0],
        "unexpected rank",
    )
    result = evaluate(tok)
    print(result)
    save(ROOT / "scores.json", result)
    require(result == read(LOCK), "score or ranking changed")
