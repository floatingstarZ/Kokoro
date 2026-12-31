"""Local evidence selection shared by the native hook and the offline paired study."""

import fcntl
import hashlib
import math
import unicodedata
from collections import Counter
from contextlib import nullcontext
from dataclasses import dataclass

from kokoro.core.long_memory import terms

STOP = set(
    "my a an was were did how many much what have i you me for on at of to from do is we by the in are it if and with be that this had as which can please".split()
)
ROLES = {"user": "user", "assistant": "assistant", "B": "belief", "I": "intent"}


@dataclass(frozen=True)
class Record:
    id: int
    text: str
    role: str
    date: str
    group: str


def tokens(s):
    return terms(unicodedata.normalize("NFKC", s)) - STOP


def lexical(records, query, limit=24, *, cache=None):
    """Use a fresh index for offline runs, incremental indexes only for one owner.
    A digest detects replaced rows after recovery. Never read quotations from the index.
    """
    from agentrecall import Memory

    keys = sorted(tokens(query), key=lambda w: (-len(w), w))[:64]
    if not records or not keys:
        return []
    lock = nullcontext(None)
    if cache is not None:
        guard = cache.with_suffix(".lock")
        if cache.is_symlink() or guard.is_symlink() or cache.parent.is_symlink():
            raise ValueError("invalid index path")
        lock = guard.open("a")
    with lock as handle:
        if handle is not None:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with Memory(cache or ":memory:", embeddings=False) as memory:
            # On long histories a ubiquitous Chinese bigram can match
            # thousands of rows for each token. Prefer discriminating keys.
            large = len(records) > 1024
            freq = Counter()
            focus = set(keys)
            known = set()
            pending = {r.id: r.text for r in records}
            if cache is not None:
                for old in memory.all():
                    i = old.metadata.get("source")
                    if (
                        type(i) == int
                        and i in pending
                        and old.metadata.get("sha") == hashlib.sha256(pending[i].encode()).hexdigest()
                    ):
                        if large:
                            freq.update(focus.intersection(old.content.split()))
                        known.add(i)
                        del pending[i]
                    else:
                        memory.delete(old.id)
            # unicode61 treats a whole Chinese sentence as one word. Index a
            # segmented view and keep the authoritative bodies in the ledger.
            rows = []
            for i, text in pending.items():
                view = " ".join(sorted(tokens(text)))
                if view:
                    meta = dict(source=i)
                    if cache is not None:
                        meta["sha"] = hashlib.sha256(text.encode()).hexdigest()
                    if large:
                        freq.update(focus.intersection(view.split()))
                    rows.append(dict(content=view, metadata=meta))
                    known.add(i)
            if rows:
                memory.add_many(rows)
            if not known:
                return []
            if large and freq:
                keys = sorted((k for k in keys if freq[k]), key=freq.get)
                keys = [k for k in keys if freq[k] * 5 <= len(known)][:16] or keys[:1]
            result = memory.search(" ".join(keys), k=limit, importance_weight=0, recency_weight=0)
            return [x.record.metadata["source"] for x in result if x.record.metadata["source"] in known]


def fuse(lists, k=8):
    scores = Counter()
    for ids in lists:
        for n, i in enumerate(dict.fromkeys(ids), 1):
            scores[i] += 1 / (k + n)
    return [i for i, _ in scores.most_common()]


def clip(text, query, budget):
    """Verbatim window including ellipses. Never synthesize a quote or a date."""
    text = text.strip()
    if len(text) <= budget:
        return text
    focus = tokens(query)
    w = budget - 2
    starts = sorted(set(range(0, len(text) - w + 1, max(1, w // 4))) | {len(text) - w})
    i = max(starts, key=lambda j: len(tokens(text[j : j + w]) & focus))
    return ("…" if i else "") + text[i : i + w] + ("…" if i + w < len(text) else "")


def evidence(record, query, budget=500):
    prefix = f"[{record.date[:24]} {ROLES[record.role]}] "
    return prefix + clip(record.text, query, budget - len(prefix))


def confidence(rank):
    """Transparent rank prior. Not a calibrated probability of truth."""
    return round(1 / (1 + math.sqrt(rank)), 5)


def packet(records, query, groups, *, overrides=None):
    """Build at most three slots. Grouping retains each contributor in the private trace."""
    by_id = {r.id: r for r in records}
    ids = [i for g in groups for i in g]
    if (
        len(groups) > 3
        or len(set(ids)) != len(ids)
        or any(not 1 <= len(g) <= 3 for g in groups)
        or any(type(i) != int or i not in by_id for i in ids)
    ):
        raise ValueError("invalid source selection")
    result = {}
    trace = {}
    for j, g in enumerate(groups):
        slot = "ABC"[j]
        width = (500 - (len(g) - 1)) // len(g)
        text = "\n".join(evidence(by_id[i], query, width) for i in g)
        score = confidence(j + 1)
        proposed = (overrides or {}).get(slot)
        if proposed is not None:
            value, reason = proposed
            if (
                type(value) not in (int, float)
                or not 0 <= value <= 1
                or not isinstance(reason, str)
                or not reason.strip()
                or len(reason) > 180
            ):
                raise ValueError("invalid confidence adjustment")
        result[slot] = dict(text=text, confidence=score if proposed is None else value)
        trace[slot] = dict(ids=g, code_score=score, reason=reason if proposed is not None else "")
    return dict(candidates=result), trace


def group(ids, width=1):
    """Round robin keeps the first three hits in separate, independently rateable slots."""
    return [ids[i : width * 3 : 3] for i in range(min(len(ids), 3))]
