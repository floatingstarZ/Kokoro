"""Construct requests without sending them, then replay a single complete set of replies."""

from collections import Counter

from .sources import GATED, TASKS, encode, require, sha, templates

PROMPTS = {
    "Agg": "MULTIHOP_PROMPT",
    "Tr": "MULTIPLE_UPDATE_PROMPT",
    "Del": "DELETION_PROMPT",
    "Cas": "CASCADE_D_PROMPT",
    "Abs": "CASCADE_U_PROMPT",
}


def exact(gold, answer):
    return " ".join(gold.lower().split()) in " ".join(answer.lower().split())


def request(key, text, parent):
    return {"input": text, "request_sha256": sha(encode([key, parent, text]))}


def coverage(rows, expected, kind):
    require(
        isinstance(rows, dict) and rows.keys() == expected.keys(), f"{kind} ID coverage"
    )


def reader_requests(blind, contexts):
    coverage(contexts, blind, "context")
    template = templates()["UNIFIED_ANSWER_PROMPT"]
    jobs = {}
    for key, case in blind.items():
        require(isinstance(contexts[key], str), "invalid context")
        text = template.format(context=contexts[key], question=case["query"])
        jobs[key] = request(key, text, case["user"])
    return jobs


def response(row, job, field):
    require(
        isinstance(row, dict)
        and row.get("request_sha256") == job["request_sha256"]
        and field in row,
        f"missing or stale {field}",
    )
    return row[field]


def judge_requests(blind, gold, readers, answers):
    """Only after all replies are present. ER requires no semantic decision."""
    for name, obj in (("gold", gold), ("reader", readers), ("answer", answers)):
        coverage(obj, blind, name)
    prompts = templates()
    jobs = {}
    for key, ref in gold.items():
        answer = response(answers[key], readers[key], "answer")
        require(
            isinstance(answer, str) and answer.strip(), "empty answer cannot be scored"
        )
        task = ref["task"]
        if task == "ER":
            continue
        template = "BEFORE_COMMON_PROMPT" if ref["phase"] == "before" else PROMPTS[task]
        values = list(ref["entity_values"].values())
        value = ", ".join(values[0]) if task == "Tr" else values[0]
        text = prompts[template].format(
            question=blind[key]["query"],
            agent_answer=answer.strip(),
            gold=value,
            gold_values=", ".join(f'"{v}"' for v in values),
        )
        jobs[key] = request(key, text, readers[key]["request_sha256"])
    return jobs


def decision(ref, output):
    """Check JSON types strictly: incomplete/malformed replies are not wrong answers."""
    require(isinstance(output, dict), "invalid judge object")
    if ref["task"] != "Agg":
        require(type(output.get("correct")) is bool, "correct must be boolean")
        return output["correct"]
    results = output.get("results")
    expected = list(ref["entity_values"].values())
    require(
        isinstance(results, list) and len(results) == len(expected),
        "incomplete Agg results",
    )
    for row, value in zip(results, expected):
        require(
            isinstance(row, dict) and type(row.get("present")) is bool,
            "invalid Agg flag",
        )
        require(row.get("value") == value, "Agg targets out of order or changed")
    return all(r["present"] for r in results)


def score(blind, gold, readers, answers, judgments):
    jobs = judge_requests(blind, gold, readers, answers)
    coverage(judgments, jobs, "judge")
    passed = {}
    for key, ref in gold.items():
        if ref["task"] == "ER":
            # The reference judge skips ER-before. It does not gate ER-after.
            if ref["phase"] == "after":
                passed[key] = exact(
                    next(iter(ref["entity_values"].values())), answers[key]["answer"]
                )
        else:
            passed[key] = decision(ref, response(judgments[key], jobs[key], "output"))

    totals = {task: {"n": 0, "correct": 0} for task in TASKS}
    gates = {task: Counter() for task in GATED}
    rows, used = {}, set()
    for key, ref in gold.items():
        if ref["phase"] == "before":
            continue
        task, result = ref["task"], passed[key]
        gate, category = ref["before_id"], None
        if task in GATED:
            pre = gold.get(gate)
            require(
                pre
                and gate not in used
                and pre["phase"] == "before"
                and all(pre[k] == ref[k] for k in ("task", "episode", "hop"))
                and list(pre["entity_values"]) == list(ref["entity_values"]),
                "wrong before pair",
            )
            used.add(gate)
            category = {
                (True, True): "real",
                (False, True): "trivial",
                (True, False): "knew_but_failed",
                (False, False): "never_knew",
            }[passed[gate], result]
            gates[task][category] += 1
            result = category == "real"
        else:
            require(gate is None, "unexpected before gate")
        rows[key] = {
            "task": task,
            "before_id": gate,
            "before_pass": passed.get(gate),
            "after_pass": passed[key],
            "pass_type": category,
            "correct": result,
        }
        totals[task]["n"] += 1
        totals[task]["correct"] += int(result)
    require(
        used
        == {
            k for k, r in gold.items() if r["phase"] == "before" and r["task"] in GATED
        },
        "unused gate",
    )
    return {"tasks": totals, "gates": gates, "rows": rows}


def task_macro(totals):
    """Official within-MEME quantity in [0,1], never a cross-benchmark index."""
    require(
        set(totals) == set(TASKS)
        and all(0 <= x["correct"] <= x["n"] and x["n"] > 0 for x in totals.values()),
        "incomplete tasks",
    )
    return sum(totals[t]["correct"] / totals[t]["n"] for t in TASKS) / len(TASKS)
