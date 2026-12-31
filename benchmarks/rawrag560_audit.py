"""Recompute ranks from saved embeddings/logits and rebuild the reader text independently."""

import argparse
import hashlib
import json
import math
import socket
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median

import ijson
import numpy as np

HERE = Path(__file__).absolute().parent
ROOT = HERE.parent / ".kokoro/benchmarks"
BASE = ROOT / "complete/rawrag"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def safe(path):
    check(path.resolve() == path and path.is_relative_to(HERE.parent), "unsafe path")
    return path


def filehash(path):
    with safe(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(safe(path).read_bytes())


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def prevent_internet(event, args):
    if event == "socket.connect" and args[0].family in (
        socket.AF_INET,
        socket.AF_INET6,
    ):
        raise PermissionError("offline")


def panel(suite, spec):
    src = ROOT / "mini700" / suite
    blind = src / "blind.json"
    history = src / "history.json"
    check([filehash(blind), filehash(history)] == spec["blind_history"], "wrong source")
    fields = defaultdict(dict)
    with safe(blind).open("rb") as f:
        for path, event, val in ijson.parse(f):
            q, _, attr = path.partition(".")
            if event == "string" and attr in (
                "retrieval",
                "user",
                "meta.query_timestamp",
            ):
                fields[q][attr] = val
    return fields, read(history)


def reconstruct(suite, items, cutoffs):
    speakers = {"long": ("user", "assistant"), "life": ("", "")}
    a, b = speakers.get(suite, ("User", "Assistant"))
    header = f"Conversation ID: history\nSpeaker A: {a}\nSpeaker B: {b}\n\n"
    turns = []
    offsets = []
    starts = []
    pos = len(header)
    for i, (text, role, stamp) in enumerate(items):
        who = role
        day = "unknown date"
        if suite == "replay":
            prefix, text = text.split("] ", 1)
            who = prefix[1:].capitalize()
            check(who in ("System", "User", "Assistant"), "persona role")
        elif suite == "beam":
            prefix, tail = text.split("] ", 1)
            who, text = tail.split(": ", 1)
            tags = prefix[1:].split(" | ")
            check(tags[-1] == f"Turn {i}" and who.lower() == role, "beam role")
            if len(tags) == 2:
                day = datetime.strptime(tags[0], "%B-%d-%Y").strftime("%Y-%m-%d")
            text = "[" + tags[-1] + "] " + text
        elif suite == "life":
            prefix, tail = text.split("] ", 1)
            stamp, event = prefix[1:].split(" | ", 1)
            who, text = tail.split(": ", 1)
            text = "[" + event + "] " + text
        if stamp:
            when = datetime.fromisoformat(stamp)
            check(cutoffs and when <= min(cutoffs), "visibility")
            day = when.date().isoformat()
        line = f"[{day}] {who}: {text}"
        starts.append(pos)
        pos += len(line)
        offsets.append(pos)
        pos += 1
        turns.append(line)
    return header, turns, starts, offsets


def windows(suite, history, cutoffs, index, enc):
    header, turns, starts, ends = reconstruct(suite, history, cutoffs)
    text = header + "\n".join(turns)
    check(fingerprint(text) == index["doc"], "serialization mismatch")
    ids = enc.encode_ordinary(text)
    decoded, offset = enc.decode_with_offsets(ids)
    check(decoded == text, "tokenizer mismatch")
    offset.append(len(text))
    intervals = []
    for i in range(math.ceil(max(0, len(ids) - 256) / 224) + 1):
        left = 224 * i
        right = min(len(ids), left + 256)
        first = bisect_right(ends, offset[left])
        last = bisect_left(starts, offset[right])
        check(first < last, "empty turn range")
        intervals.append((left, right, first, last))
    check(len(intervals) == index["count"], "window count")
    return header, turns, intervals


def evidence(record, matrix, parts, stats):
    header, turns, spans = parts
    query = np.asarray(record["embedding"], dtype=np.float64)
    norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(query)
    vals = np.divide(matrix @ query, norms, out=np.zeros(len(matrix)), where=norms > 0)
    ranking = record["ranking"]
    n = min(len(matrix), 128)
    check(len(ranking) == len(record["scores"]) == n, "candidate count")
    ordered = sorted(ranking, key=lambda x: x["embedding_rank"])
    indices = np.asarray([r["chunk_index"] for r in ordered])
    check(
        len(set(indices)) == n and min(indices) >= 0 and max(indices) < len(matrix),
        "invalid source",
    )
    check(
        np.allclose(vals[indices], np.sort(vals)[::-1][:n], rtol=0, atol=1e-10),
        "dense mismatch",
    )
    positions = sorted(range(n), key=lambda j: -record["scores"][j])
    used = set()
    displayed = []
    for i, rec in enumerate(ranking):
        j = positions[i]
        k = indices[j]
        check(
            rec["chunk_index"] == k
            and rec["embedding_rank"] == j + 1
            and rec["rerank_rank"] == i + 1,
            "rank mismatch",
        )
        check(
            rec["rerank_score"] == record["scores"][j]
            and math.isfinite(rec["rerank_score"])
            and abs(rec["similarity_score"] - vals[k]) < 1e-10,
            "score mismatch",
        )
        coords = spans[k]
        check(
            tuple(
                rec[key]
                for key in ("start_token", "end_token", "start_turn", "end_turn")
            )
            == coords,
            "span mismatch",
        )
        if i >= 15:
            continue
        first, last = coords[2:]
        body = (header if k == 0 or first == 0 else "") + "\n".join(turns[first:last])
        displayed.append(
            f"Memory {i + 1} (chunk={k}, similarity={rec['similarity_score']:.6f}, rerank={rec['rerank_score']}):\n"
            + body
        )
        which = set(range(first, last))
        stats["turns_shown"] += len(which)
        stats["repeated_turns"] += len(used & which)
        used.update(which)
    stats["pair_truncations"] += record["pair_truncations"]
    stats["candidate_pairs"] += n
    stats["potential_pairs"] += len(matrix)
    stats["exhaustive"] += n == len(matrix)
    stats["changed_first"] += positions[0] != 0
    return "\n\n".join(displayed)


def audit(suite):
    dest = safe(BASE / suite)
    spec = read(dest / "spec.json")
    receipt = read(dest / "receipt.json")
    check(
        fingerprint(spec) == receipt["spec"] and spec["suite"] == suite, "config drift"
    )
    check(
        all(filehash(HERE.parent / k) == v for k, v in spec["files"].items()),
        "code drift",
    )
    check(filehash(dest / "context.json") == receipt["context"], "output drift")
    rows, data = panel(suite, spec)
    contexts = read(dest / "context.json")
    check(
        contexts.keys() == rows.keys() == receipt["rows"].keys() and len(rows) == 140,
        "coverage",
    )
    groups = defaultdict(list)
    for q, r in rows.items():
        groups[r["user"]].append(q)
    check(
        set(data) == set(groups)
        and set(receipt["indices"]) == {fingerprint(u) for u in data},
        "group drift",
    )
    import tiktoken

    enc = tiktoken.get_encoding("cl100k_base")
    budget = tiktoken.get_encoding("o200k_base")
    lens = []
    stats = Counter()
    times = Counter()
    seen = set()
    for user, questions in groups.items():
        key = fingerprint(user)
        folder = safe(dest / key)
        index = read(folder / "index.json")
        check(
            receipt["indices"][key] == index
            and index["spec"] == fingerprint([receipt["spec"], key, index["doc"]]),
            "index config",
        )
        check(filehash(folder / "vectors.npy") == index["vectors"], "vector drift")
        matrix = np.load(safe(folder / "vectors.npy"), allow_pickle=False).astype(
            np.float64
        )
        check(
            matrix.shape == (index["count"], 384) and np.isfinite(matrix).all(),
            "matrix shape",
        )
        cutoffs = [
            datetime.fromisoformat(rows[q]["meta.query_timestamp"])
            for q in questions
            if "meta.query_timestamp" in rows[q]
        ]
        parts = windows(suite, data[user], cutoffs, index, enc)
        stats["windows"] += len(matrix)
        times["index"] += index["seconds"]
        for q in questions:
            row = rows[q]
            ref = receipt["rows"][q]
            query_hash = fingerprint(row["retrieval"])
            path = folder / (query_hash + ".json")
            check(
                ref["row"] == str(path.relative_to(dest))
                and filehash(path) == ref["sha256"],
                "row mapping",
            )
            item = read(path)
            record = item["record"]
            check(
                item["sha256"] == fingerprint(record)
                and record["spec"] == index["spec"]
                and record["query"] == query_hash,
                "row identity",
            )
            check(ref["candidates"] == len(record["scores"]), "row size")
            native = evidence(record, matrix, parts, stats)
            check(
                native == contexts[q] and fingerprint(native) == ref["context_sha"],
                "text mismatch",
            )
            n = len(budget.encode_ordinary(native))
            check(n == ref["o200k"], "budget mismatch")
            lens.append(n)
            if path not in seen:
                times["rerank"] += record["rerank_seconds"]
                times["lookup"] += record["dense_seconds"]
                stats["scored_pairs"] += len(record["scores"])
                seen.add(path)
    report = {
        "suite": suite,
        "audit_source": filehash(HERE / "rawrag560_audit.py"),
        "context": receipt["context"],
        "receipt": filehash(dest / "receipt.json"),
        "questions": len(rows),
        "histories": len(groups),
        "unique_searches": len(seen),
        "counts": dict(stats),
        "seconds": dict(times),
        "tokens_o200k": {
            "minimum": min(lens),
            "maximum": max(lens),
            "mean": mean(lens),
            "median": median(lens),
            "above_4096": sum(n > 4096 for n in lens),
            "above_128k": sum(n > 128000 for n in lens),
        },
    }
    path = safe(dest / "audit.json")
    if path.exists():
        check(read(path) == report, "audit drift")
    else:
        path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    sys.addaudithook(prevent_internet)
    sys.path.append(str(safe(ROOT / "codex-lab/env/lib/python3.12/site-packages")))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suites", choices=["long", "life", "replay", "beam"], nargs="+")
    for s in parser.parse_args().suites:
        audit(s)
