"""Audit as-of boundaries, extension writes and content overlap without reading any answer key."""
# ruff: noqa: E402  # Bind imports to the isolated project and locked reader paths.

from collections import Counter, defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hs900_common import B, D, LOCK, TOTAL, digest, read, save, load_inputs
from benchmarks.expansion.meme import adapter
from benchmarks.expansion.mab import replay


def verify():
    manifest = load_inputs()
    lock = read(LOCK)
    boundaries = read(D / "inputs/boundaries.json")
    assert digest(boundaries) == manifest["boundaries"]
    previous = read(B / "mini700/replay/history.json")
    old_queries = read(B / "mini700/locomo/blind.json")
    delta = Counter()
    shifts = {}
    index = defaultdict(dict)
    links = defaultdict(set)
    samples = {}
    for record in manifest["banks"]:
        s = record["suite"]
        h = read(D / "inputs" / (record["bank"] + ".json"))
        uid = h["user"]
        assert uid not in index[s]
        index[s][uid] = record["bank"]
        for d in h["docs"]:
            assert set(d) == {"document_id", "event_date", "content"}
            if s in ("long", "meme") or (s == "mab" and d["event_date"]):
                seq = json.loads(d["content"])
                assert all(
                    set(t) == {"role", "content"} and t["role"] in ("user", "assistant")
                    for t in seq
                )
                if s == "long":
                    links[digest(seq)].add((uid, d["event_date"]))
        for snap in h["snapshots"]:
            docs = h["docs"][: snap["n"]]
            assert digest(docs) == snap["prefix"]
            for q in snap["queries"]:
                k = q["id"]
                assert set(q) == {"user", "meta", "retrieval", "query", "id"}
                assert (s, k) not in samples
                samples[s, k] = (record["bank"], snap["through"], snap["n"], q)
                if s == "locomo":
                    user, old, new, n = boundaries[s][k]
                    assert (
                        uid == user and old == old_queries[k]["meta"]["query_timestamp"]
                    )
                    assert (
                        old == docs[8]["event_date"]
                        and new == q["meta"]["query_timestamp"]
                    )
                    assert (
                        n == len(docs)
                        and new
                        == max(d["event_date"] for d in docs)
                        == docs[-1]["event_date"]
                    )
                    shifts[user] = dict(
                        old=old,
                        new=new,
                        days=(
                            datetime.fromisoformat(new) - datetime.fromisoformat(old)
                        ).days,
                    )
                if s == "replay":
                    user, end, size = boundaries[s][k]
                    assert user == uid and 0 < end == snap["through"] < size == len(
                        previous[uid]
                    )
                    assert "\n\n".join(d["content"] for d in docs) == "\n\n".join(
                        t[0] for t in previous[uid][:end]
                    )
                    delta[size - end] += 1
    assert len(samples) == 900 and Counter(s for s, k in samples) == TOTAL
    driver = adapter.load_driver(
        B / "expansion/meme/mini900-v1/driver", expected=lock["meme"]["driver"]
    )
    writes = 0
    for ev in driver.events:
        if ev["op"] == "reset":
            turns = []
            n = 0
        elif ev["op"] == "write":
            session = ev["session"]
            turns.extend(
                [
                    [t["content"], t["role"], adapter.timestamp(session["timestamp"])]
                    for t in session["conversation"]
                ]
            )
            n += 1
            writes += 1
        elif ev["op"] == "finalize":
            uid = ev["user"]
            assert turns == driver.history[uid]
        else:
            k = ev["id"]
            bank, through, end, q = samples["meme", k]
            assert q["user"] == uid and through == len(turns) and end == n
            assert q == dict(
                id=k, **{a: b for a, b in driver.blind[k].items() if a != "none"}
            )
            docs = read(D / "inputs" / (bank + ".json"))["docs"][:end]
            assert [
                [t["content"], t["role"], d["event_date"]]
                for d in docs
                for t in json.loads(d["content"])
            ] == turns
    assert writes == 261
    count = Counter()
    texts = set()
    repeats = defaultdict(set)
    for ev in replay.replay(
        replay.panel_path("mini900-v1") / "blind", lock["mab"]["driver"]
    ):
        op = ev["op"]
        count[op] += 1
        if op == "reset":
            source = []
            user = ev["user_id"]
            active = index["mab"][user]
            h = read(D / "inputs" / (active + ".json"))
        elif op == "write":
            source.append((ev["timestamp"], ev["role"], ev["content"]))
        else:
            k = ev["id"]
            bank, through, end, q = samples["mab", k]
            assert (
                bank == active
                and q["user"] == user
                and through == ev["through"] == len(source)
            )
            assert ev["query"] == q["query"] and ev["retrieval"] == q["retrieval"]
            assert q["meta"].get("query_timestamp") == ev["timestamp"]
            texts.add(q["query"])
            repeats[q["query"]].add(bank)
            expanded = []
            for d in h["docs"][:end]:
                if d["event_date"]:
                    assert d["event_date"] <= ev["timestamp"]
                    expanded.extend(
                        (d["event_date"], t["role"], t["content"])
                        for t in json.loads(d["content"])
                    )
                else:
                    expanded.append((None, "user", d["content"]))
            assert source == expanded
    assert count == {"write": 4246, "reset": 24, "query": 56}
    overlap = {}
    for s in ("meme", "mab"):
        pairs = []
        dated = 0
        for bank in index[s].values():
            h = read(D / "inputs" / (bank + ".json"))
            for d in h["docs"]:
                if not d["event_date"]:
                    continue
                seq = json.loads(d["content"])
                sig = digest(seq)
                dated += 1
                if sig in links:
                    pairs.append(
                        (
                            bank,
                            sig,
                            [u for u, t in links[sig]],
                            any(t[:10] == d["event_date"][:10] for u, t in links[sig]),
                        )
                    )
        overlap[s] = dict(
            dated_sessions=dated,
            matched=len(pairs),
            distinct_texts=len({r[1] for r in pairs}),
            matched_date=sum(r[3] for r in pairs),
            core_banks=len({u for r in pairs for u in r[2]}),
            extension_banks=len({r[0] for r in pairs}),
        )
    result = dict(
        manifest=manifest["summary"],
        persona_removed={str(k): n for k, n in delta.items()},
        locomo_dates=shifts,
        extension_overlap=overlap,
        meme_writes=writes,
        mab_events=count,
        unique_mab_prompts=len(texts),
        shared_prompt_across_stores=sum(len(group) > 1 for group in repeats.values()),
    )
    save(D / "audit/scope.json", result)
    print(
        "Verified 900 input boundaries",
        result["extension_overlap"],
        "MAB prompts",
        len(texts),
        "Persona removed",
        min(delta),
        max(delta),
        "LoCoMo shifts",
        min(v["days"] for v in shifts.values()),
        max(v["days"] for v in shifts.values()),
    )


if __name__ == "__main__":
    os.umask(0o077)
    verify()
