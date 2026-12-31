"""Replay the admitted retrieval components on both complete December retrieval panels."""

import argparse
from collections import defaultdict
from time import monotonic

from admissions import gate
from check import HERE, digest, read, require, rows
from comparison import validate
from components import NAMES, manifest_for, run_group
from lab_methods import Encoder
from lab_sources import BASE, DSH, KIN, offline, save, source
from mini import fingerprint
from recent import covers, history


def inputs():
    d = source(DSH)
    docs = [r["text"] for r in rows(d / "data/corpus.jsonl")]
    yield DSH, docs, list(rows(d / "data/queries.jsonl"))
    d = source(KIN)
    messages = list(rows(d / "en/messages.jsonl"))
    groups = defaultdict(list)
    for q in rows(d / "en/questions.jsonl"):
        if not q["abstain"]:
            current = history(messages, q)
            groups[tuple(r["id"] for r in current)].append(q)
    lookup = {m["id"]: m["text"] for m in messages}
    for ids, group in groups.items():
        yield KIN, [lookup[i] for i in ids], group


def pipeline():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("name")
    args = cli.parse_args()
    offline()
    require(args.name.isalnum(), "bad run name")
    root = BASE / "board" / args.name
    require(root.resolve() == root, "unsafe path")
    manifest = manifest_for(gate())
    manifest["extension"] = {
        n: digest(HERE / n) for n in ("recent.py", "extend_board.py")
    }
    path = root / "config.json"
    if path.exists():
        require(read(path) == manifest, "code drift, use another name")
    else:
        save(path, manifest)
    enc, ranker = Encoder(), Encoder("rerank")
    scores = {KIN: {}, DSH: {}}
    for suite, docs, group in inputs():
        tag = fingerprint([suite, docs, [q["id"] for q in group], manifest])
        path = root / (tag + ".json")
        start = monotonic()
        if not path.exists():
            data = run_group(
                [(q["id"], None, None, q["question"], docs, None) for q in group],
                enc,
                ranker,
            )
            require(not any("error" in r for r in data["rows"]), "incomplete run")
            tmp = path.with_suffix(".tmp")
            save(tmp, {"digest": fingerprint(data["rows"]), "rows": data["rows"]})
            tmp.replace(path)
        data = read(path)
        require(fingerprint(data["rows"]) == data["digest"], "corrupted run")
        for q, r in zip(group, data["rows"], strict=True):
            require(
                q["id"] == r["key"]
                and "error" not in r
                and r["key"] not in scores[suite],
                "key mismatch",
            )
            validate(r, len(docs))
            if suite == DSH:
                r["hits"] = {
                    m: int(covers(q, [docs[i] for i in r["rank"][m]])) for m in NAMES
                }
            scores[suite][r["key"]] = r
        print(suite, len(docs), len(group), round(monotonic() - start, 2), flush=True)
    require(len(scores[DSH]) == 37 and len(scores[KIN]) == 74, "coverage")
    result = {"source": fingerprint(manifest), "scores": scores}
    save(root / "results.json", result)
    print(fingerprint(result))


if __name__ == "__main__":
    pipeline()
