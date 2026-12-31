"""Additional controls. Run the two retrieval arms first, freeze those outputs,
then run label-informed input interventions in independent cache directories.
"""

import argparse
import json
from pathlib import Path

from audit import job, normalize, panel, score
from legacy import baseline, excerpt, historical
from model import digest, run
from study import ANSWER, PROMPT, turns

from kokoro.memory import adviser, native, retrieval, workspace


def online(q):
    # Newest first, as in native.visible, both speaker roles retained.
    seq = []
    for j, (date, session) in enumerate(zip(q["haystack_dates"], q["haystack_sessions"], strict=True)):
        for m in session:
            if m["role"] in ("user", "assistant") and m["content"].strip():
                seq.append(retrieval.Record(len(seq) + 1, m["content"][:6000], m["role"], date, str(j)))
    return list(reversed(seq[-native.MAX_VISIBLE :]))


def fresh(qs, out, live):
    jobs = {}
    packets = {}
    pools = {}
    for i, q in qs.items():
        src = online(q)
        query = q["question"]
        by_id = {r.id: r for r in src}
        ids = native.rank(workspace.DEFAULT, by_id, retrieval.lexical(src, query), {})
        groups = retrieval.group(ids)
        p, _ = retrieval.packet(src, query, groups)
        packets[i, "fast"] = (p if groups else None, [int(by_id[j].group) for g in groups for j in g])
        pools[i] = [by_id[j] for j in ids[:18]]
        if pools[i]:
            jobs[i] = adviser.ROLE, adviser.observe(query, pools[i]), adviser.SCHEMA
    selected = run(out / "selection", jobs, live=live)
    for i, q in qs.items():
        pool = pools[i]
        answer = selected[i]["output"] if i in selected else dict(slots=[])
        p, tr = adviser.select(answer, pool, q["question"])
        by_id = {r.id: r for r in pool}
        # An unchanged or silent review keeps the fast answer in the live hook.
        packets[i, "review"] = (
            (p, [int(by_id[j].group) for t in tr.values() for j in t["ids"]]) if tr else packets[i, "fast"]
        )
    return packets


def delivered(packets):
    """A timing diagnostic only. If a revision arrives, Main still has the first packet."""
    rows = {}
    for (item, arm), (first, sources) in packets.items():
        if arm != "fast":
            continue
        second, more = packets[item, "review"]
        if not first or not second or first == second:
            rows[item, "delivered"] = (first or second, sources if first else more)
        else:
            rows[item, "delivered"] = (
                [dict(revision=0, **first), dict(revision=1, **second)],
                [*sources, *more],
            )
    return rows


def packet_size(arm, memory):
    if memory is None:
        return 0
    if isinstance(memory, list):
        if arm != "delivered" or [p["revision"] for p in memory] != [0, 1]:
            raise ValueError("invalid pair of revisions")
        return sum(packet_size("one", p) for p in memory)
    slots = memory["candidates"]
    if len(slots) > 3 or (arm != "full" and any(len(v["text"]) > 500 for v in slots.values())):
        raise ValueError("over budget")
    return sum(len(c["text"]) for c in slots.values())


def selectors(qs, out, live, *, rankings=None):
    """Same selector cost and role scope, varying only the source of the pool."""
    pools = {}
    jobs = {}
    for i, q in qs.items():
        src = turns(q["haystack_sessions"], q["haystack_dates"])
        ranking = json.loads(((rankings or out) / "rank" / f"{i}.json").read_text())
        if ranking["corpus_hash"] != digest([vars(r) for r in src]) or ranking["question_hash"] != digest(
            q["question"]
        ):
            raise ValueError("input drift")
        by_id = {r.id: r for r in src}
        for engine in ("lexical", "semantic", "fusion"):
            key = i, engine + "_selected"
            pool = [by_id[j] for j in ranking[engine][:18]]
            pools[key] = pool
            jobs[key] = adviser.ROLE, adviser.observe(q["question"], pool), adviser.SCHEMA
    selected = run(out / "selection", {k: jobs[k] for k in sorted(jobs, key=digest)}, live=live)
    packets = {}
    for key, pool in pools.items():
        packet, trace = adviser.select(selected[key]["output"], pool, qs[key[0]]["question"])
        sessions = {r.id: int(r.group) for r in pool}
        packets[key] = (packet if trace else None, [sessions[j] for s in trace.values() for j in s["ids"]])
    return packets


def diagnostics(qs, v6):
    """Oracle leakage by design. No rank or selection receives labels in the main study."""
    packets = {}
    archive = historical(v6 if v6.is_file() else v6 / "results")
    for i, q in qs.items():
        previous, seen = baseline(archive, i, q, PROMPT)["user"]
        marked = {}
        for j, (date, s) in enumerate(zip(q["haystack_dates"], q["haystack_sessions"], strict=True)):
            selected = [msg["content"] for msg in s if msg.get("has_answer") and msg["role"] == "user"]
            if selected:
                marked[j] = retrieval.Record(j, "\n".join(selected), "user", date, str(j))
        expected = {j for j, s in enumerate(q["haystack_session_ids"]) if s in q["answer_session_ids"]}
        # Some "answer sessions" contain only false turn labels. Do not
        # invent an evidence span for them. Report that mismatch separately.
        if not marked or not set(marked) <= expected:
            raise ValueError("inconsistent evidence labels")
        # A. Same sessions, replace only the excerpts of relevant sessions.
        # Keep every unrelated slot unchanged, same prefix and tail clipping.

        replacement = {}
        for k, j in zip("ABC", seen):
            orig = previous["candidates"][k]
            if j in marked:
                prefix = "[" + marked[j].date + "] "
                replacement[k] = dict(
                    orig, text=prefix + excerpt(marked[j].text, q["question"], 500 - len(prefix))
                )
            else:
                replacement[k] = orig
        packets[i, "marked_seen"] = (dict(candidates=replacement), seen)
        # B. Replace irrelevant slots with missing marked sessions. Group the
        # fourth and fifth source into existing slots when necessary.
        required_first = [j for j in seen if j in marked] + [j for j in marked if j not in seen]
        grouped = retrieval.group(required_first, 3)
        packed = {}
        for k, g in zip("ABC", grouped):
            w = (500 - len(g) + 1) // len(g)
            pieces = []
            for j in g:
                prefix = "[" + marked[j].date + "] "
                pieces.append(prefix + excerpt(marked[j].text, q["question"], w - len(prefix)))
            packed[k] = dict(text="\n".join(pieces), confidence=retrieval.confidence(len(packed) + 1))
        packets[i, "marked_all"] = (dict(candidates=packed), required_first)
        # C. Same marked turns without the display length limit. A reading
        # diagnostic only. Never pool this cost with the equal-budget arms.
        full = {}
        for k, g in zip("ABC", grouped):
            full[k] = dict(
                text="\n".join("[" + marked[j].date + "] " + marked[j].text for j in g),
                confidence=retrieval.confidence(len(full) + 1),
            )
        packets[i, "full"] = (dict(candidates=full), required_first)
    return packets


def evaluate(qs, out, packets, label, live):
    jobs = {}
    sizes = {}
    for (i, arm), (pkt, sessions) in packets.items():
        sizes[i, arm] = packet_size(arm, pkt)
        q = qs[i]
        jobs[i, arm] = (PROMPT, dict(question=q["question"], today=q["question_date"], memory=pkt), ANSWER)
    directory = out / "oracle" if label == "diagnostics" else out
    results = run(directory / "reader", {k: jobs[k] for k in sorted(jobs, key=digest)}, live=live)
    extraction = {k: job(qs[k[0]]["question"], v["output"]["answer"]) for k, v in results.items()}
    norm, _ = normalize(extraction, directory / "normalize", live=live)
    rows = []
    for (i, arm), (pkt, seen) in packets.items():
        q = qs[i]
        result = results[i, arm]
        answer = norm[i, arm]
        if result["output"]["answer"] != answer:
            raise ValueError(("numeric extraction drift", i, arm, result["output"], answer))
        rows.append(
            dict(
                id=i,
                arm=arm,
                answer=answer,
                correct=score(answer, int(q["answer"])),
                sessions=seen,
                covered=set(q["answer_session_ids"]) <= {q["haystack_session_ids"][j] for j in seen},
                chars=sizes[i, arm],
                ref=result["id"],
                seconds=result["seconds"],
            )
        )
    (out / (label + ".json")).write_text(json.dumps(rows, indent=1))
    for arm in sorted({arm for i, arm in jobs}):
        r = [x for x in rows if x["arm"] == arm]
        print(arm, len(r), sum(x["correct"] for x in r), sum(x["covered"] for x in r), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("data", "v6", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--live", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--diagnostics", action="store_true")
    mode.add_argument("--selectors", action="store_true")
    p.add_argument("--repeat", type=int, choices=[2, 3])
    args = p.parse_args()
    if args.repeat and not args.selectors:
        p.error("repeats are for --selectors only")
    qs = panel(args.data)
    if args.selectors:
        root = args.out / f"repeat{args.repeat}" if args.repeat else args.out
        evaluate(qs, root, selectors(qs, root, args.live, rankings=args.out), "selectors", args.live)
    elif args.diagnostics:
        evaluate(qs, args.out, diagnostics(qs, args.v6), "diagnostics", args.live)
    else:
        cold = fresh(qs, args.out, args.live)
        evaluate(qs, args.out, cold, "cold", args.live)
        evaluate(qs, args.out, delivered(cold), "delivery", args.live)
