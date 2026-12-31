"""Deterministic source metrics and a strictly offline two-stage judge interface."""

from __future__ import annotations

import re
import string
from collections import Counter, defaultdict
from functools import cache, lru_cache
from importlib.metadata import version
from statistics import fmean

from .data import (
    DET,
    HERE,
    LME,
    REC,
    SOURCES,
    SUM,
    check,
    digest,
    file_sha,
    read,
    save,
    verified,
)
from .protocol import judge_prompts
from .replay import verify_panel


def metric(source):
    if source in (LME, SUM, REC):
        return {LME: "judge_binary", SUM: "fluency_x_f1", REC: "recall@5"}[source]
    if source == DET or source.startswith("icl_"):
        return "exact_match"
    check(SOURCES[source][3] in ("ruler_qa", "eventqa", "factconsolidation"), "unknown metric")
    return "substring_exact_match"


def normalize(text):
    text = text.lower().translate(str.maketrans("", "", string.punctuation))
    return " ".join(re.sub(r"\b(?:a|an|the)\b", " ", text).split())


def parse_answer(text):
    tail = re.search(r"Answer:(.*)", text, re.I)
    line = tail[1] if tail else text.partition("\n")[0]
    return re.sub(r"^Answer:", "", line.strip(), flags=re.I).strip()


def _plain_name(value):
    return re.sub(r"\([^()]*\)", "", value)


@cache
def movie_catalog():
    entities = read(verified("dataset", "entity2id.json"))
    titles = {}
    for uri, movie_id in entities.items():
        name = re.sub(r"[_>\-]", " ", uri.rsplit("/", 1)[-1])
        titles[movie_id] = " ".join(_plain_name(name).split())
    check(len(titles) == len(entities) == 31161, "ReDial mapping drift")
    return titles, sorted(set(titles.values()))


@lru_cache(maxsize=4096)
def nearest(name):
    from rapidfuzz import process
    from rapidfuzz.distance import Levenshtein

    # The reference uses list(set(...)), making equally close titles unstable.
    # A sorted list and first-minimum rule resolve ties reproducibly.
    return process.extractOne(
        name, movie_catalog()[1], scorer=Levenshtein.distance, processor=str.lower
    )[0]


def recommendations(text):
    _, marker, listing = text.partition("1.")
    lines = (listing if marker else text.replace(",", "\n")).split("\n")
    for raw in lines[:5]:
        title = re.sub(r"^\d+[.)、]?\s*[-—–]?\s*", "", _plain_name(raw.strip()))
        yield nearest(" ".join(title.split()))


def automatic(source, gold, answer):
    """Gold is the list for this single question. Never pool answers across a row."""
    check(source not in (LME, SUM) and gold and answer.strip(), "requires automatic answer")
    if source == REC:
        titles, _ = movie_catalog()
        top = set(recommendations(answer))
        return sum(titles[int(x)] in top for x in gold) / len(gold)
    parsed = parse_answer(answer)
    forms = [parsed] if source.startswith(("icl_", "eventqa_")) else [answer, parsed]
    references = [normalize(g) for g in gold]
    check(all(references), "empty normalized reference")
    exact = metric(source) == "exact_match"
    return int(
        any(
            (ref == pred if exact else ref in pred)
            for pred in map(normalize, forms)
            for ref in references
        )
    )


def judge_value(key, entry):
    """Use validated per-item counts. No inference or fallback string metric."""
    check(isinstance(entry, dict), "decision must be an object")
    if key["source"] == LME:
        check(set(entry) == {"correct"} and type(entry["correct"]) is bool, "need a boolean")
        return int(entry["correct"])
    check(
        key["source"] == SUM
        and set(entry) == {"fluency", "recall", "precision", "sentence_count"}
        and all(type(n) is int for n in entry.values()),
        "need integer summary counts",
    )
    fluent, n = entry["fluency"], entry["sentence_count"]
    m = len(key["keypoints"])
    check(
        fluent in (0, 1) and 0 <= entry["precision"] <= n and 0 <= entry["recall"] <= m and m > 0,
        "out of range summary counts",
    )
    recall = entry["recall"] / m
    precision = entry["precision"] / n if n else 0
    return fluent * 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def grade(sample, keys, submission, receipt=None):
    check(
        isinstance(submission, dict)
        and set(submission) == {"sample", "outputs"}
        and submission["sample"] == sample,
        "wrong submission or sample",
    )
    outputs = submission["outputs"]
    check(
        isinstance(outputs, dict)
        and outputs.keys() <= keys.keys()
        and all(isinstance(v, str) for v in outputs.values()),
        "unknown ID or malformed output",
    )
    jobs = {
        qid: judge_prompts(key, outputs[qid])
        for qid, key in keys.items()
        if key["source"] in (LME, SUM) and outputs.get(qid, "").strip()
    }
    request = {"sample": sample, "submission": digest(submission), "prompts": jobs}
    decisions = {}
    if receipt is not None:
        check(
            isinstance(receipt, dict)
            and set(receipt) == {"request", "policy", "decisions"}
            and receipt["request"] == digest(request)
            and isinstance(receipt["policy"], str)
            and receipt["policy"].strip(),
            "receipt must identify this request and judge policy",
        )
        decisions = receipt["decisions"]
        check(
            isinstance(decisions, dict) and decisions.keys() <= jobs.keys(), "unexpected decision"
        )
    items = {}
    grouped = defaultdict(list)
    for qid, key in keys.items():
        source = key["source"]
        value = None
        if qid not in outputs:
            state = "missing"
        elif not outputs[qid].strip():
            state = "blank"
        elif qid in jobs and qid not in decisions:
            state = "pending_judge"
        else:
            state = "graded"
            value = (
                judge_value(key, decisions[qid])
                if qid in jobs
                else automatic(source, key["gold"], outputs[qid])
            )
        item = {"state": state, "value": value}
        items[qid] = item
        grouped[source].append(item)
    by_source = {}
    for source, records in grouped.items():
        counts = Counter(r["state"] for r in records)
        by_source[source] = {
            "metric": metric(source),
            "denominator": len(records),
            "states": dict(counts),
            "mean_if_complete": fmean(r["value"] for r in records)
            if counts["graded"] == len(records)
            else None,
        }
    return request, {
        "sample": sample,
        "submission": digest(submission),
        "request": digest(request),
        "receipt": digest(receipt) if receipt is not None else None,
        "policy": receipt["policy"] if receipt is not None else None,
        "scorer": file_sha(HERE / "scoring.py"),
        "by_source": by_source,
        "items": items,
    }


def score(path, submission, receipt=None):
    manifest = verify_panel(path, rebuild=True)
    private = path / "private"
    request, report = grade(manifest["sample"], read(private / "key.json"), submission, receipt)
    report["rapidfuzz"] = version("rapidfuzz")
    report["panel_manifest"] = digest(manifest)
    out = private / "reports" / digest(report)
    save(out / "submission.json", submission)
    save(out / "request.json", request)
    if receipt is not None:
        save(out / "receipt.json", receipt)
    save(out / "report.json", report)
    return out, report
