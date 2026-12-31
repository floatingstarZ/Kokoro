"""Read-only evidence checks and pinned LongMemEval-S conversion. Python 3.12 stdlib."""

from __future__ import annotations

import ast
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
from functools import cache
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / ".kokoro/benchmarks/expansion/evermemos"
LOCK_BYTES = (HERE / "sources.lock.json").read_bytes()
LOCK_SHA = "06a923e69e1da437378b154d0c2676b69b3e729214aa7995c2ddf5c0862e0dcd"
if hashlib.sha256(LOCK_BYTES).hexdigest() != LOCK_SHA:
    raise ValueError("source lock changed")
LOCK = json.loads(LOCK_BYTES)
LEGACY = LOCK["legacy"]["commit"][:7]
TYPES = (
    "single-session-user", "single-session-assistant", "single-session-preference",
    "multi-session", "knowledge-update", "temporal-reasoning",
)
COUNTS = (70, 56, 30, 133, 78, 133)
ABS = (6, 0, 0, 12, 6, 6)


def local(path: str) -> Path:
    file = DATA / path
    if file.resolve(strict=True) != file or not file.is_file():
        raise ValueError("expected a regular file inside the independent copy")
    return file


def verify(path: str, digest: str) -> Path:
    file = local(path)
    with file.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {path}")
    return file


def legacy_tree(relative: str) -> ast.Module:
    """Verify the exact bytes to be parsed, without importing the upstream package."""
    name = "evaluation/src/" + relative
    digest = LOCK["legacy"]["sha256"][name]
    src = local(f"{LEGACY}/{name}").read_bytes()
    if hashlib.sha256(src).hexdigest() != digest:
        raise ValueError(f"untrusted source: {name}")
    return ast.parse(src, filename=name)


@cache
def _converter():
    # Only these five reviewed functions. No module bodies, imports, or decorators.
    ns = dict(datetime=datetime, timedelta=timedelta, Message=SimpleNamespace,
              Conversation=SimpleNamespace, QAPair=SimpleNamespace)
    for filename, names in (
        ("converters/longmemeval_converter.py",
         {"convert_time_format", "convert_lmeval_s_to_locomo_style"}),
        ("core/loaders.py",
         {"_convert_locomo_conversation", "_convert_locomo_qa_pair", "_parse_locomo_timestamp"}),
    ):
        funcs = [f for f in legacy_tree(filename).body
                 if isinstance(f, ast.FunctionDef) and f.name in names and not f.decorator_list]
        if {f.name for f in funcs} != names:
            raise ValueError("legacy converter changed")
        exec(compile(ast.Module(funcs, []), filename, "exec"), ns)
    return SimpleNamespace(**ns)


def legacy_row(row: dict, index: int = 0):
    """Privileged parity check only. Both the QA labels and literal speaker IDs are retained."""
    if type(index) is not int or index < 0:
        raise ValueError("invalid conversation index")
    api = _converter()
    # The original converter mutates has_answer on every source message.
    item, = api.convert_lmeval_s_to_locomo_style([deepcopy(row)])
    cid = f"longmemeval_{index}"
    conv = api._convert_locomo_conversation(item["conversation"], cid, max_content_length=8000)
    qa = api._convert_locomo_qa_pair(item["qa"][0], cid, 0)
    return conv, qa


def _rows(file: Path):
    """Stream this exact SHA-locked, four-space-indented JSON array, one history at a time."""
    with file.open("rb") as source:
        if source.readline().strip() != b"[":
            raise ValueError("invalid array")
        buf = bytearray()
        for line in source:
            buf.extend(line)
            if line.startswith(b"    }"):
                yield json.loads(buf.rstrip().removesuffix(b","))
                buf.clear()
                if line.strip() == b"}":
                    break
        if buf or source.read().strip() != b"]":
            raise ValueError("incomplete array")


def inspect_data() -> dict:
    pin = LOCK["dataset"]
    file = verify("inputs/" + pin["file"], pin["sha256"])
    if file.stat().st_size != pin["bytes"]:
        raise ValueError("wrong data size")
    counts, abstentions, stats, ids = Counter(), Counter(), Counter(), set()
    for row in _rows(file):
        qid, kind = row["question_id"], row["question_type"]
        if not qid or qid in ids or kind not in TYPES or not row["question"].strip():
            raise ValueError("duplicate ID or invalid question")
        ids.add(qid)
        counts[kind] += 1
        abstentions[kind] += qid.endswith("_abs")
        sessions = row["haystack_sessions"]
        sids = row["haystack_session_ids"]
        targets = set(row["answer_session_ids"])
        dates = [datetime.strptime(t, "%Y/%m/%d (%a) %H:%M") for t in row["haystack_dates"]]
        cutoff = datetime.strptime(row["question_date"], "%Y/%m/%d (%a) %H:%M")
        if not sessions or not targets.issubset(sids):
            raise ValueError("invalid session links")
        stats["repeated_session_id_questions"] += len(sids) != len(set(sids))
        stats["non_string_answers"] += not isinstance(row["answer"], str)
        stats["reversed_order_questions"] += any(a > b for a, b in zip(dates, dates[1:]))
        stats["later_time_questions"] += any(t > cutoff for t in dates)
        stats["later_date_questions"] += any(t.date() > cutoff.date() for t in dates)
        clipped = False
        for turns, sid, stamp in zip(sessions, sids, dates, strict=True):
            stats["sessions"] += 1
            stats["later_time_sessions"] += stamp > cutoff
            stats["later_date_sessions"] += stamp.date() > cutoff.date()
            stats["later_date_target_sessions"] += sid in targets and stamp.date() > cutoff.date()
            for msg in turns:
                if msg["role"] not in ("user", "assistant") or not isinstance(msg["content"], str):
                    raise ValueError("invalid message")
                size = len(msg["content"])
                clipped |= size > 8000
                stats["clipped_messages"] += size > 8000
                stats["characters_removed"] += max(0, size - 8000)
                stats["messages"] += 1
                stats["empty_messages"] += size == 0
                stats["turn_labels_true"] += msg.get("has_answer") is True
                stats["converted_evidence_turns"] += sid in targets
        stats["clipped_questions"] += clipped
    if tuple(counts[k] for k in TYPES) != COUNTS or tuple(abstentions[k] for k in TYPES) != ABS:
        raise ValueError("LongMemEval-S strata mismatch")
    return dict(sha256=pin["sha256"], questions=len(ids), categories=counts,
                abstentions=abstentions, **stats)


def audit() -> dict:
    sources = {}
    for key, directory in (("legacy", LEGACY), ("raw_rag", "raw-rag")):
        pin = LOCK[key]
        for name, sha in pin["sha256"].items():
            verify(f"{directory}/{name}", sha)
        sources[key] = dict(commit=pin["commit"], files_checked=len(pin["sha256"]))
    for name, info in LOCK["papers"].items():
        verify("provenance/" + name, info["sha256"])
    return dict(scope="source hashes and input structure only", lock_sha256=LOCK_SHA,
                papers_checked=len(LOCK["papers"]), **sources, longmemeval_s=inspect_data())


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
