"""Negative controls independent of any successful model result."""

import json
from collections import Counter

from blind import ROOT, grade, unique
from check import read, require
from comparison import NAMES, validate
from lab_methods import Encoder
from lab_sources import offline


def reject(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ValueError:
        return
    raise AssertionError("invalid record accepted")


def main():
    offline()
    enc = Encoder()
    for text in ("a short query", "test " * 800):
        tokens = enc.tok.encode(text)
        require(all(tokens.attention_mask) and len(tokens.ids) <= 256, "padding")
        vector = enc.vector(text)
        require(abs(float(vector @ vector) - 1) < 1e-4, "embedding norm")
    require(len(enc.tok.encode("hello").ids) < 128, "unexpected pad")
    r = {
        "rank": {key: [0, 1, 2, 3, 4] for key in NAMES},
        "dense": list(range(10)),
        "sparse": list(range(10)),
        "skip": True,
        "calls": 10,
    }
    validate(r, 10)
    reject(validate, dict(r, skip=False), 10)
    reject(validate, dict(r, rank={}), 10)
    for ids in ([0] * 5, list(range(6)), [10], [-1]):
        reject(validate, dict(r, rank={**r["rank"], NAMES[0]: ids}), 10)
    reject(json.loads, '{"a":1,"a":2}', object_pairs_hook=unique)
    public = read(ROOT / "public/inputs.json")
    private = read(ROOT / "judge/key.json")
    empty = read(ROOT / "public/template.json")
    require(
        Counter(private.keys()) == Counter(public["questions"].keys()), "ID mismatch"
    )
    for turns in public["histories"].values():
        for t in turns:
            for row in t.get("turns", [t]):
                require(
                    set(row)
                    <= {"role", "content", "timestamp", "scope", "actor", "source"},
                    "label field",
                )
    reject(grade, public, private, dict(empty, sample="wrong"))
    reject(grade, public, private, dict(empty, outputs={}))
    require(
        sum(d["failed"] for d in grade(public, private, empty).values()) == 184,
        "null handling",
    )
    print(
        "OK: short and long embeddings, invalid ranking, sample drift, labels and missing outputs"
    )


if __name__ == "__main__":
    main()
