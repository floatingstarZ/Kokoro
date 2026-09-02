from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path
import json

from .replay import replay


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kokoro offline intervention replay")
    subparsers = parser.add_subparsers(dest="command", required=True)
    replay_parser = subparsers.add_parser("replay", help="score a labeled JSONL event stream")
    replay_parser.add_argument("path", type=Path)
    replay_parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    rows, metrics = replay(args.path)
    if args.json:
        print(json.dumps({"rows": [asdict(row) for row in rows], "metrics": asdict(metrics)}, default=str, indent=2))
        return
    print("event_id\tpredicted\texpected\tutility\treason")
    for row in rows:
        print(f"{row.event_id}\t{row.predicted}\t{row.expected}\t{row.net_utility:.3f}\t{row.reason}")
    print()
    print(f"samples: {metrics.samples}")
    print(f"exact_accuracy: {metrics.exact_accuracy:.3f}")
    print(f"intervention_precision: {metrics.intervention_precision:.3f}")
    print(f"intervention_recall: {metrics.intervention_recall:.3f}")
    print(f"false_alarms: {metrics.false_alarms}")
    print(f"missed_interventions: {metrics.missed_interventions}")


if __name__ == "__main__":
    main()
