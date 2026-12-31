"""Verify selected public examples against saved Reader inputs, outputs and grades."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / ".kokoro/benchmarks"
MINI = ROOT / "mini700"
HS = ROOT / "hsops"
ASSET = HERE / "leaderboard/references.js"

# Only these short spans of public benchmark histories may leave the local store.
EXAMPLES = {
    "e66b632c": (
        "long",
        [
            (32, "a personal best time of 27 minutes and 45 seconds."),
            (485, "shaved off about a minute and a half from my previous record!"),
            (491, "a personal best time of 26 minutes and 30 seconds?"),
        ],
        [
            (1, "原文", "a personal best time of 27 minutes and 45 seconds."),
            (
                3,
                "world",
                "User completed a charity 5K run with a personal best time of 26 minutes and 30 seconds.",
            ),
        ],
    ),
    "45dc21b6": (
        "long",
        [
            (
                131,
                "I've been loving Emma's recipes on her channel, I've already tried out two of them.",
            ),
            (
                426,
                "I've tried out 3 of Emma's recipes so far, and they're all amazing!",
            ),
        ],
        [
            (
                3,
                "world",
                "User is trying out new recipes and is looking for recommendations for vegan restaurants in Spain or Italy.",
            ),
            (
                3,
                "原文",
                "I've tried out 3 of Emma's recipes so far, and they're all amazing!",
            ),
            (5, "world", "User has previously tried two recipes from Emma's channel."),
        ],
    ),
    "4dfccbf8": (
        "long",
        [
            (
                47,
                "some great suggestions from my group member, Rachel, on how to improve my data analysis section.",
            ),
            (404, "I just started taking ukulele lessons with my friend Rachel today"),
            (406, "Rachel's been giving me some exercises to practice"),
        ],
        [
            (
                1,
                "world",
                "User's last meeting was on March 1st, where they received suggestions from their group member, Rachel, on improving the data analysis section.",
            ),
            (
                3,
                "world",
                "User started taking ukulele lessons with friend Rachel and is finding it fun.",
            ),
        ],
    ),
    "conv-26_q125": (
        "locomo",
        [(259, "Melanie: Oliver's hilarious! He hid his bone in my slipper once!")],
        [(2, "world", "Oliver, Melanie's pet, once hid his bone in her slipper.")],
    ),
}


def load(path):
    return json.loads(path.read_text())


def check(condition, key):
    if not condition:
        raise ValueError(key)


def run(folder, key):
    data = load(folder / "calls" / (key + ".json"))
    trial = data["attempts"][-1]
    check(trial["status"] == "ok", key)
    return trial["output"], len(data["attempts"])


def windows(ctx, ranking, rerank):
    # start_turn is zero-based inclusive, end_turn exclusive. The page uses
    # one-based inclusive source positions, as in its public history excerpts.
    order = "rerank_rank" if rerank else "embedding_rank"
    check(sorted(r["embedding_rank"] for r in ranking) == list(range(1, len(ranking) + 1)), order)
    check(len({r["chunk_index"] for r in ranking}) == len(ranking), "duplicate window")
    headers = re.findall(
        r"^Memory (\d+) \(chunk=(\d+), similarity=([0-9.-]+)(?:, rerank=([0-9.e+-]+))?\):", ctx, re.M
    )
    check(len(headers) == 15, "delivered windows")
    result = []
    for i, r in enumerate(ranking, 1):
        check(r[order] == i, "rank")
        if i <= 15:
            pos, chunk, sim, score = headers[i - 1]
            check(
                int(pos) == i
                and int(chunk) == r["chunk_index"]
                and sim == f"{r['similarity_score']:.6f}",
                "delivery",
            )
            check((float(score) if score else None) == r.get("rerank_score"), "score")
        result.append(
            [
                r["chunk_index"],
                r["start_turn"] + 1,
                r["end_turn"],
                r["embedding_rank"],
                r["similarity_score"],
                r.get("rerank_score"),
            ]
        )
    return result


def dense_case(suite, qid, query, spans, contexts, index):
    base = ROOT / "ablation700/qa" / suite
    audit = load(base / "audit.json")
    check((audit["n"], audit["invalid"], audit["method"]) == (140, 0, "dense15"), suite)

    def record(file):
        return next(v for v in load(base / file)["rows"] if v["id"] == qid)

    a, g = record("answers.json"), record("scores.json")
    (reader,) = a["keys"]
    (judge,) = g["keys"]
    output, n = run(base / "infer", reader)
    grade, _ = run(base / "judge", judge)
    prompt = load(base / "infer/raw" / reader / str(n) / "request.json")["params"]["input"][0]["text"]
    ctx = contexts[qid]
    check(
        query in prompt and ctx in prompt and hashlib.sha256(ctx.encode()).hexdigest() == a["context"],
        reader,
    )
    check(
        output["answer"] == a["answer"] and g["reader"] == reader and grade["correct"] == g["score"],
        judge,
    )
    data = index["rows"][qid]
    check(a["memory"] == data["cl100k"], qid)
    window_rows = windows(ctx, data["ranking"], False)
    count = index["histories"][data["history"]]["count"]
    check(len(window_rows) == min(count, 128), qid)
    evidence = []
    for i, block in enumerate(re.split(r"(?m)^Memory ", ctx)[1:], 1):
        for pos, text in spans:
            if suite == "locomo":
                text = text.removeprefix("Melanie: ")
            if text in block:
                chunk, lo, hi, *_ = window_rows[i - 1]
                check(lo <= pos <= hi, (qid, pos))
                evidence.append([f"Memory {i} · chunk {chunk} · #{pos}", text])
    check(evidence, qid)
    check(
        [int(t.split()[1]) for t, _ in evidence]
        == {"e66b632c": [1, 8, 15], "45dc21b6": [6, 7], "4dfccbf8": [8], "conv-26_q125": [1]}[qid],
        "dense evidence positions",
    )
    return dict(
        memory=a["memory"],
        evidence=evidence,
        answer=a["answer"],
        score=int(g["score"]),
        reader=reader,
        judge=judge,
        reason=grade.get("reason", ""),
        windows=window_rows,
        bank=count,
        reused=(base / "judge/reuse" / f"{judge}.json").exists(),
    )


def long_case(qid, row, spans, method, turns):
    folder = ROOT / "complete"
    lab = folder / "qa" / method
    data = folder / method / "long"
    check(load(lab / "audit.json")["n"] == 560, method)

    def lookup(kind):
        return next(
            x for x in load(lab / (kind + ".json"))["rows"] if x["id"] == qid and x["suite"] == "long"
        )

    a, g = lookup("answers"), lookup("scores")
    (reader,) = a["keys"]
    (judge,) = g["keys"]
    output, n = run(lab / "infer", reader)
    grade, _ = run(lab / "judge", judge)
    ctx = load(data / "context.json")[qid]
    text = load(lab / "infer/raw" / reader / str(n) / "request.json")["params"]["input"][0]["text"]
    check(
        row["query"] in text
        and ctx in text
        and hashlib.sha256(ctx.encode()).hexdigest() == a["context"],
        reader,
    )
    check(
        g["reader"] == reader and a["answer"] == output["answer"] and grade["correct"] == g["score"],
        judge,
    )
    result = dict(
        answer=a["answer"],
        memory=a["memory"],
        score=int(g["score"]),
        reason=grade["reason"],
        reader=reader,
        judge=judge,
        reused=(lab / "judge/reuse" / (judge + ".json")).exists(),
        evidence=[],
    )
    if method == "rawrag":
        receipt = load(data / "receipt.json")
        path = receipt["rows"][qid]["row"]
        rec = load(data / path)
        check(
            hashlib.sha256((data / path).read_bytes()).hexdigest() == receipt["rows"][qid]["sha256"], qid
        )
        result["bank"] = receipt["indices"][path.split("/")[0]]["count"]
        ranks = result["windows"] = windows(ctx, rec["record"]["ranking"], True)
        check(len(ranks) == min(result["bank"], 128), qid)
        for i, block in enumerate(re.split(r"(?m)^Memory ", ctx)[1:], 1):
            for pos, fragment in spans:
                if fragment in block:
                    ch, lo, hi, *_ = ranks[i - 1]
                    check(lo <= pos <= hi, (pos, i))
                    result["evidence"].append([f"Memory {i} · chunk {ch} · #{pos}", fragment])
    else:
        # Only the three public, allow-listed long histories. A write batch
        # groups messages by observation day and can split at the size cap.
        check(row["user"] == qid and qid in EXAMPLES, qid)
        store = data / hashlib.sha256(qid.encode()).hexdigest()[:24]
        batches = [load(f) for f in sorted(store.glob("*/stored.json"))]
        result["writes"] = [[d["date"], d["n"], len(d["texts"])] for d in batches]
        check(sum(d["n"] for d in batches) == len(turns), qid)
        ids = {}
        result["facts"] = []
        for j, d in enumerate(batches):
            for fact in d["texts"]:
                check("/Users/" not in fact and "Bearer " not in fact, qid)
                result["facts"].append(fact)
                ids[j, fact] = len(result["facts"])
        found = load(store / "search.json")[qid]
        order = sorted(range(len(found)), key=lambda i: found[i]["session"])
        check(
            [x[2:] for x in ctx.splitlines() if x.startswith("- ")] == [found[i]["text"] for i in order],
            qid,
        )
        result["hits"] = []
        for j, hit in enumerate(found):
            pos = order.index(j) + 1
            key = ids[hit["session"], hit["text"]]
            check(batches[hit["session"]]["date"] == hit["date"], qid)
            result["hits"].append([j + 1, hit["date"], hit["score"], pos, key])
            if j < 2:
                result["evidence"].append([f"M{key:03d} · 向量第 {j + 1} · 输入第 {pos}", hit["text"]])
    check(result["evidence"], qid)
    return result


def collect():
    answers = {(r["id"], r["arm"]): r for r in load(MINI / "answers.json")["rows"]}
    with (MINI / "judge-v1/ledger.csv").open() as f:
        ledger = {(r["qid"], r["method"]): r for r in csv.DictReader(f)}
    result = {}
    for suite in ("long", "locomo"):
        blind = load(MINI / suite / "blind.json")
        history = load(MINI / suite / "history.json")
        gold = load(MINI / suite / "gold.json")
        dense_root = ROOT / "ablation700/inputs" / suite
        dense_ctx = load(dense_root / "context.json")
        dense_index = load(dense_root / "receipt.json")
        for qid, (dataset, spans, blocks) in EXAMPLES.items():
            if dataset != suite:
                continue
            row = blind[qid]
            turns = history[row["user"]]
            check(row["query"] == row["retrieval"], qid)
            source = []
            for pos, text in spans:
                raw, _, time = turns[pos - 1]
                check(text in raw, qid)
                source.append([f"{time[:10]} · #{pos}", text])
            runs = {}
            result[qid] = dict(
                suite=suite,
                question=row["query"],
                turns=len(turns),
                date=row["meta"]["query_timestamp"][:10],
                source=source,
                gold=gold[qid]["answers"][0],
                runs=runs,
            )
            for method in ("none", "workspace", "upstream", "mem0", "rawrag"):
                extra = method in ("mem0", "rawrag")
                if extra and suite != "locomo":
                    runs[method] = long_case(qid, row, spans, method, turns)
                    continue
                if extra:
                    lab = HS / "qa140" / method
                    data = HS / ("mem0-140" if method == "mem0" else "rawrag140")
                    ctx = load(data / "context.json")[qid]
                    a = load(lab / "answers.json")["rows"][qid]
                    g = load(lab / "scores.json")["rows"][qid]
                    reader, judge = a["key"], g["key"]
                    check(g["reader"] == reader and not g["invalid"], reader)
                    output, n = run(lab / "infer", reader)
                    grade, _ = run(lab / "judge", judge)
                    request = load(lab / "infer/raw" / reader / str(n) / "request.json")["params"]
                else:
                    ctx = row[method]
                    a, g = answers[qid, method], ledger[qid, method]
                    reader, judge = g["reader"], g["judge"]
                    check(
                        a["keys"] == [reader] and int(g["memory"]) == a["memory"],
                        reader,
                    )
                    check(hashlib.sha256(ctx.encode()).hexdigest() == a["context"], reader)
                    output, n = run(MINI / "inference", reader)
                    grade, _ = run(MINI / "judge-v1", judge)
                    request = load(MINI / "inference/exchange" / reader / f"{n}.json")["request"]
                prompt = request["input"][0]["text"]
                check(ctx in prompt and row["query"] in prompt, reader)
                check(
                    output["answer"] == a["answer"] and int(g["score"]) == grade["correct"],
                    judge,
                )
                evidence = []
                detail = dict(reason=grade.get("reason", ""))
                if method == "workspace":
                    slots = json.loads(ctx.split("\n", 1)[1])["candidates"]
                    detail["slots"] = []
                    for slot, item in slots.items():
                        (pos,) = row["trace"]["trace"][slot]["ids"]
                        text = next(
                            (s for idx, s in spans if idx == pos),
                            item["text"].split("] ", 1)[1][:76],
                        )
                        check(text in item["text"], slot)
                        detail["slots"].append(
                            [
                                slot,
                                pos,
                                len(turns[pos - 1][0]),
                                len(item["text"].split("] ", 1)[1]),
                                row["trace"]["trace"][slot]["code_score"],
                            ]
                        )
                        evidence.append(
                            [
                                f"{slot} · #{pos} · {item['text'][1:11]} · {item['confidence']}",
                                text,
                            ]
                        )
                elif method == "upstream":
                    parts = ctx.split("## Memory ")
                    for i, kind, text in blocks:
                        check(
                            parts[i].startswith(str(i) + "\n") and text in parts[i],
                            reader,
                        )
                        evidence.append([f"Memory {i} · {kind}", text])
                    result[qid]["blocks"] = len(parts) - 1
                    detail["lengths"] = [len(x) for x in parts[1:]]
                elif method == "mem0":
                    store = data / row["user"]
                    facts = [t for f in store.glob("*/stored.json") for t in load(f)["texts"]]
                    hits = load(store / "search.json")[qid]["hits"]
                    first = hits[0]["memory"]
                    check(
                        len(facts) == 137 and len(hits) == 12 and first in facts and first in ctx,
                        method,
                    )
                    check(ctx.splitlines()[6].endswith(first), method)
                    evidence.append(["相似度第 1 · 按日期展示第 5", first])
                    docs = [load(p) for p in sorted(store.glob("*/stored.json"))]
                    detail["writes"] = [[x["date"][:10], x["n"], len(x["texts"])] for x in docs]
                    check(len(docs) == 19 and sum(x["n"] for x in docs) == len(turns), qid)
                    # These are the model's derived facts for this public bank only.
                    check(row["user"] == "conv-26" and len(set(facts)) == 137, qid)
                    detail["facts"] = [text for doc in docs for text in doc["texts"]]
                    detail["hits"] = []
                    for i, h in enumerate(hits, 1):
                        check(h["memory"] in facts, i)
                        (pos,) = [
                            j
                            for j, line in enumerate(ctx.splitlines()[2:], 1)
                            if line.endswith(h["memory"])
                        ]
                        detail["hits"].append(
                            [
                                i,
                                h["created_at"][:10],
                                h["score"],
                                pos,
                                detail["facts"].index(h["memory"]) + 1,
                            ]
                        )
                    check(sorted(h[3] for h in detail["hits"]) == list(range(1, 13)), qid)
                    check(detail["hits"][0][3] == 5, qid)
                    check(all("/Users/" not in text and "Bearer " not in text for text in facts), qid)
                elif method == "rawrag":
                    check(
                        ctx.count("Memory ") == 15 and ctx.startswith("Memory 1 (chunk=53,"),
                        method,
                    )
                    line = next(line for line in ctx.splitlines() if "slipper" in line)
                    check(line in ctx.split("Memory 2 (")[0], method)
                    evidence.append(["Memory 1 · chunk 53", line.strip()])
                    key = hashlib.sha256(json.dumps(qid).encode()).hexdigest()
                    rec = load(data / "rows" / (key + ".json"))["record"]
                    check(rec["qid"] == qid and rec["user"] == row["user"], key)
                    detail["windows"] = windows(ctx, rec["ranking"], True)
                    check(detail["windows"][1][0] == 19 and detail["windows"][1][3] == 19, qid)
                    detail["bank"] = load(data / "spec.json")["windows"][row["user"]]
                    check(len(detail["windows"]) == min(detail["bank"], 128), key)
                else:
                    check(not ctx and not a["memory"], method)
                runs[method] = dict(
                    memory=a["memory"],
                    evidence=evidence,
                    answer=a["answer"],
                    score=int(g["score"]),
                    reader=reader,
                    judge=judge,
                    **detail,
                )
            runs["dense15"] = dense_case(suite, qid, row["query"], spans, dense_ctx, dense_index)
            check(
                sorted((r[:5] for r in runs["rawrag"]["windows"]))
                == sorted((r[:5] for r in runs["dense15"]["windows"])),
                "shared candidate pool",
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    catalog = json.loads(ASSET.read_text().removeprefix("const CITATIONS = ").removesuffix(";\n"))
    cases = collect()
    if args.write:
        # Preserve unrelated assets, including the separately sealed native trace.
        src = ASSET.read_text()
        prefix, marker, suffix = src.partition('"readerCases": ')
        check(marker and src.count(marker) == 1, "readerCases field")
        _, stop = json.JSONDecoder().raw_decode(suffix)
        block = json.dumps(cases, ensure_ascii=False, separators=(",", ":"))
        rendered = prefix + marker + block + suffix[stop:]
        catalog["readerCases"] = cases
        check(json.loads(rendered[18:-2]) == catalog, "case export")
        ASSET.write_text(rendered)
    check(catalog["readerCases"] == cases, "case drift")
    print(sum(len(c["runs"]) for c in cases.values()), "verified Reader examples")
