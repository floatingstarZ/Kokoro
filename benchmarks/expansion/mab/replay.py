"""Blind event production and replay. Only trusted orchestration sees future events."""

from __future__ import annotations

import hashlib
import re
import tempfile
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path

from .data import (
    HERE,
    HOME,
    LME,
    REVISION,
    SUM,
    check,
    digest,
    encode,
    file_sha,
    local,
    parse,
    read,
    rows,
    save,
    verify_files,
)
from .protocol import chunks, dated_turns, reader_prompt, time_key, token_count
from .selection import select

PROFILES = ("table6", "asof")
BLIND_FIELDS = ["context", "metadata.source", "questions", "metadata.question_dates"]
JUDGE_FIELDS = [
    "metadata.source",
    "metadata.question_ids",
    "metadata.question_types",
    "metadata.qa_pair_ids",
    "metadata.keypoints",
    "questions",
    "answers",
]
EVENT_FIELDS = {
    "reset": {"op", "user_id"},
    "write": {"op", "seq", "role", "content", "timestamp"},
    "query": {"op", "id", "through", "retrieval", "query", "timestamp"},
}


def panel_path(name):
    check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", name), "bad pilot name")
    return local(HOME / "pilots" / name)


def _id(*parts):
    return digest([REVISION, *parts])[:32]


def _batches(locations, fields):
    wanted = defaultdict(list)
    for split, index, j in locations:
        wanted[split, index].append(j)
    for split, index, row in rows(fields):
        if (split, index) in wanted:
            indices = wanted.pop((split, index))
            check(
                len(set(indices)) == len(indices)
                and all(type(j) is int and 0 <= j < len(row["questions"]) for j in indices),
                "invalid question positions",
            )
            yield split, index, row, indices
    check(not wanted, "missing rows")


def _writes(row, profile):
    if row["metadata"]["source"] == LME and profile == "asof":
        yield from dated_turns(row["context"])
    else:
        for text in chunks(row["context"]):
            yield None, "user", text


def build_events(locations, profile):
    """Emit one fresh store per physical row, never sharing state across sources."""
    check(profile in PROFILES, "unknown replay profile")
    for split, index, row, indices in _batches(locations, BLIND_FIELDS):
        meta = row["metadata"]
        source = meta["source"]
        user_id = _id("store", split, index)
        yield {"op": "reset", "user_id": user_id}
        questions = []
        for j in indices:
            text = row["questions"][j]
            stamp = None
            if source == LME:
                date = meta["question_dates"][j]
                check(text.startswith("Current Date: " + date + ","), "S* timestamp drift")
                stamp = time_key(date)
            questions.append((stamp, j, text))
        if profile == "asof":
            questions.sort()
        stream = iter(_writes(row, profile))
        item = next(stream, None)
        seq = 0
        for stamp, j, text in questions:
            while item is not None and (item[0] is None or item[0] <= stamp):
                seq += 1
                yield {
                    "op": "write",
                    "seq": seq,
                    "timestamp": item[0],
                    "role": item[1],
                    "content": item[2],
                }
                item = next(stream, None)
            check(seq > 0, "no eligible history before question")
            yield {
                "op": "query",
                "id": _id("query", split, index, j),
                "through": seq,
                "timestamp": stamp,
                "retrieval": text,
                "query": reader_prompt(source, text),
            }
        # Unused suffixes of timed histories are intentionally never emitted.


def build_keys(locations):
    keys = {}
    for split, index, row, indices in _batches(locations, JUDGE_FIELDS):
        meta = row["metadata"]
        for j in indices:
            qid = _id("query", split, index, j)
            check(qid not in keys, "question ID collision")
            key = {
                "source": meta["source"],
                "location": [split, index, j],
                "qa_pair_id": meta["qa_pair_ids"][j],
                "gold": row["answers"][j],
                "user_id": _id("store", split, index),
            }
            if meta["source"] == LME:
                key.update(
                    question=row["questions"][j],
                    question_type=meta["question_types"][j],
                    question_id=meta["question_ids"][j],
                )
            elif meta["source"] == SUM:
                key.update(keypoints=meta["keypoints"])
            keys[qid] = key
    return keys


def replay(blind, expected=None):
    """Stream in order. The caller must reset on 'reset' and make each query read-only."""
    path = Path(blind) / "events.jsonl"
    template = read(path.parent / "template.json")
    check(
        set(template) == {"sample", "outputs"}
        and isinstance(template["outputs"], dict)
        and all(v == "" for v in template["outputs"].values()),
        "invalid template",
    )
    sample = template["sample"]
    check(expected is None or expected == sample, "wrong pilot")
    stores, asked = set(), set()
    writes = questions = 0
    last_date = ""
    with path.open("rb") as stream:
        check(hashlib.file_digest(stream, "sha256").hexdigest() == sample, "event hash mismatch")
        stream.seek(0)
        for line in stream:
            event = parse(line)
            op = event["op"]
            check(
                op in EVENT_FIELDS and set(event) == EVENT_FIELDS[op], "unrecognized event fields"
            )
            if op == "reset":
                check(
                    (not stores or questions) and event["user_id"] not in stores, "bad store reset"
                )
                stores.add(event["user_id"])
                writes = questions = 0
                last_date = ""
            elif op == "write":
                writes += 1
                check(
                    stores
                    and event["seq"] == writes
                    and event["role"] in ("user", "assistant")
                    and event["content"].strip(),
                    "bad write",
                )
            else:
                questions += 1
                qid = event["id"]
                check(
                    writes == event["through"] > 0
                    and qid not in asked
                    and qid in template["outputs"]
                    and event["retrieval"].strip()
                    and event["retrieval"] in event["query"],
                    "bad query",
                )
                asked.add(qid)
            # Undated writes in table6 deliberately represent the entire shared context.
            if op == "write" and event["timestamp"] is not None:
                check(event["timestamp"] >= last_date, "unsorted dated writes")
                last_date = event["timestamp"]
            if op == "query" and last_date:
                check(event["timestamp"] >= last_date, "future write in S*")
                last_date = event["timestamp"]
            yield event
    check(questions and asked == template["outputs"].keys(), "incomplete replay")


def write_panel(path, selection, profile):
    """Materialize a draft in a new local directory. No model, retrieval or judge."""
    verify_files()
    blind = local(path / "blind")
    blind.mkdir(mode=0o700)
    private = path / "private"
    histories, outputs = {}, {}
    with (blind / "events.jsonl").open("xb") as stream:
        for event in build_events(selection["locations"], profile):
            stream.write(encode(event) + b"\n")
            if event["op"] == "reset":
                store = event["user_id"]
                stats = histories[store] = {
                    "writes": 0,
                    "questions": 0,
                    "write_tokens": 0,
                    "largest_write": 0,
                    "over_4096": 0,
                }
            elif event["op"] == "write":
                n = token_count(event["content"])
                stats["writes"] += 1
                stats["write_tokens"] += n
                stats["largest_write"] = max(stats["largest_write"], n)
                stats["over_4096"] += int(n > 4096)
            else:
                stats["questions"] += 1
                outputs[event["id"]] = ""
    sample = file_sha(blind / "events.jsonl")
    save(blind / "template.json", {"sample": sample, "outputs": outputs})
    keys = build_keys(selection["locations"])
    check(keys.keys() == outputs.keys(), "blind/grade IDs disagree")
    save(private / "key.json", keys)
    save(private / "selection.json", selection)
    for _ in replay(blind, sample):
        pass
    manifest = {
        "purpose": "pilot-only",
        "sample": sample,
        "profile": profile,
        "questions": len(outputs),
        "histories": histories,
        "files": {str(f.relative_to(path)): file_sha(f) for f in sorted(path.glob("*/*"))},
        "sources": file_sha(HERE / "sources.lock.json"),
        "code": {
            name: file_sha(HERE / name)
            for name in ("data.py", "selection.py", "protocol.py", "replay.py")
        },
        "versions": {lib: version(lib) for lib in ("pyarrow", "nltk", "tiktoken")},
    }
    save(private / "manifest.json", manifest)
    return manifest


def verify_panel(path, rebuild=False):
    local(path)
    manifest = read(local(path / "private/manifest.json"))
    expected = {
        "blind/events.jsonl",
        "blind/template.json",
        "private/selection.json",
        "private/key.json",
    }
    check(
        set(manifest["files"]) == expected
        and {p.name for p in (path / "blind").iterdir()} == {"events.jsonl", "template.json"},
        "unexpected panel files",
    )
    for name, sha in manifest["files"].items():
        check(file_sha(local(path / name)) == sha, "changed panel file: " + name)
    check(
        manifest["purpose"] == "pilot-only"
        and manifest["profile"] in PROFILES
        and manifest["sources"] == file_sha(HERE / "sources.lock.json")
        and manifest["sample"] == manifest["files"]["blind/events.jsonl"],
        "source/sample drift",
    )
    plan = read(path / "private/selection.json")
    check(plan == select(plan["seed"], plan["per_source"], plan["project"]), "selection drift")
    keys = build_keys(plan["locations"])
    check(keys == read(path / "private/key.json"), "key mismatch")
    check(
        {e["id"] for e in replay(path / "blind", manifest["sample"]) if e["op"] == "query"}
        == keys.keys()
        and len(keys) == manifest["questions"],
        "panel mismatch",
    )
    if rebuild:
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            check(
                write_panel(Path(tmp), plan, manifest["profile"]) == manifest,
                "rebuilt manifest differs",
            )
    return manifest


def pilot(name, seed, per_source, profile, project=True):
    dest = panel_path(name)
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    plan = select(seed, per_source, project)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        draft = Path(tmp) / "draft"
        draft.mkdir(mode=0o700)
        manifest = write_panel(draft, plan, profile)
        if dest.exists():
            check(verify_panel(dest) == manifest, "pilot name already used for different content")
        else:
            draft.rename(dest)
    return manifest
