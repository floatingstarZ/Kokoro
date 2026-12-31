"""Independent item-level reconstruction from sealed raw frames. No benchmark publication."""

# ruff: noqa: E402
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
import math
import os
from pathlib import Path
from statistics import fmean, median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hs900_common import (
    B,
    CORE,
    D,
    HERE,
    LOCK,
    TOTAL,
    read,
    save,
    digest,
    filehash,
    owner,
    stamp,
)
from hs900_audit import csv_out
from benchmarks.expansion.mab import data as md, scoring as bs
from benchmarks.expansion.meme import sources as meme
from benchmarks.expansion.meme.overlap_long import compare, signature
from bad_cases import past_cutoff

QA = D / "qa"
OUT = D / "result"


def avg(seq):
    values = list(seq)
    return fmean(values) if values else None


def percentile(values, q):
    vals = sorted(values)
    return vals[math.ceil(q * len(vals)) - 1] if vals else None


def csv_in(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def sealed(path):
    obj = read(path)
    assert digest(obj["rows"]) == obj["digest"]
    return obj["rows"]


def payments(rows):
    seconds = [float(r["seconds"]) for r in rows if r["seconds"]]
    inp = sum(int(r["input"] or 0) for r in rows)
    cache = sum(int(r["cached"] or 0) for r in rows)
    output = sum(int(r["output"] or 0) for r in rows)
    assert inp >= cache
    return dict(
        calls=len(rows),
        failed=sum(r["status"] != "ok" for r in rows),
        missing_usage=sum(not r["input"] for r in rows),
        input=inp,
        cached=cache,
        ordinary=inp - cache,
        output=output,
        reasoning=sum(int(r["reasoning"] or 0) for r in rows),
        total=inp + output,
        seconds=sum(seconds),
        p50=median(seconds) if seconds else None,
        p95=percentile(seconds, 0.95),
    )


def costs(prices=None):
    ledgers = {
        "retain": D / "audit/native/http.csv",
        "infer": QA / "infer/ledger.csv",
        "judge": QA / "judge/ledger.csv",
    }
    breakdown = {}
    table = []
    for stage, f in ledgers.items():
        entries = csv_in(f)
        if stage == "retain":
            assert filehash(f) == read(D / "audit/native/http.json")["ledger"]
        model = "gpt-6.1-sol" if stage == "judge" else "gpt-6-luna"
        breakdown[stage] = payments(entries)
        for s in [*TOTAL, "initialize"]:
            subset = [r for r in entries if r["suite"] == s]
            if not subset:
                continue
            rec = dict(stage=stage, model=model, suite=s, **payments(subset))
            if prices:
                unit = prices[model]
                assert all(
                    isinstance(unit[k], (int, float)) and unit[k] >= 0
                    for k in ("ordinary", "cached", "output")
                )
                rec["estimated"] = (
                    sum(unit[k] * rec[k] for k in ("ordinary", "cached", "output"))
                    / 1e6
                )
            table.append(rec)
    if prices:
        print(
            "Estimate at supplied per-million rates, excluding missing usage",
            sum(x["estimated"] for x in table),
        )
    else:
        csv_out(OUT / "costs.csv", table)
    return breakdown


def check_call(stage, key):
    folder = QA / stage
    rec = read(folder / "calls" / (key + ".json"))
    assert digest(rec["spec"]) == key and digest(rec["attempts"]) == rec["digest"]
    attempt = rec["attempts"][-1]
    if attempt["status"] != "ok":
        return None
    a = folder / "raw" / key / str(len(rec["attempts"]))
    raw = a / "response.json"
    assert (
        filehash(raw) == attempt["frames"]["response"]
        and filehash(a / "request.json") == attempt["frames"]["request"]
    )
    output = json.loads(read(raw)["params"]["item"]["text"])
    assert output == attempt["output"]
    spec = rec["spec"]
    assert spec["stage"] == stage
    return output


def extract():
    inferred = sealed(QA / "answers.json")
    scored = sealed(QA / "scores.json")
    assert (
        Counter(r["suite"] for r in inferred)
        == Counter(r["suite"] for r in scored)
        == TOTAL
    )
    answers = {(r["suite"], r["id"]): r for r in inferred}
    scores = {(r["suite"], r["id"]): r for r in scored}
    assert len(answers) == 900 and set(answers) == set(scores)
    replies = {}
    for (s, k), r in answers.items():
        (key,) = r["keys"]
        result = check_call("infer", key)
        if result is not None:
            answer = result.get("answer")
            if "choice" in result:
                answer = result["choice"].strip().lower().strip("(). ")
            assert answer == r["answer"]
        else:
            assert r["answer"] is None and r["invalid"]
        score = scores[s, k]
        assert score["reader"] == key
        replies[s, k] = {
            role: check_call("judge", jk)
            for role, jk in zip(score["roles"], score["keys"], strict=True)
        }
    return answers, scores, replies


def core(answers, scores, replies):
    result = {}
    panel = read(HERE / "mini700.lock.json")["panels"]
    baseline = {
        (r["suite"], r["id"]): r["score"]
        for r in sealed(B / "mini700/judge-v1/scores.json")
        if r["arm"] == "upstream"
    }
    assert len(baseline) == 700
    tags = read(B / "alignment/src/memory_bench/dataset/locomo_fixed_exclusions.json")
    flagged = set(panel["locomo"]["ids"]) & set(tags)
    assert len(flagged) == 5
    past = read(B / "mini700/replay/history.json")
    edges = read(D / "inputs/boundaries.json")["replay"]
    tail_hits = 0
    for s in CORE:
        gold = read(B / "mini700" / s / "gold.json")
        assert digest(gold) == panel[s]["gold"]
        kept = []
        previous = []
        valid = []
        subset = []
        changed = Counter()
        for k in panel[s]["ids"]:
            a = answers[s, k]
            r = scores[s, k]
            out = replies[s, k]
            g = gold[k]
            if r.get("invalid") or r.get("empty"):
                value = 0
            elif s == "replay":

                def norm(v):
                    return v.strip().lower().strip("(). ")[:1]

                assert not out
                value = int(any(norm(a["answer"]) == norm(x) for x in g["answers"]))
                u, end, _ = edges[k]
                ctx = read(QA / "contexts" / s / (k + ".json"))["text"]
                tail_hits += int(bool(past_cutoff(past[u], end, ctx)))
            elif s == "beam":
                assert len(out) == max(1, len(g["meta"]["rubric"]))
                value = fmean(v["score"] for v in out.values())
            else:
                (decision,) = out.values()
                assert type(decision["correct"]) is bool
                value = int(decision["correct"])
            assert math.isclose(value, r["score"], abs_tol=1e-10)
            prev = baseline[s, k]
            changed[
                "higher" if value > prev else "lower" if value < prev else "same"
            ] += 1
            kept.append(value)
            previous.append(prev)
            if not r.get("invalid"):
                valid.append(value)
            if s == "locomo" and k not in flagged:
                subset.append(value)
        result[s] = dict(
            n=len(kept),
            points=sum(kept),
            rate=avg(kept),
            valid=len(valid),
            valid_rate=avg(valid),
            replay=avg(previous),
            delta=avg(kept) - avg(previous),
            paired=dict(changed),
        )
        if s == "locomo":
            assert len(subset) == 135
            result[s]["exclude_disputed"] = dict(
                n=len(subset), rate=avg(subset), ids=sorted(flagged)
            )
        if s == "replay":
            result[s]["excluded_prefix_matches_64"] = tail_hits
    head = dict(
        suites=result,
        macro=fmean(r["rate"] for r in result.values()),
        old_macro=fmean(r["replay"] for r in result.values()),
        replay_sha=filehash(B / "mini700/judge-v1/scores.json"),
    )
    head["delta"] = head["macro"] - head["old_macro"]
    return head, baseline


def meme_grade(a, r, reply):
    lock = read(LOCK)["meme"]
    path = B / "expansion/meme/mini900-v1/private/gold.json"
    assert filehash(path) == lock["gold"]
    g = meme.decode(path.read_bytes())
    reference = read(QA / "meme.json")
    unique = set()
    core = defaultdict(set)
    for spec in read(D / "inputs/manifest.json")["banks"]:
        if spec["suite"] == "long":
            h = read(D / "inputs" / (spec["bank"] + ".json"))
            for d in h["docs"]:
                core[signature(json.loads(d["content"]))].add(h["user"])
    overlap = compare(
        [e for e in meme.episodes() if e["episode_id"] in lock["episodes"]], core
    )
    phases = Counter()
    passed = {}
    for k, v in g.items():
        assert k not in unique
        unique.add(k)
        phases[v["phase"]] += 1
        if k in reference["missing"]:
            continue
        if v["task"] == "ER":
            assert not reply["meme", k]
            if v["phase"] == "after":
                t = next(iter(v["entity_values"].values()))
                passed[k] = " ".join(t.lower().split()) in " ".join(
                    a["meme", k]["answer"].lower().split()
                )
        else:
            out = reply["meme", k]["judgment"]
            if v["task"] == "Agg":
                assert [z["value"] for z in out["results"]] == list(
                    v["entity_values"].values()
                )
                passed[k] = all(z["present"] for z in out["results"])
            else:
                passed[k] = out["correct"]
    assert phases == {"before": 60, "after": 84}
    stats = defaultdict(list)
    gates = defaultdict(Counter)
    for k, v in g.items():
        if v["phase"] == "before":
            assert r["meme", k]["score"] is None
            continue
        if k in reference["missing"]:
            continue
        ok = passed[k]
        if v["task"] in meme.GATED:
            gate = passed[v["before_id"]]
            label = {
                (True, True): "real",
                (True, False): "knew_but_failed",
                (False, True): "trivial",
                (False, False): "never_knew",
            }[gate, ok]
            gates[v["task"]][label] += 1
            ok = ok and gate
        assert ok == r["meme", k]["score"] == reference["rows"][k]["correct"]
        stats[v["task"]].append(ok)
    assert {k: dict(v) for k, v in gates.items()} == reference["gates"]
    tasks = {k: dict(correct=sum(v), n=len(v)) for k, v in stats.items()}
    assert tasks == {k: q for k, q in reference["tasks"].items() if q["n"]}
    if not reference["missing"]:
        assert {k: len(v) for k, v in stats.items()} == lock["after"]
        assert math.isclose(reference["macro"], fmean(fmean(v) for v in stats.values()))
    return dict(
        tasks=reference["tasks"],
        gates=reference["gates"],
        macro=reference["macro"],
        phases=phases,
        missing=reference["missing"],
        matched=overlap,
        after_scored=sum(map(len, stats.values())),
        judge_calls=reference["judge_calls"],
        reader_answers=reference["answers"],
    )


def mab_grade(a, r, reply):
    lock = read(LOCK)["mab"]
    source = md.HOME / "pilots/mini900-v1/private/key.json"
    assert filehash(source) == lock["gold"]
    g = read(source)
    witness = md.HOME / "audit/official-fact-audit.jsonl"
    assert filehash(witness) == md.LOCK["mquake"]["witness_sha256"]
    check = {
        x["qa_pair_id"]: x for x in map(json.loads, witness.read_bytes().splitlines())
    }
    official = read(QA / "mab.json")
    assert official["submission"]["sample"] == lock["driver"]
    long_ids = read(HERE / "mini700.lock.json")["panels"]["long"]["ids"]
    fam = {k.removesuffix("_abs") for k in long_ids}
    confusion = Counter()
    details = []
    per_source = defaultdict(list)
    counts = Counter()
    for k, key in g.items():
        answer = a["mab", k]["answer"]
        name = key["source"]
        counts[name] += 1
        question = r["mab", k]
        if name.startswith("factconsolidation_"):
            w = check[key["qa_pair_id"]]
            assert w["gold"] == key["gold"]
            flag = (
                "missing_edge"
                if w["missing_edge"] is not None
                else "match"
                if w["latest"] in w["gold"]
                else "different"
            )
            assert flag == w["status"]
            confusion[flag] += 1
            details.append(dict(qid=k, source=name, status=flag))
        if name == md.LME:
            confusion["lme_matched_id"] += int(key["question_id"] in long_ids)
            confusion["lme_matched_family"] += int(
                key["question_id"].removesuffix("_abs") in fam
            )
        if question["score"] is None:
            continue
        assert answer == official["submission"]["outputs"][k]
        if name == md.LME:
            expected = int(reply["mab", k]["correct"]["correct"])
        elif name == md.SUM:
            out = reply["mab", k]
            p = out["precision"]
            recall = out["recall"]["recall"] / len(key["keypoints"])
            precision = (
                p["precision"] / p["sentence_count"] if p["sentence_count"] else 0
            )
            expected = out["fluency"]["fluency"] * (
                2 * precision * recall / (precision + recall)
                if precision + recall
                else 0
            )
        elif name == md.REC:
            catalog, _ = bs.movie_catalog()
            names = set(bs.recommendations(answer))
            expected = fmean(int(catalog[int(z)] in names) for z in key["gold"])
        else:
            parsed = bs.parse_answer(answer)
            forms = (
                [parsed] if name.startswith(("icl_", "eventqa_")) else [parsed, answer]
            )
            expected = int(
                any(
                    (
                        bs.normalize(v) == bs.normalize(t)
                        if bs.metric(name) == "exact_match"
                        else bs.normalize(v) in bs.normalize(t)
                    )
                    for v in key["gold"]
                    for t in forms
                )
            )
            if name.startswith("icl_") and parsed.lower().startswith("label:"):
                confusion["icl_label_format"] += 1
        assert math.isclose(expected, question["score"], abs_tol=1e-10)
        per_source[name].append(expected)
    assert set(counts) == set(md.PAPER) and set(counts.values()) == {4}
    if official["macro"] is not None:
        means = {k: fmean(v) for k, v in per_source.items()}
        assert all(len(v) == 4 for v in per_source.values())
        weights = {
            s: 1 / (4 * sum(md.SOURCES[v][0] == md.SOURCES[s][0] for v in md.PAPER))
            for s in md.PAPER
        }
        for s in weights:
            if s.startswith("icl_"):
                weights[s] = 1 / 40
        weights[md.REC] = 1 / 8
        assert math.isclose(sum(weights.values()), 1)
        assert math.isclose(
            sum(weights[s] * means[s] for s in means), official["macro"], abs_tol=1e-10
        )
    return dict(
        ability=official["ability"],
        macro=official["macro"],
        source=official["report"]["by_source"],
        checks=confusion,
        cr=details,
        graded=sum(map(len, per_source.values())),
        reader_answers=len(official["submission"]["outputs"]),
        judge_calls=sum(len(row) for row in official["request"]["prompts"].values()),
    )


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--prices", type=Path)
    args = p.parse_args()
    with owner():
        if args.prices:
            costs(read(args.prices))
            return
        OUT.mkdir(exist_ok=True)
        a, r, replies = extract()
        summary, baseline = core(a, r, replies)
        m = meme_grade(a, r, replies)
        b = mab_grade(a, r, replies)
        report = dict(
            core=summary,
            meme=m,
            mab=b,
            cost=costs(),
            scope=read(D / "audit/scope.json"),
            panel=filehash(LOCK),
            answers=filehash(QA / "answers.json"),
            scores=filehash(QA / "scores.json"),
        )
        http = read(D / "audit/native/http.json")
        native = read(D / "audit/native/native.json")
        pg = read(D / "audit/pg/pg.json")
        assert (
            http["manifest"]
            == pg["manifest"]
            == native["manifest"]
            == report["scope"]["manifest"]
        )
        assert (
            native["counts"] == TOTAL
            and pg["questions"] == 900
            and pg["observations"] == 0
        )
        report["native"] = native
        report["engine"] = dict(
            operations=pg["operations"],
            histories=pg["completed"],
            peak=http["peak"],
            anomalies=Counter(row["kind"] for row in http["anomalies"]),
            tables={
                k: sum(z[k] for z in pg["histories"])
                for k in ("units", "chunks", "edges", "documents")
            },
        )
        report["elapsed"] = {}
        for phase, first, last in (
            ("infer", "infer/start.json", "answers.json"),
            ("judge", "judge/start.json", "scores.json"),
        ):
            report["elapsed"][phase] = (
                QA / last
            ).stat().st_mtime - datetime.fromisoformat(
                read(QA / first)["at"]
            ).timestamp()
        t0 = read(sorted((D / "ops").glob("engine-*/start.json"))[0])["at"]
        report["elapsed"]["native"] = (
            D / "ops/native-complete.json"
        ).stat().st_mtime - datetime.fromisoformat(t0).timestamp()
        detail = []
        look = {
            (v["suite"], v["qid"]): v for v in csv_in(D / "audit/native/queries.csv")
        }
        local = {
            (v["suite"], v["qid"]): v for v in csv_in(D / "audit/pg/local-models.csv")
        }
        for key, z in r.items():
            s, k = key
            assert a[key]["recall"] == look[key]["recall_sha"]
            detail.append(
                dict(
                    **look[key],
                    embedding_ms=local[key]["embedding_ms"],
                    rerank_ms=local[key]["rerank_ms"],
                    memory_tokens=a[key]["memory"],
                    context=a[key]["context"],
                    reader=z["reader"],
                    judge="|".join(z["keys"]),
                    invalid=int(bool(z.get("invalid"))),
                    score=z["score"],
                    replay=baseline.get(key),
                    phase=z.get("phase"),
                    task=z.get("task"),
                )
            )
        report["retrieval"] = {
            s: dict(
                questions=len(q),
                p50=median(float(x["elapsed"]) for x in q),
                p95=percentile([float(x["elapsed"]) for x in q], 0.95),
                mean_context_tokens=fmean(x["memory_tokens"] for x in q),
                empty=sum(not int(x["final"]) for x in q),
            )
            for s in TOTAL
            if (q := [x for x in detail if x["suite"] == s])
        }
        csv_out(OUT / "ledger.csv", detail)
        report["ledger"] = filehash(OUT / "ledger.csv")
        save(OUT / "summary.json", report)
        print(
            stamp(),
            "recomputed",
            len(detail),
            summary["macro"],
            m["macro"],
            b["macro"],
            digest(report),
        )


if __name__ == "__main__":
    main()
