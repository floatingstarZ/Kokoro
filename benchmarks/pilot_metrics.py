"""Read-only v008 ledger rollup for the exploratory profile and efficiency views."""

import argparse
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import mean, median

BASE = Path(__file__).resolve().parent
DATA = BASE.parent / ".kokoro/benchmarks/matrix"
JS = BASE / "leaderboard/references.js"

# Post-hoc diagnostic slices, not a validated ability mapping. Never impute missing axes.
GROUPS = {
    "Recall": {
        "long": ["single-session-assistant", "single-session-user"],
        "locomo": ["single-hop"],
        "beam": ["information_extraction"],
        "life": ["information-extraction"],
    },
    "Reasoning": {
        "long": ["multi-session"],
        "locomo": ["multi-hop"],
        "beam": ["multi_session_reasoning"],
        "life": ["multi-hop"],
    },
    "Temporal": {
        "long": ["knowledge-update", "temporal-reasoning"],
        "locomo": ["temporal"],
        "beam": ["event_ordering", "temporal_reasoning", "knowledge_update"],
        "life": ["temporal-updating"],
    },
    "Personalization": {
        "long": ["single-session-preference"],
        "replay": ["32k"],
        "beam": ["preference_following"],
    },
    "Experience": {},
}


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def require(condition):
    if not condition:
        raise ValueError("Pilot evidence or derived metrics changed")


def build(matrix):
    ledger = json.loads((DATA / "ledger.json").read_text())
    require(
        digest(ledger) == matrix["ledger"] and ledger.keys() == matrix["panels"].keys()
    )
    slices = {a: [] for a in GROUPS}
    for s, items in ledger.items():
        if s != "replay":
            keys = json.loads((DATA / s / "key.json").read_text())
            require(
                digest(keys) == matrix["panels"][s]["key"]
                and keys.keys() == items.keys()
            )
        for q, item in items.items():
            group = "32k" if s == "replay" else keys[q]["group"]
            assigned = [
                a for a, mapping in GROUPS.items() if group in mapping.get(s, [])
            ]
            require(len(assigned) <= 1)
            if assigned:
                slices[assigned[0]].append(item)
    rows = {}
    for arm, primary in matrix["rows"].items():
        records = [r[arm] for qs in ledger.values() for r in qs.values()]
        times = sorted(r["seconds"] for r in records)
        usage = [r["usage"] for r in records if r["usage"]]
        require(
            len(times) == 68
            and len(usage) == primary["metered"]
            and round(median(times), 2) == primary["p50"]
        )
        require(round(mean(r["mem"] for r in records), 1) == primary["mem"])
        rows[arm] = {
            "p95": round(times[ceil(0.95 * len(times)) - 1], 2),
            "tokens": {
                k: sum(u[k] for u in usage)
                for k in ("input_tokens", "cached_input_tokens", "output_tokens")
            },
            "axes": {
                a: round(100 * mean(x[arm]["score"] for x in values), 2)
                if values
                else None
                for a, values in slices.items()
            },
        }
    return {
        "ledger": matrix["ledger"],
        "groups": GROUPS,
        "counts": {k: len(v) for k, v in slices.items()},
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    catalog = json.loads(
        JS.read_text().removeprefix("const CITATIONS = ").removesuffix(";\n")
    )
    data = build(catalog["matrix"])
    if args.write:
        catalog["pilotMetrics"] = data
        tmp = JS.with_suffix(".pending")
        tmp.write_text(
            "const CITATIONS = "
            + json.dumps(catalog, indent=2, ensure_ascii=False)
            + ";\n"
        )
        tmp.replace(JS)
    require(data == catalog["pilotMetrics"])
    print("Verified", len(data["rows"]), "configurations", data["counts"])
