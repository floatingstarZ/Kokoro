"""Independent read-only score and rank audit. --export writes only local board derivatives."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean, median, quantiles

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / ".kokoro/benchmarks/hs-native900"
NOTES = ROOT / "research/memory/Notes"
BOARD = ROOT / "benchmarks/leaderboard/board.js"
CORE = ("long", "locomo", "replay", "beam", "life")


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check():
    summary = load(D / "result/summary.json")
    lock = ROOT / "benchmarks/expansion/mini900.lock.json"
    assert sha(lock) == summary["panel"]
    scores = load(D / "qa/scores.json")
    answers = load(D / "qa/answers.json")
    assert scores["panel"] == answers["panel"] == summary["panel"]
    for name in ("scores", "answers"):
        assert sha(D / f"qa/{name}.json") == summary[name]
    native = rows(D / "result/ledger.csv")
    original = {(r["suite"], r["qid"]): r for r in rows(NOTES / "Mini700-five.csv")
                if r["method"] == "upstream"}
    assert len(original) == 700
    persona = load(D.parent / "mini700/replay/gold.json")
    key = lambda r: (r["suite"], r["id"])
    graded = {key(r): r for r in scores["rows"]}
    replies = {key(r): r for r in answers["rows"]}
    assert len(graded) == len(replies) == len(native) == len(set((r["suite"], r["qid"]) for r in native)) == 900
    assert set(graded) == set(replies)
    assert Counter(s for s, _ in graded) == {**dict.fromkeys(CORE, 140), "meme": 144, "mab": 56}
    values, tokens = defaultdict(list), defaultdict(list)
    pair = Counter()
    attempts = set()
    for r in native:
        s, q = k = r["suite"], r["qid"]
        g, a = graded[k], replies[k]
        assert not g.get("invalid") and not a.get("invalid") and r["invalid"] == "0"
        assert g["reader"] == r["reader"] == a["keys"][0]
        assert g["context"] == a["context"] == r["context"]
        assert int(r["memory_tokens"]) == g["memory"] == a["memory"]
        folder = D / "banks" / r["bank"] / f"view-{int(r['view']):03}"
        trace = folder / "recall" / (q + ".json")
        assert sha(trace) == r["recall_sha"]
        tr = load(trace)["data"]["trace"]
        seen = {x["node_id"] for x in tr["reranked"]}
        joint = 0
        for x in tr["rrf_merged"]:
            rank = x["source_ranks"]
            if rank.get("semantic_rank") == rank.get("bm25_rank") == 1:
                joint += 1
                assert joint == 1
                if s == "locomo":
                    pair["correct", x["node_id"] not in seen] += int(float(r["score"]))
                pair[s, "both"] += 1
                if x["node_id"] not in seen:
                    pair[s, "cut"] += 1
                    if q == "conv-49_q9":
                        assert x["final_rrf_rank"] == 23 and "Jasper" in x["text"]
                        assert len(seen) == 16 and len(tr["rrf_merged"]) == 119
                        assert "Jasper" not in load(D / f"qa/contexts/locomo/{q}.json")["text"]
                        pair[s, "jasper"] += 1
        if s not in CORE:
            continue
        assert k in original and float(r["replay"]) == float(original[k]["score"])
        if s == "replay":
            score = int(a["answer"] == persona[q]["answers"][-1])
        else:
            points = []
            for jid in g["keys"]:
                attempts.add(jid)
                receipt = load(D / f"qa/judge/calls/{jid}.json")["attempts"][-1]
                assert receipt["status"] == "ok"
                points.append(receipt["output"]["score" if s == "beam" else "correct"])
            score = fmean(points)
        assert abs(g["score"] - score) < 1e-9 and abs(float(r["score"]) - score) < 1e-9, k
        values[s].append(score)
        tokens[s].append(g["memory"])
    assert len(attempts) == 763 and pair["locomo", "jasper"] == 1
    meme, mab = defaultdict(list), defaultdict(list)
    for r in rows(D / "result/meme-items.csv"):
        if r["phase"] == "after":
            value = r["official_score"] == "True"
            assert value == graded["meme", r["qid"]]["score"]
            meme[r["task"]].append(value)
    assert len(meme) == 6 and sum(map(len, meme.values())) == 84
    for r in rows(D / "result/mab-items.csv"):
        source = "icl" if r["source"].startswith("icl_") else r["source"]
        assert abs(float(r["value"]) - graded["mab", r["qid"]]["score"]) < 1e-9
        mab[r["ability"], source].append(float(r["value"]))
    assert sum(map(len, mab.values())) == 56 and len({a for a, _ in mab}) == 4
    cells = {s: fmean(values[s]) * 100 for s in CORE}
    index = fmean(cells.values())
    cells["meme"] = fmean(map(fmean, meme.values())) * 100
    cells["mab"] = 25 * sum(fmean(fmean(v) for (a, _), v in mab.items() if a == ability)
                            for ability in sorted({a for a, _ in mab}))
    for value, ref in [(index, summary["core"]["macro"]), (cells["meme"], summary["meme"]["macro"]),
                       (cells["mab"], summary["mab"]["macro"])]:
        assert abs(value - 100 * ref) < 1e-9
    timings = [float(r["seconds"]) for r in rows(D / "qa/infer/ledger.csv") if r["suite"] in CORE]
    assert len(timings) == 700
    cost = Counter()
    for r in rows(D / "result/costs.csv"):
        cost[r["stage"]] += int(r["total"])
    assert sum(cost.values()) == 93175058
    both = {s: [pair[s, "cut"], pair[s, "both"]] for s in (*CORE, "meme", "mab")}
    assert both["locomo"] == [30, 54] and [pair["correct", p] for p in (True, False)] == [2, 18]
    assert [sum(v[i] for v in both.values()) for i in (0, 1)] == [44, 310]
    return dict(cells=cells, index=index, byMemory={s: fmean(tokens[s]) for s in CORE},
                memory=fmean(sum(tokens.values(), [])), p50=median(timings),
                p95=quantiles(timings, n=100, method="inclusive")[94], cost=cost,
                both=both, ledger=sha(D / "result/ledger.csv"), scores=summary["scores"])


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    report = check()
    print(report)
    prefix = "const native900 = "
    js = BOARD.read_text()
    line = prefix + json.dumps(report, sort_keys=True, separators=(",", ":")) + ";"
    target = NOTES / "HindsightNative900.csv"
    if args.export:
        target.write_bytes((D / "result/ledger.csv").read_bytes())
        current = next((x for x in js.splitlines() if x.startswith(prefix)), None)
        anchor = "const formalMethods = ["
        assert js.count(anchor) == 1
        js = js.replace(current, line) if current else js.replace(anchor, line + "\n" + anchor)
        BOARD.write_text(js)
    assert sha(target) == report["ledger"] and js.splitlines().count(line) == 1
