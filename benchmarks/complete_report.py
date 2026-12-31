"""Recompute the full five-method main table from per-item evidence, offline."""

import argparse, csv, io, json, statistics, os
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from mini700_verify import (
    BOARD,
    SUITES,
    HERE,
    LOCK,
    OUT,
    bootstrap,
    sha,
    digest,
    read,
    require,
    fixed,
)
from sync_guides import collect, verify_notes

BASE = OUT.parent / "complete"
NOTES = HERE.parent / "research/memory/Notes"
OLD = ("none", "workspace", "upstream")
EXTRA = ("mem0", "rawrag")
ALL = OLD + EXTRA


def rows(path):
    with path.open(newline="") as f:
        for x in csv.DictReader(f):
            for k in ("memory", "invalid", "input", "output"):
                x[k] = int(x[k])
            x["seconds"] = float(x["seconds"]) if x["seconds"] else None
            x["score"] = float(x["score"])
            assert 0 <= x["score"] <= 1 and x["invalid"] in [0, 1] and x["memory"] >= 0
            assert not x["invalid"] or x["score"] == 0
            if x["suite"] != "beam":
                assert x["score"] in (0, 1)
            yield x


def merge(data, only_existing):
    lock = read(LOCK)
    assert data["mini700"]["panel"] == digest(lock)
    records = {}

    def add(x):
        key = x["method"], x["suite"], x["qid"]
        assert key not in records
        records[key] = x

    for x in rows(OUT / "judge-v1/ledger.csv"):
        add(x)
    assert len(records) == 2100
    for x in rows(NOTES / "LoCoMo140.csv"):
        if x["method"] in OLD:
            assert x == records[x["method"], "locomo", x["qid"]]
        elif not only_existing:
            add(x)
    if not only_existing:
        for method in EXTRA:
            folder = BASE / "qa" / method
            audit = read(folder / "audit.json")
            path = folder / "ledger.csv"
            assert (
                audit["ledger"] == sha(path.read_bytes())
                and audit["n"] == 560
                and audit["method"] == method
            )
            assert audit["panel"] == data["mini700"]["panel"]
            for x in rows(path):
                assert x["method"] == method and x["suite"] != "locomo"
                add(x)
    ids = OLD if only_existing else ALL
    ordered = []
    for s in SUITES:
        blind = read(OUT / s / "blind.json")
        assert list(blind) == lock["panels"][s]["ids"] and len(blind) == 140
        for k, r in blind.items():
            for method in ids:
                x = records.pop((method, s, k))
                assert (x["user"], x["group"]) == (r["user"], r["group"])
                ordered.append(x)
    assert not records
    return ordered


def paired(a, b):
    pairs = {s: defaultdict(list) for s in SUITES}
    delta = []
    for x, y in zip(a, b, strict=True):
        assert (
            x["qid"] == y["qid"] and x["user"] == y["user"] and x["suite"] == y["suite"]
        )
        diff = x["score"] - y["score"]
        pairs[x["suite"]][x["user"]].append(diff)
        delta.append(diff)
    return dict(
        gain=100 * statistics.mean(delta),
        up=sum(t > 0 for t in delta),
        down=sum(t < 0 for t in delta),
        ci=bootstrap(pairs),
    )


def summarize(rowset, legacy):
    by = defaultdict(list)
    for x in rowset:
        by[x["method"]].append(x)
    results = {}
    for method, group in by.items():
        assert len(group) == 700 and Counter(
            x["suite"] for x in group
        ) == dict.fromkeys(SUITES, 140)
        cells = {}
        corrected = {}
        sizes = {}
        for s in SUITES:
            part = [x for x in group if x["suite"] == s]
            cells[s] = 100 * statistics.mean(x["score"] for x in part)
            counts = legacy["sample"][s]
            corrected[s] = (
                100
                * sum(
                    n * statistics.mean(x["score"] for x in part if x["group"] == g)
                    for g, n in counts["types"].items()
                )
                / counts["n"]
            )
            sizes[s] = statistics.mean(x["memory"] for x in part)
        lat = [x["seconds"] for x in group if x["seconds"] is not None]
        stats = dict(
            cells=cells,
            index=statistics.mean(cells.values()),
            weighted=statistics.mean(corrected.values()),
            **paired(group, by["none"]),
            invalid=sum(x["invalid"] for x in group),
            memory=statistics.mean(x["memory"] for x in group),
            p50=float(np.percentile(lat, 50)),
            p95=float(np.percentile(lat, 95)),
            tokens=sum(x["input"] + x["output"] for x in group),
        )
        assert (
            abs(stats["gain"] - (stats["index"] - results.get("none", stats)["index"]))
            < 1e-10
        )
        if method in OLD:
            for field, value in stats.items():
                assert value == legacy["methods"][method][field], (
                    method,
                    field,
                    value,
                    legacy["methods"][method][field],
                )
        else:
            audit = read(BASE / "qa" / method / "audit.json")
            for s, x in audit["cells"].items():
                assert abs(x - cells[s]) < 1e-10
        results[method] = dict(**stats, byMemory=sizes)
        print(
            method,
            round(stats["index"], 2),
            [round(x, 2) for x in cells.values()],
            stats["invalid"],
        )
    comparisons = []
    if set(by) == set(ALL):
        for a, b in [
            ("rawrag", "mem0"),
            ("upstream", "rawrag"),
            ("upstream", "mem0"),
            ("mem0", "workspace"),
            ("rawrag", "workspace"),
        ]:
            comparisons.append(dict(a=a, b=b, **paired(by[a], by[b])))
    return results, comparisons


def audit_receipts(method):
    qa = BASE / "qa" / method
    audit = read(qa / "audit.json")
    stats = {}
    for stage in ["infer", "judge"]:
        d = qa / stage
        records = read(d / "manifest.json")["records"]
        keys = [key for x in records for key in x["keys"]]
        reused = attempts = tokens = 0
        for k in set(keys):
            call = read(d / "calls" / (k + ".json"))
            assert (
                digest(call["attempts"]) == call["digest"] and digest(call["spec"]) == k
            )
            if (d / "reuse" / (k + ".json")).is_file():
                reused += 1
                continue
            attempts += len(call["attempts"])
            tokens += sum(
                x.get("usage", {}).get("totalTokens", 0) for x in call["attempts"]
            )
        ref = audit["inference" if stage == "infer" else stage]
        assert len(set(keys)) == ref["unique"] and reused == ref["reused"]
        stats[stage] = dict(
            references=len(keys),
            unique=len(set(keys)),
            reused=reused,
            attempts=attempts,
            tokens=tokens,
        )
    stats["answers"] = read(qa / "answers.json")["digest"]
    stats["scores"] = read(qa / "scores.json")["digest"]
    stats["ledger"] = audit["ledger"]
    stats["contexts"] = {}
    for s in SUITES:
        if s == "locomo":
            continue
        d = BASE / method / s
        rec = read(d / "receipt.json")
        ctx = d / "context.json"
        assert (
            sha(ctx.read_bytes()) if method == "rawrag" else digest(read(ctx))
        ) == rec["context"]
        stats["contexts"][s] = digest(rec)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["controls", "report", "check", "export"])
    stage = parser.parse_args().stage
    data = json.loads(BOARD.read_text()[18:-2])
    legacy = data["mini700"]
    assert read(OUT / "judge-v1/report.json") == legacy
    detail = merge(data, stage == "controls")
    methods, contrasts = summarize(detail, legacy)
    if stage == "controls":
        return
    assert len(detail) == 3500
    for k in ALL:
        assert (
            round(methods[k]["cells"]["locomo"], 2)
            == data["locomo140"]["methods"][k]["accuracy"]
        )
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, list(detail[0]))
    writer.writeheader()
    writer.writerows(detail)
    ledger = output.getvalue().encode()
    report = dict(
        methods=methods,
        pairs=contrasts,
        ledger=sha(ledger),
        panel=legacy["panel"],
        locomo=data["locomo140"]["ledger"],
        inputs={m: audit_receipts(m) for m in EXTRA},
        plan=sha((HERE / "COMPLETE_PLAN.md").read_bytes()),
    )
    dest = BASE / "summary.json"
    public = NOTES / "Mini700-five.csv"
    if stage == "report":
        fixed(dest, report)
        if not public.exists():
            public.write_bytes(ledger)
    assert read(dest) == report and public.read_bytes() == ledger
    if stage == "export":
        data["complete700"] = report
        data["methodNotes"] = collect(data)
        verify_notes(data)
        tmp = BOARD.with_suffix(".tmp")
        tmp.write_text(
            "const CITATIONS = "
            + json.dumps(data, ensure_ascii=False, indent=2)
            + ";\n"
        )
        tmp.replace(BOARD)
    if stage != "report":
        assert data["complete700"] == report
    print("verified", report["ledger"])


if __name__ == "__main__":
    os.umask(0o077)
    if not __debug__:
        raise RuntimeError("checks require assertions")
    main()
