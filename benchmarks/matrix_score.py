"""Offline matrix-v1 reconciliation, paired uncertainty and HTML data export."""

import argparse
import json
import random
from collections import defaultdict
from statistics import mean, median

import codex_amb as amb
import codex_score as legacy
import matrix_judge as judge
import matrix_reader as m
import matrix_repair as repair
from codex_score import file_sha
from matrix_reader import ARMS, HERE, ROOT, SUITES, digest, read, require, sha


def references(s, panel):
    if s == "replay":
        path = "outputs/personamem/hindsight/rag/32k.json.gz"
    else:
        r = read(ROOT / s / "receipt.json")
        require(r["revision"] == amb.SHA, "source changed")
        path = (r.get("sources") or r["inputs"])[-1]["path"]
        for name in ["blind", "key"]:
            key = name + ".json"
            require(
                file_sha(ROOT / s / key)
                == (
                    r["files_sha256"][key]
                    if "files_sha256" in r
                    else r[name + "_sha256"]
                ),
                "panel drift",
            )
        if "script_sha256" in r:
            require(
                file_sha(HERE / "matrix_long.py") == r["script_sha256"], "builder drift"
            )
    data, ref = amb.blob(path)
    require(
        not data["oracle"] and data["memory_provider"] == "hindsight", "wrong AMB task"
    )
    scores = {
        q["query_id"]: q["score"] if s == "beam" else int(q["correct"])
        for q in data["results"]
    }
    require(
        len(scores) == data["total_queries"] and panel.keys() <= scores.keys(),
        "AMB sample",
    )
    return dict(
        ref,
        n=len(scores),
        all=round(100 * mean(scores.values()), 2),
        same=round(100 * mean(scores[q] for q in panel) + 1e-10, 2),
        mode=data["mode"],
    )


def retrieval(s, arm):
    if arm not in ["workspace", "bm25", "dense"]:
        return None
    if s == "replay" and arm != "dense":
        return legacy.receipt(s, arm)
    d = ROOT / s / "search"
    r = read(d / (arm + ".receipt.json"))
    spec = r["spec"]
    require(
        spec["arm"] == arm
        and spec["dataset"] == s
        and spec["panel_file"]
        == file_sha((m.OLD if s == "replay" else ROOT) / s / "blind.json")
        and r["output_sha256"] == file_sha(d / (arm + ".json")),
        "wrong ranking",
    )
    for src, h in spec["sources"].items():
        require(file_sha(HERE.parent / src) == h, "changed " + src)
    return digest(r)


def replay():
    panel, gold, excluded = legacy.inputs("replay")
    key = {q: {"cluster": q, "letter": c} for q, c in gold.items()}
    runs = {q: {} for q in key}
    for arm in ARMS:
        if arm == "dense":
            manifest = read(ROOT / "replay/requests/dense.json")
            require(
                manifest["blind"] == digest(panel)
                and manifest["source"] == file_sha(HERE / "matrix_reader.py"),
                "new replay manifest",
            )
            for spec, prompt in m.jobs("replay", arm, panel):
                q = spec["qid"]
                require(digest(spec) == manifest["requests"][q], "dense request")
                runs[q][arm] = m.cached(spec, prompt)
        else:
            d = m.OLD / "replay"
            manifest = read(d / "manifests" / (arm + ".json"))
            require(
                manifest["blind"] == digest(panel)
                and manifest["reader"] == file_sha(HERE / "codex_reader.py"),
                "v007 replay manifest",
            )
            for q, prompt, n in m.contexts("replay", arm, panel):
                h = manifest["requests"][q]
                r = read(d / "runs" / (h + ".json"))
                spec = r["spec"]
                require(
                    digest(spec) == h
                    and digest(r["attempts"]) == r["sha"]
                    and spec["request"] == sha(prompt.encode())
                    and spec["tokens"] == n
                    and spec["qid"] == q
                    and spec["arm"] == arm
                    and spec["flags"] == m.FLAGS,
                    "v007 mismatch",
                )
                runs[q][arm] = r
    return panel, key, runs, excluded


def evaluate(s):
    judged = defaultdict(list)
    if s == "replay":
        panel, key, runs, excluded = replay()
    else:
        panel, key, runs = judge.load(s)
        excluded = set()
        for job in judge.prepare(s, (panel, key, runs)):
            grades, record = judge.grade(job)
            judged[job[0]["qid"]].append((grades, digest(record)))
    ledger = {}
    for q, info in sorted(key.items()):
        row = {
            "cluster": info["cluster"],
            "exclude": q in excluded,
            "judge": [h for _, h in judged[q]],
        }
        for arm in ARMS:
            r = runs[q][arm]
            last = r["attempts"][-1]
            text = last.get("prediction") or judge.answer(r)
            valid = last["status"] == "ok" and bool(text)
            if "letter" in info:
                valid = valid and text in list("ABCD")
                grades = [[int(valid and text == info["letter"])]] * 2
            else:
                require(len(judged[q]) == 2, "need two grades")
                grades = [g[text] if valid else [0] for g, _ in judged[q]]
            row[arm] = {
                "score": mean(map(mean, grades)),
                "grades": grades,
                "valid": valid,
                "errorEvent": "error" in last.get("items", []),
                "reader": digest(r),
                "request": digest(r["spec"]),
                "mem": r["spec"]["tokens"],
                "seconds": sum(a["seconds"] for a in r["attempts"]),
                "usage": last.get("usage", {}),
                "retries": len(r["attempts"]) - 1,
            }
            require(arm == "upstream" or row[arm]["mem"] <= 4096, "budget exceeded")
        row["complete"] = all(row[arm]["valid"] for arm in ARMS)
        ledger[q] = row
    meta = {
        "n": len(key),
        "clusters": len({i["cluster"] for i in key.values()}),
        "complete": sum(x["complete"] for x in ledger.values()),
        "blind": digest(panel),
        "key": digest(key),
        "upstream": references(s, panel),
        "open": sum("letter" not in k for k in key.values()),
        "receipt": None if s == "replay" else file_sha(ROOT / s / "receipt.json"),
    }
    return ledger, meta


def average(rows, arm):
    return mean(x[arm]["score"] for x in rows) * 100


def summary(rows, arm):
    rs = [x[arm] for x in rows]
    change = [x[arm]["score"] - x["none"]["score"] for x in rows]
    return {
        "score": round(average(rows, arm), 2),
        "wins": sum(d > 0 for d in change),
        "losses": sum(d < 0 for d in change),
        "errors": sum(not r["valid"] for r in rs),
        "events": sum(r["errorEvent"] for r in rs),
        "retries": sum(r["retries"] for r in rs),
        "disagreements": sum(r["grades"][0] != r["grades"][1] for r in rs),
        "mem": round(mean(r["mem"] for r in rs), 1),
        "peak": max(r["mem"] for r in rs),
        "p50": round(median(r["seconds"] for r in rs), 2),
        "usage": {
            k: round(mean(r["usage"][k] for r in rs if k in r["usage"]))
            for k in ["input_tokens", "output_tokens"]
        },
        "metered": sum(bool(r["usage"]) for r in rs),
    }


def boot(ledger):
    rng = random.Random(20261229)
    draws = {a: [] for a in ARMS}
    panels = []
    for rows in ledger.values():
        groups = defaultdict(list)
        for r in rows.values():
            groups[r["cluster"]].append(r)
        panels.append(
            [
                (
                    len(g),
                    [sum(r[a]["score"] - r["none"]["score"] for r in g) for a in ARMS],
                )
                for g in groups.values()
            ]
        )
    for _ in range(5000):
        total = [0.0] * len(ARMS)
        for groups in panels:
            batch = rng.choices(groups, k=len(groups))
            n = sum(size for size, _ in batch)
            for j in range(len(ARMS)):
                total[j] += sum(vals[j] for _, vals in batch) / n
        for a, v in zip(ARMS, total):
            draws[a].append(100 * v / len(panels))
    return {a: [round(sorted(d)[i], 2) for i in [124, 4874]] for a, d in draws.items()}


def aggregate():
    require(m.PLAN in (ROOT / "plan.sha").read_text(), "missing protocol")
    ledger, panels = {}, {}
    for s in SUITES:
        ledger[s], panels[s] = evaluate(s)
        if s != "replay":
            g, proof, failed = repair.process(s)
            panels[s].update(supplement=digest(proof), supplementFailed=failed)
            for q, updates in g.items():
                for arm, score in updates.items():
                    require(ledger[s][q][arm]["errorEvent"], "invalid repair target")
                    ledger[s][q][arm]["supplement"] = score
    intervals = boot(ledger)
    allrows = [r for p in ledger.values() for r in p.values()]

    def macro(a, keep=lambda x: True):
        return mean(
            average([x for x in p.values() if keep(x)], a) for p in ledger.values()
        )

    rows = {}
    for a in ARMS:
        cells = {}
        for s, p in ledger.items():
            cell = summary(list(p.values()), a)
            cell["proof"] = digest(
                [
                    panels[s],
                    retrieval(s, a),
                    [(q, x[a], x["judge"]) for q, x in p.items()],
                ]
            )
            cell["clean"] = round(
                average([x for x in p.values() if x["complete"]], a), 2
            )
            cell["supplement"] = round(
                100 * mean(x[a].get("supplement", x[a]["score"]) for x in p.values()), 2
            )
            cells[s] = cell
        row = summary(allrows, a)
        row.update(
            cells=cells,
            supplement=round(
                100
                * mean(
                    mean(x[a].get("supplement", x[a]["score"]) for x in p.values())
                    for p in ledger.values()
                ),
                2,
            ),
            score=round(macro(a), 2),
            delta=round(macro(a) - macro("none"), 2),
            ci=intervals[a],
            clean=round(macro(a, lambda x: x["complete"]), 2),
            pm19=round(
                average([x for x in ledger["replay"].values() if not x["exclude"]], a),
                2,
            ),
        )
        rows[a] = row
    result = {
        "version": "matrix-v1",
        "date": "2026-12-29",
        "plan": m.PLAN,
        "repair": repair.PLAN,
        "ledger": digest(ledger),
        "revision": amb.SHA,
        "panels": panels,
        "rows": rows,
        "code": {f.name: file_sha(f) for f in sorted(HERE.glob("matrix_*.py"))},
    }
    return result, ledger


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result, ledger = aggregate()
    cat = json.loads(legacy.ASSET.read_text()[18:-2])
    if args.write:
        cat["matrix"] = result
        temp = legacy.ASSET.with_suffix(".pending")
        temp.write_text(
            "const CITATIONS = " + json.dumps(cat, ensure_ascii=False, indent=2) + ";\n"
        )
        temp.replace(legacy.ASSET)
        m.save(ROOT / "ledger.json", ledger)
    require(
        cat["matrix"] == result and read(ROOT / "ledger.json") == ledger,
        "matrix evidence changed",
    )
    for a, r in result["rows"].items():
        print(
            a,
            *[c["score"] for c in r["cells"].values()],
            r["score"],
            r["delta"],
            r["ci"],
            "complete",
            r["clean"],
            "errors",
            r["errors"],
            "disagree",
            r["disagreements"],
        )
