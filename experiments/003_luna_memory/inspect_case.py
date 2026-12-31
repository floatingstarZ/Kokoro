"""Inspect delivered text for a single case, or export just the panel's positions. Offline only."""

import argparse
import json
from pathlib import Path

from audit import PUBLIC, panel, read, unique
from legacy import ARCHIVE, baseline, historical
from model import digest, run
from study import ANSWER, PROMPT, turns

from kokoro.memory import adviser


def evidence(item, q, out, repeat=1):
    """Replay the selector from a frozen pool. Do not send labels or IDs to any model."""
    query = q["question"]
    docs = turns(q["haystack_sessions"], q["haystack_dates"])
    rank = json.loads((out / "rank" / (item + ".json")).read_text())
    if digest([vars(r) for r in docs]) != rank["corpus_hash"] or digest(query) != rank["question_hash"]:
        raise ValueError("corpus drift")
    by_id = {row.id: row for row in docs}
    pool = [by_id[j] for j in rank["fusion"][:18]]
    cache = out if repeat == 1 else out / f"repeat{repeat}"
    selected = run(cache / "selection", {item: (adviser.ROLE, adviser.observe(query, pool), adviser.SCHEMA)})[
        item
    ]
    pkt, trace = adviser.select(selected["output"], pool, query)
    if not trace:
        pkt = None
    packets = {"luna": pkt}
    old = baseline(historical(ARCHIVE), item, q, PROMPT)
    for arm in ["mixed", "user"] if repeat == 1 else ["user"]:
        packets[arm] = old[arm][0]
    jobs = {
        arm: (PROMPT, dict(question=query, today=q["question_date"], memory=value), ANSWER)
        for arm, value in packets.items()
    }
    reader = run(cache / "reader", jobs)
    rows = unique([r for r in json.loads((cache / "paired.json").read_text()) if r["id"] == item], "arm")
    for arm, v in reader.items():
        if rows[arm]["ref"] != v["id"] or rows[arm]["answer"] != v["output"]["answer"]:
            raise ValueError("incorrect answer link")
    # Join positions and labels retrospectively. All source indexes start at 0.
    pos = [
        (j, k)
        for j, s in enumerate(q["haystack_sessions"])
        for k, m in enumerate(s)
        if m["role"] == "user" and m["content"].strip()
    ]
    origins = {k: [pos[r - 1] for r in v["ids"]] for k, v in trace.items()}
    marked = [
        (j, k) for j, s in enumerate(q["haystack_sessions"]) for k, m in enumerate(s) if m.get("has_answer")
    ]
    visible = {}
    for arm, pkt in packets.items():
        text = [v["text"] for v in pkt["candidates"].values()] if pkt else []
        visible[arm] = [
            (j, k)
            for j, k in marked
            if any(q["haystack_sessions"][j][k]["content"].strip() in t for t in text)
        ]
    return dict(
        id=item,
        question=query,
        question_date=q["question_date"],
        packets=packets,
        outputs={k: v["output"] for k, v in reader.items()},
        selection=selected["output"],
        initial_sessions=old["user"][1],
        luna_positions=origins,
        marked=marked,
        intact=visible,
        expected=int(q["answer"]),
    )


def positions(queries, results):
    """Retain source positions separately from article text, AFTER answering."""
    rows = {}
    for item, query in queries.items():
        record = evidence(item, query, results)
        marked = sorted(set(record["marked"]))
        rows[item] = dict(
            marked=marked,
            luna=sorted({pos for group in record["luna_positions"].values() for pos in group}),
            intact=record["intact"],
            marked_sessions=sorted({i for i, _ in marked}),
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("item", nargs="?")
    parser.add_argument("--positions", action="store_true", help="export first round positions, no text")
    parser.add_argument("--repeat", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--public", type=Path)
    a = parser.parse_args()
    if a.positions:
        if a.item or a.public or a.repeat != 1:
            parser.error("--positions takes only the dataset and results directory")
        spans = positions(panel(a.data), a.results)
        (a.results / "spans.json").write_text(json.dumps(spans, indent=1))
        raise SystemExit
    if not a.item:
        parser.error("supply a question ID or --positions")
    q = panel(a.data)[a.item]
    details = evidence(a.item, q, a.results, a.repeat)
    if a.public:
        public = unique(
            [r for r in map(json.loads, read(a.public, PUBLIC).splitlines()) if r["split"] == "S"], "item_id"
        )
        details["released_prediction"] = public[a.item]["prediction"]
    print(json.dumps(details, ensure_ascii=False, indent=2))
