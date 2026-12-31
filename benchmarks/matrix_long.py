"""Build the 12-question BEAM 100K / LifeBench EN panels using AMB's public artifacts."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from codex_amb import LAB, REPO, SHA, blob, check, index

SOURCES = {
    "beam": ("beam/100k", "beam/hindsight/single-query/100k", 400, 170),
    "life": ("lifebench/en", "lifebench/hindsight/rag/en", 2003, 3605),
}
TURN = re.compile(r"(?m)^\[(?:[^\n\]]*? \| )?Turn (\d+)\] (?:User|Assistant): ")
LABEL = re.compile(
    r"\b(?:gold_ids|gold_answers|question_category|query_id|why_unanswerable|rubric_scores|judge_score)\b",
    re.IGNORECASE,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def group(suite, row):
    return row["meta"]["question_category" if suite == "beam" else "category"]


def sample(suite, rows):
    groups = defaultdict(list)
    for row in rows:
        groups[group(suite, row)].append(row)
    seen = set()
    selected = []
    while len(selected) < 12:
        check(any(groups.values()), "population too small")
        for name in sorted(groups):
            if not groups[name]:
                continue
            picked = min(
                groups[name],
                key=lambda row: (
                    row["user_id"] in seen,
                    digest(f"matrix-v1/{suite}/{row['id']}".encode()),
                ),
            )
            groups[name].remove(picked)
            selected.append(picked)
            seen.add(picked["user_id"])
            if len(selected) == 12:
                break
    return selected


def histories(suite, docs):
    by_user = defaultdict(list)
    dates = {}
    for doc in docs:
        user = doc["user_id"]
        history = by_user[user]
        content = doc["content"]
        if suite == "beam":
            turns = list(TURN.finditer(content))
            check(turns and turns[0].start() == 0, "unexpected BEAM preamble")
            for i, tag in enumerate(turns):
                check(int(tag[1]) == len(history), "missing or unordered BEAM turn")
                end = turns[i + 1].start() if i + 1 < len(turns) else len(content)
                history.append(content[tag.start() : end].strip())
        else:
            stamp = doc["timestamp"]
            dates[user] = max(stamp, dates.get(user, ""))
            for event in json.loads(content):
                check(
                    set(event) == {"dia_id", "speaker", "text"}, "unknown event format"
                )
                history.append(
                    f"[{stamp} | {event['dia_id']}] {event['speaker']}: {event['text']}"
                )
    return by_user, dates


def answer_key(suite, row):
    category = group(suite, row)
    answers = row["gold_answers"]
    key = {"group": category, "cluster": row["user_id"]}
    if suite == "beam":
        rules = list(row["meta"]["rubric"])
        if category == "event_ordering":
            rules = [
                s if "should" in s.lower() else f"LLM response should mention: {s}"
                for s in rules
            ]
        if not rules and answers:
            rules = [f"LLM response should contain: {answers[0]}"]
        check(
            rules and all(isinstance(s, str) and s.strip() for s in rules),
            "missing criterion",
        )
        key["rubrics"] = rules
        key["gold"] = (
            ("\n".join(answers) + "\n" if answers else "")
            + "Score each criterion independently (0, 0.5 or 1) and average:\n- "
            + "\n- ".join(rules)
        )
    else:
        check(len(answers) == 1 and answers[0].strip(), "unexpected LifeBench target")
        key["gold"] = answers[0]
        if re.fullmatch(r"[A-D]", answers[0]):
            check(
                re.findall(r"\b([A-D]): ", row["query"]) == list("ABCD"),
                "unexpected LifeBench choices",
            )
            key["letter"] = answers[0]
    return key


def store(path, data):
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    if path.exists():
        check(path.read_bytes() == raw, f"refusing to replace {path}")
    else:
        with path.open("xb") as handle:
            handle.write(raw)
    return digest(raw)


def build(suite):
    ds, run, nqueries, ndocs = SOURCES[suite]
    queries, qref = blob(f"data/{ds}/queries.json.gz")
    check(len(index(queries, "id")) == nqueries, "question population")
    selected = sample(suite, queries)
    docs, dref = blob(f"data/{ds}/documents.json.gz")
    check(len(index(docs, "id")) == ndocs, "document population")
    history, dates = histories(suite, docs)
    upstream, rref = blob(f"outputs/{run}.json.gz")
    records = index(upstream["results"], "query_id")
    check(
        len(records) == upstream["total_queries"] == nqueries
        and upstream["oracle"] is False
        and upstream["memory_provider"] == "hindsight"
        and upstream["dataset"] + "/" + upstream["split"] == ds
        and upstream["mode"] == run.split("/")[2],
        "AMB run",
    )
    for row in queries:
        result = records[row["id"]]
        check(
            result["query"] == row["query"]
            and result["gold_answers"] == row["gold_answers"]
            and result["context"].strip(),
            "AMB row mismatch",
        )
        check(history[row["user_id"]], "empty history")
        if suite == "life":
            check(
                row["meta"]["query_timestamp"] == dates[row["user_id"]], "query cutoff"
            )
    blind, key = {}, {}
    for row in selected:
        qid = row["id"]
        query = row["query"]
        question = (
            query
            if suite == "beam"
            else f"Question date: {row['meta']['query_timestamp']}\n{query}"
        )
        context = records[qid]["context"]
        check(
            qid not in context and not LABEL.search(context), "label in replay context"
        )
        blind[qid] = {
            "query": query,
            "question": question,
            "history": history[row["user_id"]],
            "context": context,
        }
        key[qid] = answer_key(suite, row)
    path = LAB / "matrix" / suite
    path.mkdir(parents=True, exist_ok=True)
    receipt = {
        "suite": suite,
        "repo": REPO,
        "revision": SHA,
        "sources": [qref, dref, rref],
        "run": {
            k: upstream[k]
            for k in (
                "dataset",
                "split",
                "mode",
                "oracle",
                "memory_provider",
                "answer_llm",
                "judge_llm",
                "ingested_docs",
            )
        },
        "population": {
            "questions": nqueries,
            "documents": ndocs,
            "clusters": len(history),
        },
        "selection": "Round robin by ascending group. Prefer unseen user_id globally within group. Then sha256(utf8(matrix-v1/"
        + suite
        + "/<qid>)) ascending.",
        "history": "All AMB documents per user_id in source order; dated turns for BEAM, session timestamp + dia_id + speaker + text for LifeBench.",
        "context": "Unmodified AMB results[].context joined by query_id. No upstream generated answer, grade or query metadata.",
        "n": len(blind),
        "clusters": len({r["cluster"] for r in key.values()}),
        "groups": Counter(r["group"] for r in key.values()),
        "script_sha256": digest(Path(__file__).read_bytes()),
        "blind_sha256": store(path / "blind.json", blind),
        "key_sha256": store(path / "key.json", key),
    }
    print(suite, store(path / "receipt.json", receipt), receipt["groups"], flush=True)


if __name__ == "__main__":
    for suite in SOURCES:
        build(suite)
