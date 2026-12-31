"""Verify inputs directly from original prompts and export pooled and paired estimates."""

import csv, sys, statistics, itertools
import numpy as np
from locomo140 import (
    m,
    LAB,
    ROOT,
    OUT,
    HERE,
    METHODS,
    read,
    digest,
    fixed,
    panel,
    contexts,
    sha,
    sealed,
    verify_frames,
)

NOTES = HERE.parent / "research/memory/Notes"


def audit_mem0():
    root = ROOT / "mem0-140"
    ctx = contexts("mem0")
    c, rows = panel()
    stored = total = usage = turns = 0
    all_hits = []
    coverage = []
    full = 0
    history = read(OUT / "locomo/history.json")
    inputs = {}
    for uid, h in history.items():
        base = root / uid
        verified = set()
        for i, (when, items) in enumerate(itertools.groupby(h, key=lambda x: x[2])):
            d = base / f"{i:02d}"
            rec = read(d / "result.json")
            assert rec["status"] == "ok" and rec["meta"]["model"] == m.READER
            messages = read(d / "messages.json")
            frames = d / "raw" / "add" / str(rec["attempt"])
            assert rec["raw"] == m.wire.hashes(frames)
            req = read(frames / "request.json")["params"]
            contents = "\n\n".join(x["content"] for x in messages)
            assert req["input"][0]["text"] == contents and req["model"] == m.READER
            assert "## Observation Date\n" + when[:10] in contents
            for line, role, stamp in items:
                assert line in messages[1]["content"], (uid, i)
                turns += 1
            import json

            reply = read(frames / "response.json")["params"]
            assert (
                reply["threadId"] == req["threadId"]
                and json.loads(reply["item"]["text"]) == rec["output"]
            )
            writes = read(d / "stored.json")
            assert writes["date"] == when
            assert set(writes["texts"]) <= {v["text"] for v in rec["output"]["memory"]}
            inputs[f"{uid}:{i}"] = [digest(messages), digest(rec), digest(writes)]
            verified.update((s, when[:10]) for s in writes["texts"])
            stored += len(writes["texts"])
            total += 1
            usage += rec["usage"]["totalTokens"]
        hits = read(base / "search.json")
        inputs[uid] = digest(hits)
        assert set(hits) == {k for k, x in rows.items() if x["user"] == uid}
        for k, x in hits.items():
            pairs = [(r["memory"], r["created_at"][:10]) for r in x["hits"]]
            assert len(pairs) <= 200 and set(pairs) <= verified
            assert all(txt in ctx[k] for txt, _ in pairs)
            all_hits.append(len(pairs))
            coverage.append(len(set(pairs)) / len(verified))
            full += int(set(pairs) == verified)
    assert total == 272 and len(all_hits) == 140
    return dict(
        ingestion=total,
        turns=turns,
        memories=stored,
        writeTokens=usage,
        meanHits=round(statistics.mean(all_hits), 2),
        meanPercent=round(100 * statistics.mean(coverage), 2),
        full=full,
        evidence=digest(inputs),
    )


def controls():
    base = OUT / "judge-v1"
    answer = {
        (x["id"], x["arm"]): x for x in m.answers()["rows"] if x["suite"] == "locomo"
    }
    scores = read(base / "scores.json")
    assert scores["digest"] == digest(scores["rows"])
    score = {(x["id"], x["arm"]): x for x in scores["rows"] if x["suite"] == "locomo"}
    records = []
    with (base / "ledger.csv").open() as f:
        for r in csv.DictReader(f):
            if r["suite"] != "locomo":
                continue
            key = r["qid"], r["method"]
            x = score[key]
            y = answer[key]
            assert (
                x["reader"] == r["reader"] == y["keys"][0]
                and r["judge"] == x["keys"][0]
            )
            assert float(r["score"]) == x["score"] and int(r["memory"]) == y["memory"]
            records.append(
                {
                    k: (
                        int(v)
                        if k in ("memory", "score", "invalid", "input", "output")
                        else float(v)
                        if k == "seconds"
                        else v
                    )
                    for k, v in r.items()
                }
            )
    assert len(records) == 420
    return records


def additional(method):
    c, rows = panel()
    labels = read(OUT / "locomo/gold.json")
    assert digest(labels) == c["gold"]
    ctx = contexts(method)
    base = LAB / method
    ans = sealed(base / "answers.json")
    scored = sealed(base / "scores.json")
    assert ans.keys() == scored.keys() == rows.keys()
    ds = m.a.get_dataset("locomo")

    def receipt(stage, k, prompt):
        folder = base / stage
        obj = read(folder / "calls" / (k + ".json"))
        attempts = obj["attempts"]
        spec = obj["spec"]
        assert (
            digest(attempts) == obj["digest"]
            and digest(spec) == k
            and spec["input"] == sha(prompt.encode())
        )
        assert spec["model"] == (m.READER if stage == "infer" else m.JUDGE)
        assert (
            spec["profile"] == digest(m.profile("C"))
            and spec["amb"] == m.a.upstream.SHA
        )
        for i, z in enumerate(attempts, 1):
            verify_frames(folder / "raw" / k / str(i), z, spec)
        assert all(z["status"] == "failed" for z in attempts[:-1])
        return attempts[-1]

    data = []
    for k, row in rows.items():
        g = labels[k]
        q = row["query"]
        r = ans[k]
        j = scored[k]
        text = ds.build_rag_prompt(
            q,
            ctx[k],
            ds.task_type,
            c["split"],
            None,
            dict(g["meta"], _raw_response=None),
        )
        call = receipt("infer", r["key"], text)
        a = call.get("output", {}).get("answer")
        assert (
            a == r["answer"]
            and r["memory"] == m.a.count_tokens(ctx[k])
            and j["reader"] == r["key"]
        )
        valid = bool(a)
        if valid and ctx[k]:
            judgment = receipt(
                "judge", j["key"], ds.build_judge_prompt(q, g["answers"], a)
            )
            valid = judgment["status"] == "ok"
            score = int(judgment.get("output", {}).get("correct", False))
        else:
            assert not j["key"]
            score = 0
        assert score == j["score"] and j["invalid"] == (not valid)
        usage = call.get("usage", {})
        data.append(
            dict(
                suite="locomo",
                qid=k,
                user=row["user"],
                group=row["group"],
                method=method,
                score=score,
                invalid=int(not valid),
                memory=r["memory"],
                seconds=call.get("seconds", call["wall"]),
                reader=r["key"],
                judge=j["key"],
                input=usage.get("inputTokens", 0),
                output=usage.get("outputTokens", 0),
            )
        )
    return data


def summarize(data):
    c, rows = panel()
    grouped = {}
    for r in data:
        assert (
            r["user"] == rows[r["qid"]]["user"]
            and r["group"] == rows[r["qid"]]["group"]
        )
        group = grouped.setdefault(r["method"], {})
        assert r["qid"] not in group
        group[r["qid"]] = r
    result = {}
    for method, d in grouped.items():
        assert set(d) == set(rows)
        keys = sorted(rows)
        delta = np.array(
            [d[k]["score"] - grouped["workspace"][k]["score"] for k in keys]
        )
        users = sorted(set(x["user"] for x in rows.values()))
        n = len(users)
        useridx = np.array([users.index(rows[k]["user"]) for k in keys])
        weights = np.bincount(useridx, weights=delta)
        sizes = np.bincount(useridx)
        draw = np.random.default_rng(140).integers(0, n, size=(10000, n))
        ci = np.percentile(
            100 * weights[draw].sum(axis=1) / sizes[draw].sum(axis=1), [2.5, 97.5]
        )
        byType = {
            g: sum(x["score"] for x in d.values() if x["group"] == g)
            for g in c["quota"]
        }
        good = sum(byType.values())
        result[method] = dict(
            n=len(d),
            good=good,
            accuracy=round(good * 100 / len(d), 2),
            groups=byType,
            pp=round(float(delta.mean()) * 100, 2),
            up=int((delta > 0).sum()),
            down=int((delta < 0).sum()),
            ci=ci.round(2).tolist(),
            invalid=sum(x["invalid"] for x in d.values()),
            memory=round(statistics.mean(x["memory"] for x in d.values()), 1),
            p50=round(statistics.median(x["seconds"] for x in d.values()), 2),
            readerTokens=sum(x["input"] + x["output"] for x in d.values()),
        )
    return result


def cost(method, stage):
    folder = LAB / method / stage
    refs = read(folder / "manifest.json")["links"]
    unique = {x for x in refs.values() if x}
    n = 0
    tokens = 0
    reused = 0
    retry = 0
    for key in sorted(unique):
        path = folder / "calls" / (key + ".json")
        cache = folder / "reuse" / (key + ".json")
        receipt = read(path)
        if cache.exists():
            source = read(cache)
            assert sha(path.read_bytes()) == source["sha"]
            assert (
                path.read_bytes()
                == (OUT.parent / source["source"] / "calls" / path.name).read_bytes()
            )
            reused += 1
            continue
        n += 1
        retry += len(receipt["attempts"]) - 1
        tokens += sum(
            a.get("usage", {}).get("totalTokens", 0) for a in receipt["attempts"]
        )
    return dict(
        refs=len(refs),
        unique=len(unique),
        reused=reused,
        requests=n,
        retries=retry,
        tokens=tokens,
    )


def main():
    records = controls()
    if "--controls" in sys.argv:
        print(summarize(records))
        return
    for a in METHODS:
        records.extend(additional(a))
    assert len(records) == 700
    meta = audit_mem0()
    raw = read(ROOT / "rawrag140/receipt.json")
    assert raw["context"] == sha((ROOT / "rawrag140/context.json").read_bytes())
    metaR = dict(
        candidates=sum(x["candidates"] for x in raw["rows"].values()),
        receipt=digest(raw),
    )
    c, _ = panel()
    final = dict(
        methods=summarize(records),
        groups=c["quota"],
        ledger=digest(records),
        panel=c["blind"],
        mem0=meta,
        rawrag=metaR,
        cost={
            method: {stage: cost(method, stage) for stage in ["infer", "judge"]}
            for method in METHODS
        },
    )
    fixed(LAB / "report.json", final)
    with (NOTES / "LoCoMo140.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, list(records[0]))
        w.writeheader()
        w.writerows(records)
    print(final)


if __name__ == "__main__":
    main()
