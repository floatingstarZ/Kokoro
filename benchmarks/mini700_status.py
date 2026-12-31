"""Read-only progress and per-question trace viewer."""

import argparse
import json
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / ".kokoro/benchmarks/mini700"


def load(p):
    return json.loads(p.read_text())


def status(folder):
    file = folder / "manifest.json"
    if not file.exists():
        print(folder.name, "not started")
        return
    manifest = load(file)
    calls = {k for r in manifest["records"] for k in r["keys"]}
    stats = Counter()
    for f in (folder / "calls").glob("*.json"):
        if f.stem not in calls:
            raise ValueError("unlinked call")
        attempts = load(f)["attempts"]
        last = attempts[-1]
        stats["ok"] += last["status"] == "ok"
        stats["exhausted"] += len(attempts) == 2 and last["status"] != "ok"
        stats["tokens"] += last.get("usage", {}).get("totalTokens", 0)
        stats["failed_attempts"] += sum(a["status"] != "ok" for a in attempts)
    ticks = folder / "throughput.jsonl"
    if ticks.exists():
        history = [
            json.loads(x) for x in ticks.read_text().splitlines() if x.endswith("}")
        ]
        if history:
            stats["last_window_limit"] = history[-1]["limit"]
            stats["peak_limit"] = max(r["limit"] for r in history)
    print(
        folder.name,
        dict(
            total=len(calls),
            remaining=len(calls) - stats["ok"] - stats["exhausted"],
            **stats,
        ),
    )


def inspect(s, k, judge):
    case = load(BASE / s / "blind.json")[k]
    print(case["query"])
    for folder in [BASE / "inference", judge]:
        if not (folder / "manifest.json").exists():
            continue
        rows = load(folder / "manifest.json")["records"]
        for r in rows:
            if r["suite"] != s or r["id"] != k:
                continue
            print(folder.name, r["arm"])
            if folder.name == "inference":
                print("memory tokens", r["memory"], "context sha256", r["context"])
                if r["arm"] == "workspace":
                    print(case["workspace"])
            if "score" in r:
                print("automatic", r["score"])
            for key in r["keys"]:
                path = folder / "calls" / (key + ".json")
                print(key)
                if not path.exists():
                    print("pending")
                    continue
                for t in load(path)["attempts"]:
                    output = t.get("output", {})
                    print(
                        t["status"],
                        {a: b for a, b in output.items() if a != "reasoning"},
                        t["wall"],
                        "s",
                    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["inspect", "status"])
    p.add_argument(
        "suite", nargs="?", choices=["long", "locomo", "replay", "beam", "life"]
    )
    p.add_argument("qid", nargs="?")
    p.add_argument("--revision", default="v1")
    args = p.parse_args()
    if not args.revision.isalnum():
        p.error("revision must be alphanumeric")
    j = BASE / ("judge-" + args.revision)
    if args.mode == "status":
        status(BASE / "inference")
        status(j)
        for f in [BASE / "answers.json", j / "scores.json"]:
            if f.exists():
                print(f.name, load(f)["digest"])
    elif args.qid is not None:
        inspect(args.suite, args.qid, j)
    else:
        p.error("inspect requires suite and qid")
