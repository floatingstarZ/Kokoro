"""Validate the blind QA handoff and score guards, offline after qa.py."""

import json

from check import read, require
from lab_sources import offline
from qa import (
    BEAM,
    MAB,
    OUT,
    PANEL_SHA,
    PERSONA,
    answer,
    beam_evidence,
    build,
    score,
    unique,
)


def verify():
    offline()
    panel, keys = build()
    blind = OUT / "blind"
    require(read(blind / "panel.json") == panel, "blind panel")
    require(
        {p.name for p in blind.iterdir()} == {"panel.json", "template.json"},
        "unexpected files in blind output",
    )
    require(read(OUT / "judge" / "key.json") == keys, "judge drift")
    expected = {PERSONA: 14, MAB: 4, BEAM: 2}
    for suite, n in expected.items():
        groups = {
            q["history"]
            for k, q in panel["questions"].items()
            if keys[k]["suite"] == suite
        }
        require(len(groups) == n, "history groups")
    perfect = {}
    for key, q in panel["questions"].items():
        row = keys[key]
        fields = {"question", "history"}
        h = panel["histories"][q["history"]]
        if row["suite"] == PERSONA:
            fields.add("choices")
            require(set(q["choices"]) == set("ABCD"), "choices")
            perfect[key] = row["gold"]
            turns = h
        elif row["suite"] == MAB:
            perfect[key] = row["gold"][0]
            turns = []
        else:
            require(row["gold"]["rubric"], "missing rubric")
            perfect[key] = "pending"
            turns = [t for session in h for t in session]
        require(set(q) == fields, "unexpected question fields")
        require(
            all(
                set(t) == {"role", "content"} and t["role"] in ("user", "assistant")
                for t in turns
            ),
            "unexpected turn fields",
        )
    full = score(panel, keys, {"sample": PANEL_SHA, "outputs": perfect})
    require(full[MAB]["accuracy"] == full[PERSONA]["accuracy"] == 1, "perfect answers")
    require(
        full[BEAM] == {"status": "ungraded", "valid": 20, "total": 20}, "BEAM grade"
    )
    zero = score(panel, keys, read(blind / "template.json"))
    require(zero[MAB]["correct"] == zero[PERSONA]["correct"] == 0, "empty predictions")
    for bad in (
        {"sample": "wrong", "outputs": {}},
        {"sample": PANEL_SHA, "outputs": {"unknown": "A"}},
    ):
        try:
            score(panel, keys, bad)
        except ValueError:
            continue
        raise AssertionError("accepted invalid input")
    try:
        json.loads('{"id":"A","id":"B"}', object_pairs_hook=unique)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate submission")
    baseline = read(OUT / "baseline.json")
    for key, q in panel["questions"].items():
        require(
            baseline["outputs"][key] == answer(q, panel["histories"][q["history"]]),
            "replay drift",
        )
    observed = score(panel, keys, baseline)
    require(
        observed[MAB]["correct"] == 6 and observed[PERSONA]["correct"] == 2,
        "baseline drift",
    )
    counts, ranks = beam_evidence(panel, keys)
    require(
        counts
        == {"scored": 18, "no_refs": 2, "over_budget": 3, "any@5": 11, "all@5": 5},
        "BEAM retrieval",
    )
    require(
        read(OUT / "beam-retrieval.json")
        == {"sample": PANEL_SHA, "metrics": counts, "rank": ranks},
        "BEAM replay",
    )
    print(
        "OK: 66 QA items, 20 distinct histories, scoring guards, retrieval and rule replay"
    )


if __name__ == "__main__":
    verify()
