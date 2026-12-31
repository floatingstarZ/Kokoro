"""Read-only LongMemEval source coverage and a paired lexical retrieval probe."""

from collections import Counter
from hashlib import sha256
import json
from math import log1p
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
B = HERE.parent / ".kokoro/benchmarks"
PLAN = "2ca13b21de7dece731027e7b7d336c58671cab0f0f062b01a4752841fea86d67"


def read(path):
    return json.loads(path.read_bytes())


def words(text):
    return re.findall("[a-z0-9]+", text.lower())


def probe(query, history, paired):
    docs = []
    for i, (text, role, ts) in enumerate(history):
        if paired and role == "assistant" and i:
            prev, speaker, date = history[i - 1]
            if speaker == "user" and date[:10] == ts[:10]:
                text = prev + " " + text
        docs.append(Counter(words(text)))
    size = [sum(c.values()) for c in docs]
    avg = sum(size) / len(docs)
    scores = [0.0] * len(docs)
    for token in sorted(set(words(query))):
        df = sum(token in c for c in docs)
        idf = log1p((len(docs) - df + 0.5) / (df + 0.5))
        for i, c in enumerate(docs):
            tf = c[token]
            if tf:
                scores[i] += idf * 2.2 * tf / (tf + 1.2 * (0.25 + 0.75 * size[i] / avg))
    return [i + 1 for i in sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:3]], sum(size)


def covered(ranks):
    return {i for rec in ranks for i in range(rec["start_turn"] + 1, rec["end_turn"] + 1)}


def mem0_path(k, turns, targets, query):
    folder = B / "complete/mem0/long" / sha256(k.encode()).hexdigest()[:24]
    assert read(folder / "source.json") == turns
    hits = read(folder / "search.json")[k]
    units = [read(p) for p in sorted(folder.glob("*/stored.json"))]
    assert sum(x["n"] for x in units) == len(turns)
    assert all(h["text"] in units[h["session"]]["texts"] for h in hits)
    batches = [i for i, x in enumerate(units) for _ in range(x["n"])]
    assert all(units[b]["date"] == t[2][:10] for b, t in zip(batches, turns, strict=True))
    # Only use retrieved batch IDs to reopen raw turns. No gold, answers or question type.
    active = {h["session"] for h in hits}
    pos = [i for i, b in enumerate(batches, 1) if b in active]
    selected, _ = probe(query, [turns[i - 1] for i in pos], False)
    chosen = [pos[i - 1] for i in selected]
    return dict(
        batches=len(active),
        total=len(units),
        opened=len(pos),
        turns=len(turns),
        linked=sorted(targets.intersection(pos)),
        top=chosen,
    )


def diagnose(blind, hist, ids):
    assert sha256((HERE / "METHOD_FAILURE_PLAN.md").read_bytes()).hexdigest() == PLAN
    original = B / "data/2026-12/longmemeval-s/longmemeval_s_cleaned.json"
    ds = {r["question_id"]: r for r in read(original) if r["question_id"] in blind}
    assert len(ds) == len(ids) == 140
    raw = B / "complete/rawrag/long"
    receipts = read(raw / "receipt.json")["rows"]
    dense = read(B / "ablation700/inputs/long/receipt.json")["rows"]
    result = {}
    for k in ids:
        q = blind[k]
        turns = hist[q["user"]]
        parts = [t for session in ds[k]["haystack_sessions"] for t in session]
        assert all(
            r["content"].strip() == t.strip() and r["role"] == role
            for r, (t, role, _) in zip(parts, turns, strict=True)
        )
        assert ds[k]["question"].strip() == q["query"].strip()
        targets = {i for i, t in enumerate(parts, 1) if t.get("has_answer")}
        assert bool(targets) == (not k.endswith("_abs"))
        if not targets:
            continue
        ws = {i for item in q["trace"]["trace"].values() for i in item["ids"]}
        assert len(ws) <= 3 and min(ws) >= 1 and max(ws) <= len(parts)
        ref = receipts[k]
        payload = (raw / ref["row"]).read_bytes()
        assert sha256(payload).hexdigest() == ref["sha256"]
        ranking = json.loads(payload)["record"]["ranking"]
        initial = dense[k]["ranking"]
        assert dense[k]["top15"] == [r["chunk_index"] for r in initial[:15]]
        for a, b in zip(sorted(ranking, key=lambda v: v["embedding_rank"]), initial, strict=True):
            assert all(a[key] == value for key, value in b.items())
        pools = [ws, covered(initial), covered(initial[:15]), covered(ranking[:15])]
        row = dict(target=sorted(targets), hits=[sorted(p & targets) for p in pools])
        if q["group"] in ("single-session-assistant", "single-session-user"):
            row["trial"] = [probe(q["query"], turns, merge) for merge in (False, True)]
            row["mem0"] = mem0_path(k, turns, targets, q["query"])
        result[k] = row
    assert len(result) == 132
    return result


if __name__ == "__main__":
    s = B / "mini700/long"
    cases = read(s / "blind.json")
    out = diagnose(cases, read(s / "history.json"), list(cases))
    print("verified", len(out))
    for group in ("single-session-assistant", "single-session-user"):
        rows = {k: r for k, r in out.items() if cases[k]["group"] == group}
        hits = [
            {k for k, r in rows.items() if set(r["target"]) <= set(r["trial"][j][0])} for j in (0, 1)
        ]
        print(
            group, len(rows), list(map(len, hits)), sorted(hits[1] - hits[0]), sorted(hits[0] - hits[1])
        )
