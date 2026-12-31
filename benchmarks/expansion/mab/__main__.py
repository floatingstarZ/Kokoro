"""Offline MAB pilot. No model, service, experiment or leaderboard entry."""

from __future__ import annotations

import argparse
import json
import os
import sys

from .audit import census
from .data import HOME, digest, local, read, save
from .replay import PROFILES, panel_path, pilot, verify_panel
from .scoring import score


def offline(event, _args):
    if event.startswith("socket."):
        raise RuntimeError(f"network disabled: {event}")


def summary(manifest):
    stats = list(manifest["histories"].values())
    return {
        "profile": manifest["profile"],
        "sample": manifest["sample"],
        "questions": manifest["questions"],
        "stores": len(stats),
        "total_writes": sum(s["writes"] for s in stats),
        "o200k_write_tokens": sum(s["write_tokens"] for s in stats),
        "max_write": max(s["largest_write"] for s in stats),
        "over_4096": sum(s["over_4096"] for s in stats),
    }


def main():
    parser = argparse.ArgumentParser(
        prog="python3 -m benchmarks.expansion.mab", description=__doc__
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    audit = sub.add_parser("audit", help="recompute population and source counts")
    audit.add_argument("--project", action="store_true", help="verify old local panels")
    audit.add_argument(
        "--research", action="store_true", help="verify comparison sources and fact witness"
    )
    create = sub.add_parser("pilot", help="make a blind draft under the local pilots directory")
    create.add_argument("name")
    create.add_argument("--seed", default="mab-wiring-v1")
    create.add_argument("--per-source", type=int, default=2)
    create.add_argument("--profile", choices=PROFILES, required=True)
    create.add_argument(
        "--portable",
        action="store_true",
        help="without project LongMemEval exclusions, still exclude old CR",
    )
    verify = sub.add_parser("verify", help="verify and stream the pilot")
    verify.add_argument("name")
    verify.add_argument("--rebuild", action="store_true", help="regenerate and compare every byte")
    judge = sub.add_parser("score", help="grade submissions locally, leave missing judges pending")
    judge.add_argument("name")
    judge.add_argument("submission", help="path relative to MAB private root")
    judge.add_argument("--receipt", help="path relative to MAB private root")
    args = parser.parse_args()
    sys.addaudithook(offline)
    os.umask(0o077)
    if args.cmd == "audit":
        result = census(args.project, args.research)
        out = HOME / "audit" / (digest(result) + ".json")
        save(out, result)
        result = {k: v for k, v in result.items() if k != "by_source"}
        result["audit"] = str(out.relative_to(HOME))
    elif args.cmd == "pilot":
        result = summary(
            pilot(args.name, args.seed, args.per_source, args.profile, not args.portable)
        )
    elif args.cmd == "verify":
        result = summary(verify_panel(panel_path(args.name), args.rebuild))
    else:
        receipt = read(local(HOME / args.receipt)) if args.receipt else None
        out, report = score(panel_path(args.name), read(local(HOME / args.submission)), receipt)
        result = {
            "directory": str(out.relative_to(HOME)),
            "request": report["request"],
            "by_source": report["by_source"],
        }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
