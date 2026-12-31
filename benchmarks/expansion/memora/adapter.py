"""LongMemEval-S bridge. No client construction, model imports, I/O or scoring."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
import json
import math
from typing import Literal

BatchPolicy = Literal["first_block", "all_blocks"]
Strategy = Literal["prompt", "semantic"]
BLOCK = 32
TOP_K = 30


@dataclass(frozen=True)
class Session:
    at: datetime
    turns: tuple[tuple[str, str], ...]


def _session(at: datetime, turns: list[dict]) -> Session:
    # Allow empty strings: these occur in the cleaned set. Drop all annotations.
    if not isinstance(turns, list) or not turns:
        raise ValueError("expected a nonempty session")
    pairs = tuple((t["role"], t["content"]) for t in turns)
    if any(r not in ("user", "assistant") or not isinstance(c, str) for r, c in pairs):
        raise ValueError("invalid message")
    return Session(at, pairs)


def cleaned_sessions(row: Mapping) -> tuple[Session, ...]:
    """Source order and minute precision, including same-day time inversions."""
    sessions, dates = row["haystack_sessions"], row["haystack_dates"]
    if not sessions or not len(sessions) == len(dates) == len(row["haystack_session_ids"]):
        raise ValueError("unaligned LongMemEval history")
    return tuple(
        _session(datetime.strptime(d, "%Y/%m/%d (%a) %H:%M"), messages)
        for d, messages in zip(dates, sessions, strict=True)
    )


def amb_sessions(
    history: Sequence, documents: Iterable[Mapping], cutoff: str
) -> tuple[Session, ...]:
    """Use public AMB document boundaries only after matching the frozen turns."""
    end = datetime.fromisoformat(cutoff)
    if not end.tzinfo:
        raise ValueError("missing question timezone")
    dated = [(datetime.fromisoformat(d["timestamp"]), d["content"]) for d in documents]
    if not dated or any(not at.tzinfo or at > end for at, _ in dated):
        raise ValueError("missing, unzoned or future AMB history")
    ordered = sorted(dated, key=lambda pair: pair[0])  # stable on equal days
    sessions = []
    i = 0
    for at, content in ordered:
        session = _session(at, json.loads(content))
        for role, text in session.turns:
            if i >= len(history) or tuple(history[i]) != (text, role, at.isoformat()):
                raise ValueError("AMB history mismatch")
            i += 1
        sessions.append(session)
    if i != len(history):
        raise ValueError("unmatched AMB turns")
    return tuple(sessions)


def batches(sessions: Sequence[Session], *, policy: BatchPolicy):
    """Yield chat calls, replacing label-bearing session IDs with ordinals."""
    if policy not in ("first_block", "all_blocks") or not sessions:
        raise ValueError("specify a batch policy and a nonempty history")
    for number, session in enumerate(sessions):
        dt = session.at
        period = "am" if dt.hour < 12 else "pm"
        stamp = f"{dt.hour % 12 or 12}:{dt.minute:02d} {period} on {dt.day} {dt:%B, %Y}"
        for start in range(0, len(session.turns), BLOCK):
            key = f"s{number}" + (f"_{start}" if len(session.turns) > BLOCK else "")
            chunk = session.turns[start : start + BLOCK]
            chat = [{"role": role, "content": text} for role, text in chunk]
            yield chat, {"timestamp": stamp, "segment_index": key}
            if policy == "first_block":
                break  # Pinned MemoraADD.add_memory returns on first success.


def ingest(client, sessions: Sequence[Session], *, policy: BatchPolicy) -> dict[str, int]:
    """Write one isolated history. Supply a fresh per-history MemoraClient."""
    if client.count() != 0:
        raise ValueError("refusing to reuse a nonempty collection")
    written = calls = empty = 0
    for messages, metadata in batches(sessions, policy=policy):
        entries = client.add(messages, type="chat", metadata=metadata)
        if not isinstance(entries, list):
            raise TypeError("invalid add response")
        calls += 1
        written += len(messages)
        empty += not entries
    return {
        "calls": calls,
        "turns": written,
        "empty_adds": empty,
        "omitted": sum(len(s.turns) for s in sessions) - written,
    }


def _by_score(scores: dict):
    return sorted(scores, key=scores.get, reverse=True)


def render(client, hits: Iterable) -> str:
    """Mirror LongMemEval's default hybrid presentation on valid SDK entries."""
    facts, episodes = {}, {}
    for hit in hits:
        if not math.isfinite(hit.score):
            raise ValueError("nonfinite memory score")
        score = round(hit.score, 2)
        key = hit.timestamp, hit.get_memory_value(return_history=True)
        facts[key] = max(score, facts.get(key, score))
        for link in hit.episodic_memory_ids or ():
            episodes[link] = max(score, episodes.get(link, score))

    lines = ["=== Episodes ===\n"] if episodes else []
    for link in _by_score(episodes):
        ep = client.get(link)
        if ep is None:
            raise ValueError("missing linked episode")
        original = ep.get_memory_value(return_history=True, use_original_text=True)
        users = []
        for line in original.split("\n"):
            tag, _, body = line.strip().partition(":")
            if tag.lower() == "user" and body.strip():
                users.append(body.strip())
        text = "\n".join(users) or original
        summary = ep.get_memory_value(return_history=True, use_original_text=False)
        stamp = ep.timestamp if ep.timestamp is not None else "Unknown date"
        lines.append(f"Conversation on {stamp}:\nUser messages: {text}\nSummary: {summary}\n")
    if facts:
        lines.append("\n=== Factual Details ===\n")
        lines.extend(f"{stamp}: {value}" for stamp, value in _by_score(facts))
    return "\n".join(lines)


def context(client, query: str, *, strategy: Strategy = "prompt") -> str:
    """Return the reader's memory string only. Propagate SDK errors to the caller."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("empty retrieval query")
    if strategy == "prompt":
        hits = client.advance_query(query, top_k=TOP_K, query_type="prompt")
    elif strategy == "semantic":
        hits = client.query(
            query, top_k=TOP_K, enable_hybrid_search=True,
            where={"memory_type": {"$eq": "factual"}},
        )
    else:
        raise ValueError("expected prompt or semantic")
    return render(client, hits)
