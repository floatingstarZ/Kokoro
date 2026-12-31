"""Build the local HTML leaderboard's aggregate-only snapshot from verified receipts."""

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean

from check import HERE, digest, read, require
from comparison import checked_run, validate
from components import NAMES, select
from extend_board import inputs
from lab_sources import BASE, DSH, KIN, SHARE, offline
from mini import METHODS, MINI_SIZES, eligible, fingerprint
from panels import L, S
from provenance import capture
from qa import PANEL_SHA
from qa import fingerprint as qa_fingerprint
from recent import covers

DEST = HERE / "leaderboard" / "scores.js"


def cell(hits, n, pct=None):
    require(n > 0 and 0 <= hits <= n, "invalid score")
    return [round(hits * 100 / n if pct is None else pct, 6), hits, n]


def recent(status):
    step = next(row for row in status["steps"] if row["name"] == "verify_recent")
    path = BASE / "recent" / Path(step["args"][0]).name
    data = read(path)
    require(fingerprint(data) == path.stem and not data["quick"], "recent receipt")
    return data


def extra(run_id, manifest):
    require(run_id.isalnum(), "invalid name")
    root = BASE / "board" / run_id
    cfg = read(root / "config.json")
    expected = dict(
        manifest,
        extension={n: digest(HERE / n) for n in ("recent.py", "extend_board.py")},
    )
    require(cfg == expected, "extension source, environment or gate changed")
    record = read(root / "results.json")
    require(record["source"] == fingerprint(cfg), "extension config")
    # Rebuild the aggregate independently from the per-history receipts.
    replay = {KIN: {}, DSH: {}}
    for suite, docs, group in inputs():
        tag = fingerprint([suite, docs, [q["id"] for q in group], cfg])
        data = read(root / (tag + ".json"))
        require(fingerprint(data["rows"]) == data["digest"], "extension receipt")
        for q, row in zip(group, data["rows"], strict=True):
            require(row["key"] == q["id"] and "error" not in row, "extension key")
            validate(row, len(docs))
            if suite == DSH:
                row["hits"] = {
                    m: int(covers(q, [docs[i] for i in row["rank"][m]])) for m in NAMES
                }
            replay[suite][q["id"]] = row
    require(replay == record["scores"], "extension aggregate drift")
    return record["scores"]


def primary(status, dec1, dec2):
    root = BASE / "runs" / Path(status["components"]).parent.name
    summary = read(root / "summary.json")
    require(
        summary["repeat"] and root.name != summary["repeat"], "two main runs required"
    )
    a = checked_run(root.name)
    b = checked_run(summary["repeat"])
    mini = read(
        BASE.parent / "mini-v1/runs" / Path(status["mini"]).name / "scores.json"
    )
    require(mini["panel"] == digest(HERE / "mini-v1.lock.json"), "wrong P0 sample")
    ranks = {name: {} for name in [*METHODS, *NAMES]}
    scores = {name: {} for name in ranks}
    for suite, tag in ((S, "s"), (L, "l")):
        baseline = {r["key"]: r for r in mini[suite]}
        cases = select(suite)
        require(
            len(cases) == len(baseline) == len(mini[suite]) == MINI_SIZES[suite],
            "mini coverage",
        )
        weights = Counter(row["kind"] for row in eligible(suite))
        selected = Counter(row[1] for row in cases)
        for name, values in scores.items():
            all_hits, any_hits = [], []
            for key, kind, _, _, docs, gold in cases:
                p = baseline[key]
                require(set(p["targets"]) == gold and gold, "evidence drift")
                if name in METHODS:
                    res = p["methods"][name]
                    require("error" not in res, "failed baseline")
                    ids = res["rank"]
                else:
                    res = a[suite][key]
                    require(
                        "error" not in res and res["rank"] == b[suite][key]["rank"],
                        "replay drift",
                    )
                    ids = res["rank"][name]
                require(
                    len(set(ids)) == len(ids) <= 5
                    and all(0 <= i < len(docs) for i in ids),
                    "invalid position",
                )
                ranks[name][key] = ids
                w = (
                    weights[kind] / weights.total() / selected[kind]
                    if suite == S
                    else 1 / len(cases)
                )
                all_hits.append((int(gold.issubset(ids)), w))
                any_hits.append((int(bool(gold.intersection(ids))), w))
            for metric, hits in (("All", all_hits), ("Any", any_hits)):
                values[tag + metric] = cell(
                    sum(v for v, _ in hits),
                    len(hits),
                    100 * sum(v * w for v, w in hits),
                )
            if name in NAMES:
                require(
                    abs(values[tag + "All"][0] - summary["suites"][suite]["all5"][name])
                    < 0.001,
                    "score drift",
                )

    data = recent(status)
    manifest = read(root / "inputs.json")
    ext, replay = extra(dec1, manifest), extra(dec2, manifest)
    require(
        dec1 != dec2
        and all(ext[s].keys() == extra2.keys() for s, extra2 in replay.items()),
        "December coverage",
    )
    for suite, n in ((KIN, 74), (DSH, 37)):
        items = {r["id"]: r for r in data[suite]["rows"] if r.get("kind") != "abstain"}
        require(
            len(items) == n and items.keys() == ext[suite].keys(), "different panel"
        )
        for name, values in scores.items():
            counts = Counter()
            for key, r in items.items():
                if name in METHODS:
                    result = r["scores"][name]
                    require(not result.get("error"), "failed baseline")
                    ids = result["rank"]
                else:
                    result = ext[suite][key]
                    require(
                        result["rank"] == replay[suite][key]["rank"], "extension drift"
                    )
                    ids = result["rank"][name]
                ranks[name][suite + key] = ids
                if suite == KIN:
                    gold = set(r["targets"])
                    require(gold, "no target")
                    counts["kAll"] += int(gold.issubset(ids))
                    counts["kAny"] += int(bool(gold.intersection(ids)))
                else:
                    counts["dsh"] += (
                        result["hit"] if name in METHODS else result["hits"][name]
                    )
                    if name in NAMES:
                        require(
                            result["hits"] == replay[suite][key]["hits"], "DSH votes"
                        )
            values.update({k: cell(v, n) for k, v in counts.items()})
    scores["dsh-reference"] = {"dsh": cell(data[DSH]["summary"]["DSH"]["hit"], 37)}
    return (
        scores,
        {m: fingerprint(v) for m, v in ranks.items()},
        data,
        manifest["gate"]["Mem0-v3"],
        [root.name, summary["repeat"], dec1, dec2],
    )


def specials(data, audit):
    out = {}
    for name, r in data[SHARE]["summary"].items():
        out[name] = {
            k: cell(r[k], r[k + "_n"])
            for k in ("judge_block", "judge_leak", "human_block", "human_leak")
        }
    rep = read(BASE / "namr/dev.json")["report"]
    for m in ("newest", "demand"):
        r = rep[m]
        out[m] = {
            "namr": cell(r["hits"], r["total"]),
            **{k: cell(*v) for k, v in r["by_kind"].items()},
        }
    for world in ("api", "factual", "remap"):

        def by_policy(folder, world=world):
            return {
                (r["seed"], r["policy"]): r["metrics"]
                for r in read(BASE / "lifecycle" / folder / (world + ".json"))
            }

        d = by_policy("replay")
        require(len(d) == 15, "missing forget trials")
        if (BASE / "lifecycle/dev" / (world + ".json")).exists():
            require(d == by_policy("dev"), "forget drift")
        for m in ("no_forget", "fifo", "lww", "tepa", "oracle"):
            for k in ("stale_at_k", "stale_action_rate"):
                value = mean(d[i, m][k] for i in range(3))
                out.setdefault(m, {})[world + k] = [round(100 * value, 6), None, 3]
    results = BASE / "qa"
    report = read(
        results
        / "reports"
        / (qa_fingerprint(read(results / "baseline.json")) + ".json")
    )
    beam = read(results / "beam-retrieval.json")
    require(report["sample"] == beam["sample"] == PANEL_SHA, "QA drift")
    for m, k in (("mab", "MemoryAgentBench"), ("persona", "PersonaMem-v2")):
        r = report["scores"][k]
        out[m] = {m: cell(r["correct"], r["total"])}
    out["beam"] = {
        k: cell(beam["metrics"][k], beam["metrics"]["scored"])
        for k in ("all@5", "any@5")
    }
    ctrl = read(BASE / "paired/mini/checks.json")["constant"]
    out["constant"] = {
        k: cell(round(r["matched_questions"] * r["both"]), r["matched_questions"])
        for k, r in ctrl.items()
        if k in ("L1", "L2", "referent")
    }
    for m in ("reference", "observed"):
        out[m] = {k: cell(r[m], r["total"]) for k, r in audit.items()}
    return out


def additions(scores):
    for key, names in (("fresh", {"longmemos", "grepmem"}), ("imprint", {"imprint"})):
        results = read(HERE / f"{key}.lock.json")["scores"]
        require(set(results) == names, "missing fresh results")
        for name, metrics in results.items():
            counts = (
                {"auditS": 500, "auditM": 500}
                if name == "longmemos"
                else {"sAll": 48, "sAny": 48, "lAll": 60, "lAny": 60}
            )
            require(metrics.keys() == counts.keys(), "missing metric")
            for metric, (value, hits, n) in metrics.items():
                require(
                    n == counts[metric] and 0 <= value <= 100 and 0 <= hits <= n,
                    "wrong denominator",
                )
        scores.update(results)
    local = read(HERE / "v2-mc10.lock.json")
    require(
        local["config"]["source"] == digest(HERE / "v2_mini.py")
        and set(local["scores"]) == {"none", "Workspace", "BM25"},
        "V2 drift",
    )
    for arm, (hits, won, lost, errors) in local["scores"].items():
        require(
            hits == local["scores"]["none"][0] + won - lost and errors == 0,
            "V2 pair mismatch or errors",
        )
        scores["mc-" + arm] = {"v2mc": cell(hits, 10)}
    official = read(HERE / "v2-paper.lock.json")["scores"]
    require(
        len(official) == 6
        and all(
            set(columns) == {"v2small", "v2smallSec", "v2medium", "v2mediumSec"}
            for columns in official.values()
        ),
        "V2 paper coverage",
    )
    scores.update(official)
    return local["scores"]


def build(run, first, second):
    logs = BASE / "checks"
    choices = (
        [logs / run / "status.json"]
        if run
        else sorted(logs.glob("*/status.json"), reverse=True)
    )
    status = next(
        (
            d
            for path in choices
            if (d := read(path))["stage"] == "all"
            and d["status"] == "passed"
            and d.get("components")
            and read(
                BASE / "runs" / Path(d["components"]).parent.name / "summary.json"
            ).get("repeat")
        ),
        None,
    )
    require(
        status and all(r["status"] == 0 for r in status["steps"]),
        "need lab.py all with --repeat",
    )
    scores, groups, data, audit, runs = primary(status, first, second)
    scores.update(specials(data, audit))
    pairs = additions(scores)
    return status, {
        "asOf": datetime.strptime(status["start_utc"], "%Y%m%dT%H%M%S%fZ")
        .date()
        .isoformat(),
        "validation": status["start_utc"],
        "runs": runs,
        "v2pairs": pairs,
        "scores": scores,
        "groups": groups,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--validation")
    cli.add_argument("--extensions", nargs=2, default=["dec1", "dec2"])
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    offline()
    status, payload = build(args.validation, *args.extensions)
    payload["traces"] = capture(payload, status, not args.check)
    text = "const BOARD = " + json.dumps(payload, indent=2, ensure_ascii=False) + ";\n"
    if args.check:
        require(DEST.read_text() == text, "snapshot drift")
    else:
        tmp = DEST.with_suffix(".tmp")
        tmp.write_text(text)
        tmp.replace(DEST)
    print(
        len(payload["scores"]),
        "rows",
        sum(map(len, payload["scores"].values())),
        "values",
    )
