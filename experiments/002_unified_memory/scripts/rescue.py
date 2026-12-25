"""Real cold fallback only on empty lists, with freshly created synthetic evidence."""

import argparse
import json
import tempfile
from pathlib import Path

from luna_trial import CASES, direct, dump, score, setup, solve


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", required=True)
    ap.add_argument("ranking", type=Path)
    args = ap.parse_args()
    rows = json.loads(args.ranking.read_text())
    missing = [
        i
        for i, (row, case) in enumerate(zip(rows, CASES, strict=True))
        if not row["keys"]
    ]
    if not missing:
        print("No empty queries")
        return
    subset = [CASES[i] for i in missing]
    with tempfile.TemporaryDirectory() as tmp:
        docs = setup(Path(tmp))
        ranked = direct(docs, lambda *_: None, subset)
        answers, seconds = solve(docs, ranked, subset)
        result = score(ranked, answers, subset)
        report = {
            "questions": [i + 1 for i in missing],
            "ranked": ranked,
            "seconds": seconds,
            "results": result,
        }
        print(dump(report))
        with args.ranking.with_suffix(".rescue.json").open("x") as f:
            f.write(dump(report))


if __name__ == "__main__":
    main()
