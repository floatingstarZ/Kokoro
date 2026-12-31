"""Join scored predictions only. Safe offline run with the Python standard library."""

import argparse
import json
from collections import Counter
from math import comb
from pathlib import Path
from statistics import mean, median

from audit import PANEL, score, unique
from legacy import ARCHIVE
from model import MODEL, digest

HISTORY = ("mixed", "user", "public")
ARMS = {
    "paired": ("mixed", "user", "lexical", "semantic", "fusion", "packed", "luna"),
    "cold": ("fast", "review"),
    "delivery": ("delivered",),
    "diagnostics": ("marked_seen", "marked_all", "full"),
    "repeat2/paired": ("user", "luna"),
    "repeat3/paired": ("user", "luna"),
    "selectors": ("lexical_selected", "semantic_selected", "fusion_selected"),
    "repeat2/selectors": ("lexical_selected", "semantic_selected", "fusion_selected"),
    "repeat3/selectors": ("lexical_selected", "semantic_selected", "fusion_selected"),
}


def paired(a, b):
    """Positive discordance is b right, a wrong. Two-sided exact McNemar."""
    if set(a) != set(b) or not a:
        raise ValueError("unpaired predictions")
    cells = Counter((a[i], b[i]) for i in a)
    w, l = cells[0, 1], cells[1, 0]
    n = w + l
    p = min(1, 2 * sum(comb(n, k) for k in range(min(w, l) + 1)) / 2**n)
    return dict(
        wins=w,
        losses=l,
        both=cells[1, 1],
        neither=cells[0, 0],
        difference=w - l,
        p=round(p, 6),
        improved=[i for i in a if b[i] > a[i]],
        regressed=[i for i in a if b[i] < a[i]],
    )


def load(path):
    return json.loads(path.read_text())


def evidence_counts(spans, audit, answers):
    """Separate selecting a source, displaying the entire utterance, and getting an answer right."""
    if set(spans) != set(audit):
        raise ValueError("missing evidence positions")
    intact = Counter()
    missing = {}
    total = hits = complete = correct = 0
    for item, row in spans.items():
        marked = {tuple(p) for p in row["marked"]}
        selected = {tuple(p) for p in row["luna"]}
        required = set(audit[item]["required"])
        sessions = {j for j, _ in marked}
        if not marked or not sessions <= required or sorted(sessions) != row["marked_sessions"]:
            raise ValueError("incorrect labelled positions")
        if {j for j, _ in selected} != set(answers[item]["sessions"]):
            raise ValueError("incorrect selected positions")
        if sessions != required:
            missing[item] = sorted(required - sessions)
        total += len(marked)
        hits += len(marked & selected)
        if marked <= selected:
            complete += 1
            correct += answers[item]["correct"]
        for arm in ("mixed", "user", "luna"):
            visible = {tuple(p) for p in row["intact"][arm]}
            if not visible <= marked:
                raise ValueError("unknown visible position")
            intact[arm] += len(visible)
    return dict(
        marked=total,
        selected=hits,
        complete=complete,
        complete_correct=correct,
        intact=dict(intact),
        sessions_without_span=missing,
    )


def assess(results, with_selectors=True):
    ids = json.loads(PANEL.read_text())
    audit = unique(load(results / "audit.json"), "id")
    if set(ids) != set(audit) or len(ids) != 34:
        raise ValueError("incorrect panel")
    by_arm = {}
    for arm in HISTORY:
        old = {}
        for i in ids:
            row = audit[i]
            item = row[arm]
            if item["correct"] != score(item["value"], row["gold"]):
                raise ValueError("incorrect archived verdict")
            old[i] = item["correct"]
        by_arm["old_" + arm] = old
    predictions = {}
    metrics = {}
    for name, arms in ARMS.items():
        if name.endswith("selectors") and not with_selectors:
            continue
        data = load(results / (name + ".json"))
        if len(data) != len(ids) * len(arms):
            raise ValueError("incorrect arm size")
        for arm in arms:
            group = unique([x for x in data if x["arm"] == arm], "id")
            if set(group) != set(ids):
                raise ValueError("unmatched IDs")
            label = name.split("/")[0] + "_" + arm if "/" in name else arm
            for i, r in group.items():
                if score(r["answer"], audit[i]["gold"]) != r["correct"]:
                    raise ValueError("incorrect verdict")
                limit = 3000 if arm == "delivered" else 1500
                if arm != "full" and not 0 <= r["chars"] <= limit:
                    raise ValueError("over budget")
                if (set(audit[i]["required"]) <= set(r["sessions"])) != r["covered"]:
                    raise ValueError("invalid coverage")
            predictions[label] = group
            by_arm[label] = {i: group[i]["correct"] for i in ids}
            metrics[label] = dict(
                correct=sum(by_arm[label].values()),
                covered=sum(r["covered"] for r in group.values()),
                abstained=sum(r["answer"] is None for r in group.values()),
                chars=round(mean(r["chars"] for r in group.values()), 1),
                reader_seconds=round(median(r["seconds"] for r in group.values()), 3),
            )
    if with_selectors:
        for i in ids:
            for prefix in ("", "repeat2_", "repeat3_"):
                if (
                    predictions[prefix + "fusion_selected"][i]["ref"]
                    != predictions[prefix + "luna"][i]["ref"]
                ):
                    raise ValueError("different fusion reference")
    for i in ids:
        if (
            predictions["user"][i]["sessions"] != audit[i]["selected"]
            or predictions["mixed"][i]["sessions"] != audit[i]["selected"]
        ):
            raise ValueError("different session order")
    comparisons = [
        ("old_mixed", "old_user"),
        ("old_user", "old_public"),
        ("user", "luna"),
        ("fusion", "luna"),
        ("packed", "luna"),
        ("fast", "review"),
        ("fast", "delivered"),
        ("review", "delivered"),
        ("user", "marked_seen"),
        ("user", "marked_all"),
        ("marked_seen", "marked_all"),
        ("marked_all", "full"),
        ("old_user", "luna"),
        ("luna", "old_public"),
        ("old_user", "user"),
        ("old_mixed", "mixed"),
        ("repeat2_user", "repeat2_luna"),
        ("repeat3_user", "repeat3_luna"),
    ]
    if with_selectors:
        for prefix in ("", "repeat2_", "repeat3_"):
            comparisons.extend(
                [
                    (prefix + "lexical_selected", prefix + "luna"),
                    (prefix + "semantic_selected", prefix + "luna"),
                ]
            )
    differences = {a + "->" + b: paired(by_arm[a], by_arm[b]) for a, b in comparisons}
    archive = {
        k: dict(
            original=sum(x[k]["old"] for x in audit.values()),
            new=sum(by_arm["old_" + k].values()),
            changed=[i for i in ids if audit[i][k]["old"] != by_arm["old_" + k][i]],
        )
        for k in HISTORY
    }
    groups = {}
    for i in ids:
        a = audit[i]
        for key in (a["kind"], "over" if a["over_budget"] else "hit" if a["covered"] else "miss"):
            groups.setdefault(key, []).append(i)
    breakdown = {
        name: dict(n=len(items), **{k: sum(v[i] for i in items) for k, v in by_arm.items()})
        for name, items in groups.items()
    }
    positions = evidence_counts(load(results / "spans.json"), audit, predictions["luna"])
    return (
        dict(
            n=len(ids), audit=archive, arms=metrics, paired=differences, breakdown=breakdown, spans=positions
        ),
        audit,
        predictions,
    )


def cached_output(directory, ref):
    if len(ref) != 64 or any(c not in "0123456789abcdef" for c in ref):
        raise ValueError("invalid key")
    obj = load(directory / (ref + ".json"))
    if obj["id"] != ref or obj["model"] != MODEL or digest(obj["output"]) != obj["checksum"]:
        raise ValueError("incorrect cached output")
    return obj["output"]


def verify_cache(results, predictions):
    """Verify numeric receipts. The original inputs are also needed to bind each hash to its text."""
    archive = load(ARCHIVE)
    for record in load(results / "audit.json"):
        old = archive[record["id"]]
        if record["selected"] != old["sessions"]:
            raise ValueError("incorrect archived sessions")
        for arm in HISTORY:
            item = record[arm]
            if arm != "public" and (
                item["value"] != old[arm]["value"]
                or item["old"] != old[arm]["old"]
                or item["answer_hash"] != digest(old[arm]["value"])
            ):
                raise ValueError("incorrect archived answer")
            if item["reference"] != "literal":
                extracted = cached_output(results / "normalize", item["reference"])
                if extracted != {"value": item["value"]}:
                    raise ValueError("incorrect normalized answer")
    for arm, rows in predictions.items():
        root = results
        if arm.startswith("repeat"):
            root /= arm.split("_")[0]
        if arm in ARMS["diagnostics"]:
            root /= "oracle"
        for row in rows.values():
            answer = cached_output(root / "reader", row["ref"])["answer"]
            if type(answer) is not type(row["answer"]) or answer != row["answer"]:
                raise ValueError("incorrect cached output")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("results", type=Path)
    p.add_argument("--verify-cache", action="store_true")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    result, audit, predictions = assess(args.results)
    if args.verify_cache:
        verify_cache(args.results, predictions)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2) + "\n")
    for arm, entry in result["audit"].items():
        print(arm, entry)
    for arm, row in result["arms"].items():
        print(arm, row["correct"], row["covered"], row["abstained"])
    print("evidence", result["spans"])
    for key, diff in result["paired"].items():
        print(key, diff["wins"], diff["losses"], diff["p"])
