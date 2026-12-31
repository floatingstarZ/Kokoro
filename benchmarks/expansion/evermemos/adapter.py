"""Offline boundary for the pre-1.0 EverMemOS adapter. No services or model SDKs."""

from dataclasses import dataclass, field
from datetime import datetime
import math


@dataclass
class Message:
    speaker_id: str
    speaker_name: str
    content: str
    timestamp: datetime
    metadata: dict = field(default_factory=dict)


@dataclass
class Conversation:
    conversation_id: str
    messages: list[Message]
    metadata: dict


@dataclass
class Request:
    conversation: Conversation
    query: str
    query_timestamp: datetime  # Local cutoff only. Never included in ADD.


def _time(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("expected an ISO timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("timestamp without offset")
    return stamp


def prepare_blind(history, *, retrieval: str, query_timestamp: str, slot: int = 0) -> Request:
    """Adapt one frozen Mini/AMB LongMemEval history. Use dense, local slots per batch."""
    if type(slot) is not int or slot < 0:
        raise ValueError("invalid index slot")
    if not isinstance(retrieval, str) or not retrieval.strip():
        raise ValueError("empty retrieval query")
    cutoff = _time(query_timestamp)
    conv_id = f"longmemeval_{slot}"
    messages = []
    for item in history:
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            raise ValueError("expected [text, role, ISO time]")
        text, role, raw_time = item
        if role not in ("user", "assistant") or not isinstance(text, str):
            raise ValueError("invalid role or message")
        stamp = _time(raw_time)
        if stamp > cutoff or (messages and stamp < messages[-1].timestamp):
            raise ValueError("future or out-of-order message")
        messages.append(Message(f"{role}_{conv_id}", role, text, stamp))
    if not messages:
        raise ValueError("empty history")
    speakers = {"speaker_a": "user", "speaker_b": "assistant"}
    return Request(Conversation(conv_id, messages, speakers), retrieval, cutoff)


def add_batch(requests: list[Request]) -> list[Conversation]:
    """Only pass histories to add(). The original index builder uses range(num_conv)."""
    if not requests or any(
        req.conversation.conversation_id != f"longmemeval_{i}"
        for i, req in enumerate(requests)
    ):
        raise ValueError("local slots must be 0..N-1 in input order")
    return [req.conversation for req in requests]


def read_context(request: Request, row: dict) -> str:
    """Validate one final search_results.json row and return only native episode text."""
    if not isinstance(row, dict) or set(row) != {
        "query", "conversation_id", "results", "retrieval_metadata"
    }:
        raise ValueError("expected a final legacy search result")
    if row["conversation_id"] != request.conversation.conversation_id or row["query"] != request.query:
        raise ValueError("history or query mismatch")
    meta, hits = row["retrieval_metadata"], row["results"]
    if not isinstance(meta, dict) or "error" in meta:
        raise ValueError("retrieval error")
    if not isinstance(hits, list) or not 1 <= len(hits) <= 10:
        raise ValueError("empty or oversized episode set")
    # An insufficient first round can produce 20 candidates before the adapter takes 10.
    count = meta.get("final_count")
    if type(count) is not int or not 1 <= count <= 20 or min(count, 10) != len(hits):
        raise ValueError("inconsistent candidate count")
    blocks = []
    for hit in hits:
        if not isinstance(hit, dict) or not isinstance(hit.get("metadata"), dict):
            raise ValueError("invalid hit")
        subject = hit["metadata"].get("subject")
        episode, score = hit.get("content"), hit.get("score")
        if not isinstance(subject, str) or not isinstance(episode, str) or not episode.strip():
            raise ValueError("invalid subject or episode")
        if type(score) not in (float, int) or not math.isfinite(score):
            raise ValueError("invalid score")
        blocks.append(f"{subject}: {episode}\n---")
    expected = "Episodes memories for conversation between user and assistant:\n\n    "
    expected += "\n\n".join(blocks) + "\n"
    if meta.get("formatted_context") != expected:
        raise ValueError("context differs from ordered blind episodes")
    return expected


def contexts(requests: dict[str, Request], search_results: list[dict]) -> dict[str, str]:
    """Join by local conversation and exact query. Original IDs stay outside model inputs."""
    add_batch(list(requests.values()))
    pending = {req.conversation.conversation_id: (key, req) for key, req in requests.items()}
    result = {}
    for row in search_results:
        conv = row.get("conversation_id") if isinstance(row, dict) else None
        if not isinstance(conv, str) or conv not in pending:
            raise ValueError("unexpected or duplicate conversation")
        key, req = pending.pop(conv)
        result[key] = read_context(req, row)
    if pending:
        raise ValueError("missing search results")
    return result


def recount(report: dict, categories: dict[str, str]) -> dict:
    """Recount stored legacy labels against a separately frozen ID -> category map."""
    n = len(categories)
    meta = report.get("metadata", {})
    groups = report.get("detailed_results")
    if (
        not n or type(report.get("total_questions")) is not int
        or report["total_questions"] != n or not isinstance(groups, dict)
        or not isinstance(meta, dict) or meta.get("num_runs") != 3
    ):
        raise ValueError("invalid report or denominator")
    keys = ("judgment_1", "judgment_2", "judgment_3")
    pending, counts = dict(categories), [0, 0, 0]
    for group in groups.values():
        if not isinstance(group, list):
            raise ValueError("invalid judgment group")
        for item in group:
            qid = item.get("question_id")
            if qid not in pending or item.get("category") != pending.pop(qid):
                raise ValueError("unexpected, duplicate or misclassified question")
            labels = item.get("llm_judgments")
            if not isinstance(labels, dict) or labels.keys() != set(keys):
                raise ValueError("missing or extra judgments")
            for i, key in enumerate(keys):
                if type(labels[key]) is not bool:
                    raise ValueError("non-boolean judgment")
                counts[i] += labels[key]
    if pending:
        raise ValueError("incomplete judgment set")
    accuracy = sum(counts) / (3 * n)
    if type(report.get("accuracy")) not in (float, int) or not math.isclose(
        report["accuracy"], accuracy, rel_tol=0, abs_tol=1e-12
    ):
        raise ValueError("reported accuracy disagrees with the labels")
    return {"questions": n, "judgments": 3 * n, "correct_by_run": counts, "accuracy": accuracy}
