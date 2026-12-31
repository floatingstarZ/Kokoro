"""Check fixed Mini700 sample, including a post-freeze archival sensitivity check."""

import json
from collections import Counter
from statistics import mean

from full_cost import verify_templates
from mini700_data import (
    HERE,
    LAB,
    LOCK,
    OUT,
    SUITES,
    blob,
    digest,
    fixed,
    group,
    pick,
    read,
    require,
    sha,
)


def sample_check():
    lock = read(LOCK)
    old = read(LAB / "alignment/manifest.json")
    for f, h in lock["sources"].items():
        p = HERE / f if (HERE / f).exists() else HERE.parent / "src/kokoro/memory" / f
        require(sha(p.read_bytes()) == h, "source drift " + f)
    require(
        verify_templates()
        == json.loads((HERE / "leaderboard/references.js").read_text()[18:-2])[
            "fullCost"
        ]["templates"],
        "templates",
    )
    summary = {}
    for s in SUITES:
        cfg = lock["panels"][s]
        qs, ref = blob(cfg["refs"][0]["path"])
        require(ref == cfg["refs"][0], "source")
        dev = set(old["panels"][s]["ids"])
        rows, facts = pick(s, qs, dev)
        ids = set(cfg["ids"])
        require(
            all(facts[k] == cfg[k] for k in facts) and not ids & dev, "sample drift"
        )
        raw, rr = blob(cfg["refs"][2]["path"])
        require(rr == cfg["refs"][2], "archive")
        ar = raw["results"]
        scores = {
            x["query_id"]: x["score"] if s == "beam" else int(x["correct"]) for x in ar
        }
        require(len(scores) == len(qs) and ids <= scores.keys(), "archive coverage")
        mini = 100 * mean(scores[k] for k in ids)
        full = 100 * mean(scores.values())
        blind = read(OUT / s / "blind.json")
        gold = read(OUT / s / "gold.json")
        require(set(blind) == set(gold) == ids and digest(gold) == cfg["gold"], "join")
        for q in rows:
            k = q["id"]
            c = blind[k]
            require(
                c["query"] == q["query"]
                and c["user"] == q["user_id"]
                and c["group"] == group(q),
                "query",
            )
            require(
                c["none"] == ""
                and c["retrieval"] == (q["meta"].get("retrieval_query") or q["query"]),
                "retrieval",
            )
            require(
                gold[k]["answers"] == q["gold_answers"]
                and gold[k]["meta"] == q["meta"],
                "gold",
            )
            require(
                not set(c["meta"]) - {"speaker_a", "speaker_b", "query_timestamp"},
                "unexpected reader meta",
            )
        cases = {
            k: {a: b for a, b in c.items() if a != "trace"} for k, c in blind.items()
        }
        require(digest(cases) == cfg["blind"], "evidence changed")
        counts = Counter(group(q) for q in qs)
        quota = Counter(group(q) for q in rows)
        require(counts == cfg["counts"] and quota == cfg["quota"], "quota")
        errors = [100 * abs(v / len(qs) - quota[g] / 140) for g, v in counts.items()]
        summary[s] = dict(
            n=len(qs),
            types=counts,
            mini=quota,
            maxGap=max(errors),
            histories=cfg["sampleUsers"],
            shared=cfg["shared"],
            original=full,
            subset=mini,
            delta=mini - full,
        )
        print(
            s,
            len(qs),
            len(rows),
            round(max(errors), 3),
            round(full, 2),
            round(mini, 2),
            round(mini - full, 2),
        )
    fixed(OUT / "sample.json", summary)
    return summary


if __name__ == "__main__":
    sample_check()
