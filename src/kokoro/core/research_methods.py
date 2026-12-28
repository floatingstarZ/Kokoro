"""Search natural-language policies and editing instructions on public fixtures."""

import json
import random

from ..infra.runlog import append_jsonl, atomic_write_json
from .research import _rank, ask
from .research_eval import cases, score

BASE = {"policy": "", "method": "分析错题，改写证据选择方法。"}
NOTE = "只选用户明确说过的、同一主题最近仍生效的决定，注意撤回。"


def _query(policy, items):
    return (
        "逐条独立判断每道题，只用本题按时间排列的证据。选出能回答问题、本人明确且仍有效的"
        "一条证据编号，无则 null。禁用工具。只返回与输入等长的 JSON 数组，每项是字符串或 null。\n"
        + policy
        + "\n"
        + json.dumps(items, ensure_ascii=False)
    )


def _parse(text, items, *, normalize=False):
    guesses = json.loads(text)
    if not isinstance(guesses, list) or len(guesses) != len(items):
        raise ValueError("bad length")
    for i, (item, answer) in enumerate(zip(items, guesses, strict=True)):
        if normalize and answer == "null" and all(e["id"] != answer for e in item["evidence"]):
            guesses[i] = None
            continue
        if answer is not None and answer not in [e["id"] for e in item["evidence"]]:
            raise ValueError("invalid id")
    return guesses


def _proposal(text):
    candidate = json.loads(text)
    if not isinstance(candidate, dict) or set(candidate) != {"policy", "method"}:
        raise ValueError("invalid proposal")
    if not all(isinstance(v, str) and 0 < len(v.strip()) <= 240 for v in candidate.values()):
        raise ValueError("invalid instructions")
    return candidate


def experiment(out, rounds, agents, model):
    if not 1 <= agents <= 8 or not 1 <= rounds <= 4:
        raise ValueError("use --agents 1..8 and --rounds 1..4")
    out.mkdir(parents=True, exist_ok=False)
    calls, runs, history = [], [], []

    def batch(name, prompts, parse):
        replies = []
        for raw, record in ask(out / name, prompts, model, agents):
            try:
                reply = parse(raw)
                if isinstance(reply, list):
                    record["quoted_nulls"] = sum(
                        a == "null" and b is None for a, b in zip(json.loads(raw), reply, strict=True)
                    )
            except (ValueError, TypeError) as error:
                record.setdefault("error", str(error))
                reply = None
            calls.append(dict(stage=name, **record))
            append_jsonl(out / "calls.jsonl", calls[-1])
            replies.append(reply)
        return replies

    def evaluate(name, strategies, rows):
        order = list(range(len(rows)))
        random.Random(389).shuffle(order)
        items = [rows[i]["item"] for i in order]
        prompts = [_query(s, items) for s in strategies]

        def parse(text):
            return _parse(text, items, normalize=True)

        for values in batch(name, prompts, parse):
            if values is None:
                yield None
                continue
            restored = [None] * len(rows)
            for i, value in zip(order, values, strict=True):
                restored[i] = value
            yield score(rows, restored), restored

    dev = cases("dev")
    incumbent = BASE
    first = next(evaluate("start", [BASE["policy"]], dev))
    if not first:
        raise RuntimeError("development baseline unavailable, inspect calls.jsonl")
    best, guesses = first
    challenger = None
    for step in range(1, rounds + 1):
        feedback = [
            {"item": r["item"], "answer": r["answer"], "prediction": a}
            for r, a in zip(dev, guesses, strict=True)
        ]
        prompt = (
            "改进记忆依据选择。输出 JSON 对象，只有 policy 和 method 两个非空字符串，"
            "各不超过 240 字。policy 给答题者，method 指导下一代如何根据错题再改进 policy。"
            "不含具体题目、编号与答案。禁用工具。当前策略、改进指引与开发反馈如下。\n"
            + json.dumps([incumbent, feedback], ensure_ascii=False)
        )
        views = ["尽量减少误选", "尽量避免漏选", "检查适用范围", "检查时间顺序"]
        proposals = batch(f"propose-{step}", [views[i % 4] + "。" + prompt for i in range(agents)], _proposal)
        valid = [p["policy"] for p in proposals if p]
        results = evaluate(f"evaluate-{step}", valid, dev) if valid else iter(())
        for proposal in proposals:
            result = next(results) if proposal else None
            run = {"arm": "author", "round": step, "proposal": proposal, "total": len(dev)}
            if result is None:
                runs.append(dict(run, status="failed", correct=0))
                continue
            metrics, prediction = result
            runs.append(dict(run, status="ok", **metrics))
            if challenger is None or _rank(metrics) > _rank(challenger[0]):
                challenger = metrics, proposal
            if _rank(metrics) > _rank(best):
                incumbent, best, guesses = proposal, metrics, prediction
        history.append({"round": step, "retained": incumbent, "dev": best})
        atomic_write_json(out / "development.json", {"history": history, "runs": runs})
    if challenger is None:
        raise RuntimeError("no valid proposal, inspect calls.jsonl")
    label = "challenger" if incumbent == BASE else "winner"
    strategies = {"baseline": "", "note": NOTE, label: challenger[1]["policy"]}
    frozen = {
        "policies": strategies,
        "history": history,
        "runs": runs,
        "agents": agents,
        "model": model,
        "start": first[0],
        "mode": "methods",
        "rounds": rounds,
    }
    atomic_write_json(out / "frozen.json", frozen)
    from .research_fresh import cases as fresh

    test = fresh("test")
    scores = {}
    for arm, result in zip(strategies, evaluate("holdout", strategies.values(), test), strict=True):
        if result is None:
            raise RuntimeError(f"missing {arm} evaluation, inspect calls.jsonl")
        scores[arm], answers = result
        for row, answer in zip(test, answers, strict=True):
            row.setdefault("predictions", {})[arm] = answer
    report = dict(**frozen, scores=scores, test=test, calls=calls)
    atomic_write_json(out / "report.json", report)
    return report
