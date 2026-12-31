"""Materialize two offline, blind matrix-v1 chat panels using verified AMB blobs."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime

from codex_amb import LAB, REPO, SHA, blob, check, index

CONFIG = {
    "long": ("longmemeval", "s", "hindsight", "question_type", 500, 2),
    "locomo": ("locomo", "locomo10", "locomo-hindsight", "category", 1540, 3),
}
SLICE = 1600
CHUNK = re.compile(r" · chunk: longmemeval-s-u[A-Za-z0-9_-]+(?=_$)", re.MULTILINE)
FORBIDDEN = re.compile(
    r"(_answer_|_abs\b| · chunk:|longmemeval-s-u|gold_ids|gold_answers|judge_reason|query_id|question_type|has_answer|conv-\d+_(?:q|session_))"
)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def select(suite, pool, group, n):
    groups = defaultdict(list)
    for k, row in pool.items():
        groups[row["meta"][group]].append(k)
    picked = []
    for g in sorted(groups):
        first, others, seen = [], [], set()
        for k in sorted(groups[g], key=lambda x: digest(f"matrix-v1/{suite}/{x}")):
            user = pool[k]["user_id"]
            (others if user in seen else first).append(k)
            seen.add(user)
        picked.extend((first + others)[:n])
    check(len(picked) == 12, "sample size")
    return picked, {g: len(groups[g]) for g in sorted(groups)}


def rubric(suite, group, k):
    if suite == "locomo":
        return (
            "Use AMB's generous topic match. Accept relative or reformatted times referring to the same period. "
            "Accept uncertainty when the reference indicates missing information."
        )
    if k.endswith("_abs"):
        return "The response should acknowledge insufficient information."
    if group == "single-session-preference":
        return "Accept correct recall and use of personal information. Covering every point is unnecessary."
    if group == "knowledge-update":
        return "Require the updated answer. Earlier information may also be included."
    rule = "Accept a complete equivalent answer or all steps needed to obtain it. Reject incomplete subsets."
    if group == "temporal-reasoning":
        rule += (
            " Accept off-by-one errors in counts of time units such as days or weeks."
        )
    return rule


def clean_context(raw, k):
    check(raw.strip(), "empty context")
    ids = []

    def remove(m):
        line = raw[raw.rfind("\n", 0, m.start()) + 1 : m.start()]
        check(
            line.startswith(("_mentioned:", "_occurred:")) and "mentioned:" in line,
            "unrecognized chunk metadata",
        )
        check(
            m[0].startswith(f" · chunk: longmemeval-s-u{k}_"),
            "unexpected history in chunk",
        )
        ids.append((m.start(), m.end(), m[0]))
        return ""

    clean = CHUNK.sub(remove, raw)
    restored = clean
    for pos, _, part in ids:
        restored = restored[:pos] + part + restored[pos:]
    check(restored == raw, "non-metadata content changed")
    check(
        k not in clean and not FORBIDDEN.search(clean), f"possible context leakage {k}"
    )
    return clean, Counter(
        {
            "removed": len(ids),
            "answer": sum("_answer_" in t for _, _, t in ids),
            "abs": sum("_abs" in t for _, _, t in ids),
        }
    )


def history(suite, docs, cut):
    lines = []
    turns = 0
    for d in docs:
        ts = d["timestamp"]
        check(datetime.fromisoformat(ts) <= cut, "future doc")
        for t in json.loads(d["content"]):
            if suite == "long":
                speaker, text = t["role"], t["content"]
            else:
                speaker, text = t["speaker"], t["text"]
                if t.get("blip_caption"):
                    text += f" [image caption: {t['blip_caption']}]"
            check(speaker and isinstance(text, str) and text.strip(), "empty turn")
            turns += 1
            for i in range(0, len(text), SLICE):
                lines.append(f"[{ts}] {speaker}: {text[i : i + SLICE]}")
    check(lines, "empty history")
    return lines, turns


def check_quotes(context, bank):
    """Match quoted turns (including truncated tails) against this user's own bank."""
    turns = [t for doc in bank for t in json.loads(doc["content"])]
    complete = {json.dumps(t, sort_keys=True) for t in turns}
    literal = {json.dumps(t, ensure_ascii=False) for t in turns}
    for line in context.splitlines():
        if not line.startswith("> "):
            continue
        quote = line[2:].strip()
        try:
            parsed = json.loads(quote)
        except json.JSONDecodeError:
            check(quote.startswith("[{"), "unknown quote type")
            fragments = re.split(r'(?<=\}), (?=\{"(?:speaker|role)":)', quote[1:])
            for part in fragments:
                check(any(t.startswith(part) for t in literal), "foreign quote prefix")
        else:
            check(
                all(json.dumps(t, sort_keys=True) in complete for t in parsed),
                "foreign quote",
            )


def build(suite):
    dataset, split, provider, group, size, n = CONFIG[suite]
    qs, qref = blob(f"data/{dataset}/{split}/queries.json.gz")
    docs, dref = blob(f"data/{dataset}/{split}/documents.json.gz")
    output, href = blob(
        f"outputs/{dataset}/{provider}/rag/{split}.json.gz", provider + ".gz"
    )
    pool = index(qs, "id")
    results = index(output["results"], "query_id")
    check(len(pool) == size and pool.keys() == results.keys(), "population mismatch")
    check(
        output["memory_provider"] == "hindsight"
        and output["mode"] == "rag"
        and output["oracle"] is False,
        "wrong provider",
    )
    for k, q in pool.items():
        check(
            q["query"] == results[k]["query"]
            and q["gold_answers"] == results[k]["gold_answers"],
            "mismatched query or key",
        )
    by_user = defaultdict(list)
    for doc in docs:
        by_user[doc["user_id"]].append(doc)

    def timestamp(doc):
        return datetime.fromisoformat(doc["timestamp"])

    for bank in by_user.values():
        bank.sort(key=timestamp)
    if suite == "locomo":
        for bank in by_user.values():
            sessions = [int(doc["id"].rsplit("_", 1)[-1]) for doc in bank]
            check(sessions == list(range(1, len(bank) + 1)), "session order")
        for row in pool.values():
            check(
                row["meta"]["query_timestamp"]
                == by_user[row["user_id"]][8]["timestamp"],
                "cached timing changed",
            )
    picked, counts = select(suite, pool, group, n)
    blind, key, audit = {}, {}, {}
    masks = Counter()
    for k in picked:
        q = pool[k]
        query = q["query"]
        uid = q["user_id"]
        bank = by_user[uid]
        check(len(index(bank, "id")) == len(bank), "duplicate document")
        reported = q["meta"]["query_timestamp"]
        cut = (
            timestamp(bank[-1])
            if suite == "locomo"
            else datetime.fromisoformat(reported)
        )
        question = (
            query
            if suite == "locomo"
            else f"Question date: {cut.date().isoformat()}\n{query}"
        )
        lines, turns = history(suite, bank, cut)
        check(
            all(k not in l and not FORBIDDEN.search(l) for l in [question, *lines]),
            f"possible input leakage {k}",
        )
        raw = results[k]["context"]
        context, masked = clean_context(raw, k)
        check_quotes(context, bank)
        masks.update(masked)
        blind[k] = {
            "query": query,
            "question": question,
            "history": lines,
            "context": context,
        }
        g = q["meta"][group]
        (gold,) = q["gold_answers"]
        key[k] = {
            "gold": f"{gold}\nScoring guidance: {rubric(suite, g, k)}",
            "group": g,
            "cluster": uid,
        }
        audit[k] = {
            "reported_question_time": reported,
            "effective_cutoff": cut.isoformat(),
            "first_doc": bank[0]["timestamp"],
            "last_doc": bank[-1]["timestamp"],
            "documents": len(bank),
            "turns": turns,
            "units": len(lines),
            "history_sha256": digest(json.dumps(lines, ensure_ascii=False)),
            "raw_context_sha256": digest(raw),
            "context_sha256": digest(context),
            "masked_chunks": dict(masked),
        }
    base = LAB / "matrix" / suite
    base.mkdir(parents=True, exist_ok=True)

    def save(name, record):
        data = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        path = base / name
        if path.exists():
            check(
                path.read_bytes() == data.encode(),
                f"refusing to overwrite a different {path}",
            )
        else:
            path.write_bytes(data.encode())
        return digest(data)

    files = {
        name: save(name, record)
        for name, record in (("blind.json", blind), ("key.json", key))
    }
    receipt = {
        "suite": suite,
        "source": REPO,
        "revision": SHA,
        "inputs": [qref, dref, href],
        "population": size,
        "groups": counts,
        "selection": "matrix-v1/"
        + suite
        + "/<qid> sha256 ascending per group, distinct histories first",
        "per_group": n,
        "n": len(picked),
        "clusters": len({r["cluster"] for r in key.values()}),
        "max_chars_per_turn_fragment": SLICE,
        "history_scope": "all user_id documents in chronological order",
        "timing": "final conversation session, disregarding stale query timestamp"
        if suite == "locomo"
        else "reported query time",
        "replay": "AMB Hindsight non-oracle RAG, chunk ID metadata stripped if present, all other text preserved (round-trip checked)",
        "masked_chunks": dict(masks),
        "files_sha256": files,
        "rows": audit,
    }
    print(suite, receipt["clusters"], masks, save("receipt.json", receipt))


if __name__ == "__main__":
    for suite in CONFIG:
        build(suite)
