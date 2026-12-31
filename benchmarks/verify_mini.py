"""Check sample identity, stable retrieval, excluded rows and metric failure semantics."""

import sys
from pathlib import Path

from check import HERE, read, require
from mini import METHODS, MINI_SIZES, OUT, L, S, materialize, score, version


def main(path):
    panels = materialize()
    require(version(panels) == read(HERE / "mini-v1.lock.json"), "sample drift")
    seen = set(read(HERE.parent / "experiments/003_luna_memory/panel.json"))
    require(not seen.intersection(panels[S]), "old panel")
    require(len({key.split("/")[0] for key in panels[L]}) == 5, "history grouping")
    for s in MINI_SIZES:
        results = read(path / "scores.json")[s]
        expected = {
            r["key"]: r for r in read(OUT / (s + ".json")) if r["key"] in panels[s]
        }
        require(
            len(expected) == len(results) == MINI_SIZES[s]
            and {r["key"] for r in results} == expected.keys(),
            "coverage",
        )
        for row in results:
            original = expected[row["key"]]
            require(
                row["targets"] == original["targets"] and row["targets"], "label drift"
            )
            for m in METHODS:
                require(
                    "error" not in row["methods"][m]
                    and row["methods"][m]["rank"] == original["methods"][m]["rank"],
                    "ranking drift",
                )
    test = [
        {"kind": "x", "targets": [0, 1], "methods": {m: {"rank": [1]} for m in METHODS}}
    ]
    require(not any(score(S, test, {"x": 1}).values()), "partial credit")
    require(all(score(S, test, {"x": 1}, True).values()), "any hit")
    test[0]["targets"] = []
    try:
        score(S, test, {"x": 1})
    except ValueError:
        print(
            "OK: frozen panels, 324 matching rankings, All/Any and empty-target guard"
        )
    else:
        raise AssertionError("empty gold counted")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
