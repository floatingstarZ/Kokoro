"""Minimal historical KoKoRo v0.6 session ranker and extractive display.
The archived question and ledger never enter the ranker together with any labels.
"""

import hashlib
import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path

ARCHIVE = Path(__file__).with_name("historical.json")

STOP = set(
    "i you the our my me to is a those be their has not an could about are can for of in if from and it on how please that have this do with as at by was just what we should or would will where when which your send get out up any some there into think going".split()
)


def words(s):
    out = []
    for w in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", unicodedata.normalize("NFKC", s).lower()):
        if w.isascii() or len(w) == 1:
            out.append(w)
        else:
            out.extend(w[i : i + 2] for i in range(len(w) - 1))
    return out


def prepare(s):
    # Keep readable originals separately. Add a bilingual tokenization view to every index.
    return (
        s + " " + " ".join(w for w in words(s) if not w.isascii()) if re.search("[\u3400-\u9fff]", s) else s
    )


def excerpt(s, q, limit=500):
    if len(s) <= limit:
        return s
    focus = set(words(q)) - STOP
    chunks = [
        (s[j : j + limit - 2], j)
        for j in sorted(set(range(0, len(s) - limit + 2, max(1, limit // 3))) | {len(s) - limit + 2})
    ]
    t, j = max(chunks, key=lambda pair: (len(focus & set(words(pair[0]))), pair[1]))
    return ("…" if j else "") + t + ("…" if j + len(t) < len(s) else "")


def relevance(rank, helpful=0, rated=0):
    # Four pseudo-observations; this is a prior, not a calibrated probability.
    return round((helpful + 4 / (1 + math.sqrt(rank))) / (rated + 4), 5)


def historical(path):
    """Old numerical predictions only. Retain hashes, never export histories."""
    if path.is_file():
        return json.loads(path.read_text())
    result = {}
    for row in json.loads((path / "replication.json").read_text()):
        i = row["id"]
        if i in result:
            raise ValueError("duplicate ID")
        sample = dict(sessions=list(row["sessions"].values()))
        for arm in ("mixed", "user"):
            r = json.loads((path / "replication" / f"{i}_{arm}.json").read_text())
            sample[arm] = dict(value=r["output"]["answer"], old=row[arm], input_hash=r["input_hash"])
        result[i] = sample
    if result != json.loads(ARCHIVE.read_text()):
        raise ValueError("wrong v0.6 archive")
    return result


def select(full, query):
    terms = words(query)
    keys = list(dict.fromkeys(w for w in terms if w not in STOP))[:64] or terms[:32]
    match = " OR ".join('"' + w + '"' for w in keys)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(body,tokenize='porter unicode61')")
        db.executemany("INSERT INTO docs(body) VALUES(?)", [(prepare(s),) for s in full])
        rows = [
            (i - 1, -bm)
            for i, bm in db.execute(
                "SELECT rowid,bm25(docs) FROM docs WHERE docs MATCH ? ORDER BY 2,1 LIMIT 100", (match,)
            )
        ]
    tokens = [words(text) for text in full]
    df = Counter(w for ts in tokens for w in set(ts))
    weights = {w: math.log((len(full) + 1) / (df[w] + 1)) for w in keys}
    pairs = set(zip(keys, keys[1:]))

    def rank(row):
        i, base = row
        t = [w for w in tokens[i] if w not in STOP]
        rare = sum(weights[w] ** 1.5 for w in keys if w in t)
        pair = sum(weights[a] + weights[b] for a, b in sorted(pairs.intersection(zip(t, t[1:]))))
        return base + 0.32 * rare + 0.85 * pair

    return [i for i, _ in sorted(rows, key=rank, reverse=True)[:40]]


def build(query, dates, sessions):
    full = ["\n".join(t["role"] + ": " + t["content"] for t in s) for s in sessions]
    user = [[t["content"] for t in s if t["role"] == "user"] for s in sessions]
    order = [i for i in select(full, query) if user[i]][:3]
    df = Counter(w for rows in user for w in set(words("\n".join(rows))))
    weight = {w: math.log((len(full) + 1) / (df[w] + 1)) for w in set(words(query)) - STOP}

    def pack(lines):
        def rank(j):
            return sum(weight[w] for w in sorted(set(words(lines[j])) & weight.keys()))

        selected = []
        size = 0
        for j in sorted(range(len(lines)), key=rank, reverse=True):
            if size >= 880:
                break
            snippet = excerpt(lines[j], query, 899 - size)
            selected.append((j, snippet))
            size += len(snippet) + 1
        return "\n".join(text for _, text in sorted(selected))

    packets = {}
    for arm in ("mixed", "user"):
        c = {}
        for n, j in enumerate(order):
            prefix = "[" + dates[j] + "] "
            body = full[j] if arm == "mixed" else pack(user[j])
            c["ABC"[n]] = dict(
                text=prefix + excerpt(body, query, 500 - len(prefix)), confidence=relevance(n + 1)
            )
        packets[arm] = (dict(candidates=c), order)
    return packets


def baseline(archive, i, q, prompt):
    packets = build(q["question"], q["haystack_dates"], q["haystack_sessions"])
    for arm, (packet, selected) in packets.items():
        payload = dict(question=q["question"], today=q["question_date"], memory=packet)
        encoded = (prompt + "\n" + json.dumps(payload, ensure_ascii=False)).encode()
        if (
            hashlib.sha256(encoded).hexdigest() != archive[i][arm]["input_hash"]
            or selected != archive[i]["sessions"]
        ):
            raise ValueError(f"historical input drift {i} {arm}")
    return packets
