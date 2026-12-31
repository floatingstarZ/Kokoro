"""Recompute denominators and disclosure checks. No retrieval, answers or model calls."""

from __future__ import annotations

import collections
import hashlib
import json

from .data import (
    BASE_GROUPS,
    EXTRA_GROUPS,
    HERE,
    HOME,
    LME,
    LOCK,
    PAPER,
    REC,
    SOURCES,
    SUM,
    check,
    file_sha,
    parse,
    project_file,
    read,
    rows,
    verify_files,
)
from .protocol import dated_turns, time_key
from .scoring import metric, movie_catalog, normalize
from .selection import old_questions, project_ids, question_key, stem

Counter = collections.Counter


def _longmem_reference():
    """Read only the two relevant fields in the checked, line-formatted 265 MB reference."""
    path = project_file(".kokoro/benchmarks/data/2026-12/longmemeval-s/longmemeval_s_cleaned.json")
    indexed = {}
    with path.open(encoding="utf8") as f:
        for line in f:
            if line.startswith('        "question_id":'):
                qid = json.loads(line.partition(":")[2].strip().removesuffix(","))
            elif line.startswith('        "question":'):
                indexed[qid] = json.loads(line.partition(":")[2].strip().removesuffix(","))
    check(len(indexed) == 500, "LongMemEval reference drift")
    return indexed


def _sstar(row, time, lm_items):
    meta = row["metadata"]
    dated = collections.defaultdict(list)
    for stamp, role, text in dated_turns(row["context"]):
        dated[stamp].append((role, text))
        time["turns"] += 1
    time["sessions"] += len(dated)
    lookup = {}
    for stamp, turns in dated.items():
        lookup.setdefault(tuple(turns), stamp)
    for question, date, qid, sessions in zip(
        row["questions"],
        meta["question_dates"],
        meta["question_ids"],
        meta["haystack_sessions"],
        strict=True,
    ):
        check(
            qid not in lm_items and question.startswith("Current Date: " + date + ","), "S* binding"
        )
        lm_items[qid] = question
        cutoff = time_key(date)
        time["later_session"] += int(max(dated) > cutoff)
        time["no_visible_history"] += int(min(dated) > cutoff)
        time["abstention"] += int("_abs" in qid)
        reference = [tuple((t["role"], t["content"]) for t in turns) for turns in sessions]
        time["reference_sessions_found_full"] += int(all(s in lookup for s in reference))
        time["reference_sessions_found_asof"] += int(
            all(s in lookup and lookup[s] <= cutoff for s in reference)
        )


def _fact_counts(cr):
    path = HOME / "audit/official-fact-audit.jsonl"
    check(file_sha(path) == LOCK["mquake"]["witness_sha256"], "changed fact audit")
    counts = collections.defaultdict(Counter)
    seen = set()
    for line in path.read_bytes().splitlines():
        record = parse(line)
        qid = record["qa_pair_id"]
        check(
            qid in cr and qid not in seen and cr[qid][1] == record["gold"], "wrong fact reference"
        )
        seen.add(qid)
        status = (
            "missing_edge"
            if record["missing_edge"] is not None
            else "match"
            if record["latest"] in record["gold"]
            else "different"
        )
        check(status == record["status"], "wrong fact status")
        counts[cr[qid][0]][status] += 1
    check(cr.keys() == seen and len(seen) == 800, "fact audit coverage")
    return dict(counts)


def _overlap(lm_items, legacy):
    project_file("benchmarks/qa.py")
    past = read(project_file(".kokoro/benchmarks/lab/qa/judge/key.json"))
    previous = {r["ref"] for r in past.values() if r["suite"] == "MemoryAgentBench"}
    check(len(previous) == 32 and previous == legacy, "old QA key mismatch")
    long = _longmem_reference()
    check(all(k in long and long[k] in text for k, text in lm_items.items()), "S* overlap drift")
    old = project_ids()
    old["union"] = set().union(*old.values())
    overlaps = {}
    for label, ids in old.items():
        stems = {stem(x) for x in ids}
        overlaps[label] = {
            "previous": len(ids),
            "id_matches": len(ids & lm_items.keys()),
            "stem_matches": sum(stem(k) in stems for k in lm_items),
        }
    return {
        "legacy_cr_rebuilt": len(previous),
        "longmemeval_s_500": len(lm_items),
        "longmemeval_s_subsets": overlaps,
    }


def census(project=False, research=False):
    verify_files(BASE_GROUPS + (EXTRA_GROUPS if research else ()))
    stats = collections.defaultdict(Counter)
    contexts, pairs, questions = {}, {}, {}
    for scope in ("release", "table6"):
        contexts[scope], pairs[scope], questions[scope] = Counter(), Counter(), Counter()
    old = old_questions(list(rows(["questions", "metadata.source"])))
    legacy, cr, lm_items = set(), {}, {}
    time, lm_types, redial = Counter(), Counter(), Counter()
    for split, _, row in rows():
        meta = row["metadata"]
        source = meta["source"]
        n = len(row["questions"])
        check(
            n == len(row["answers"]) == len(meta["qa_pair_ids"]) and n and row["context"],
            "row cardinality",
        )
        check(
            all(q.strip() for q in row["questions"])
            and all(
                refs and all(ref.strip() and normalize(ref) for ref in refs)
                for refs in row["answers"]
            ),
            "invalid question or reference",
        )
        stats[source].update(rows=1, questions=n, context_chars=len(row["context"]))
        context = hashlib.sha256(row["context"].encode()).hexdigest()
        for scope in ("release", "table6") if source in PAPER else ("release",):
            contexts[scope][context] += 1
            pairs[scope].update(meta["qa_pair_ids"])
            questions[scope].update(row["questions"])
        if source == LME:
            _sstar(row, time, lm_items)
            lm_types.update(meta["question_types"])
        if source == SUM:
            check(n == 1 and meta["keypoints"], "missing book keypoints")
            stats[source]["keypoints"] += len(meta["keypoints"])
        if source == REC:
            for refs in row["answers"]:
                check(all(int(x) in movie_catalog()[0] for x in refs), "unknown movie ID")
                redial[str(len(refs))] += 1
        if split == "Conflict_Resolution":
            facts = row["context"].splitlines()[1:]
            check(
                all(line.startswith(f"{k}. ") for k, line in enumerate(facts)), "fact serial drift"
            )
            stats[source]["facts"] = len(facts)
            chosen = sorted(
                range(n), key=lambda j: hashlib.sha256(f"qa-v1/{source}/{j}".encode()).hexdigest()
            )[:4]
            legacy.update(f"{source}/{j}" for j in chosen)
            for j, text in enumerate(row["questions"]):
                cr[meta["qa_pair_ids"][j]] = (source, row["answers"][j])
                stats[source]["legacy_text_matches"] += int(question_key(text) in old)
    check(stats.keys() == SOURCES.keys(), "missing source")
    for source, (_, nr, nq, _) in SOURCES.items():
        check((stats[source]["rows"], stats[source]["questions"]) == (nr, nq), "denominator drift")
    report = {
        "source_lock": file_sha(HERE / "sources.lock.json"),
        "by_source": {
            s: {**stats[s], "metric": metric(s), "table6": s in PAPER, "split": SOURCES[s][0]}
            for s in stats
        },
        "sstar": {**time, "types": dict(lm_types)},
        "redial_gold_counts": dict(redial),
    }
    for scope in contexts:
        included = PAPER if scope == "table6" else SOURCES
        report[scope] = {
            "sources": len(included),
            "rows": sum(contexts[scope].values()),
            "contexts": len(contexts[scope]),
            "questions": sum(pairs[scope].values()),
            "distinct_question_texts": len(questions[scope]),
            "distinct_qa_pair_ids": len(pairs[scope]),
            "nonunique_qa_pair_ids": sum(n > 1 for n in pairs[scope].values()),
            "metric_counts": {
                kind: sum(stats[s]["questions"] for s in included if metric(s) == kind)
                for kind in sorted(set(map(metric, included)))
            },
        }
    if project:
        report["project"] = _overlap(lm_items, legacy)
    if research:
        report["fact_status"] = _fact_counts(cr)
    return report
