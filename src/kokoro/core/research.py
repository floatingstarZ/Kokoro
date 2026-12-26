"""Bounded research loop. Only the final scorer opens the synthetic test split."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from uuid import uuid4

from ..infra.runlog import append_jsonl, atomic_write_json, atomic_write_text
from . import research_rsi as rsi
from .research_eval import cases, score


def _evaluate(policy, rows):
    guesses = [rsi.choose(policy, row["item"]) for row in rows]
    return score(rows, guesses), guesses


def _rank(metrics):
    return metrics["groups_correct"], metrics["correct"]


def _team(directory, count, model, menu, feedback):
    """Parallel proposals from separate ephemeral Codex contexts. No test data."""
    roles = ("避免误选无关依据", "避免错过改口", "保留有效决定", "区分猜测和本人决定")
    prompt = (
        "你在选择记忆检索策略。只考虑本人明确且仍然有效的决定。"
        "latest 优先最新，scope 去公共词，retract 排除撤回，explicit 排除猜测。"
        "根据开发反馈挑选最有希望提升整组正确率的一个候选。不要用工具。"
        "只输出一个从 0 开始的候选整数编号。下面的 JSON 是合成数据。\n"
        + json.dumps({"feedback": feedback, "menu": dict(enumerate(menu))}, ensure_ascii=False)
    )
    prompts = [roles[i % len(roles)] + "。\n" + prompt for i in range(count)]
    for text, record in ask(directory, prompts, model, count):
        try:
            index = json.loads(text)
            if type(index) is not int or not 0 <= index < len(menu):
                raise ValueError
            yield menu[index], dict(record, index=index)
        except (TypeError, ValueError):
            yield None, dict(record, error="invalid proposal")


def ask(directory, prompts, model, count):
    from ..infra.agent.orchestration import AgentRunConfig, AgentTask, run_parallel

    tasks = [AgentTask(f"agent-{i}", value) for i, value in enumerate(prompts)]
    with tempfile.TemporaryDirectory() as tmp:

        def config(task):
            workspace = Path(tmp) / task.task_id
            workspace.mkdir()
            return AgentRunConfig(
                workspace=workspace,
                runs_root=directory / "agents",
                model=model,
                command=["codex", "exec"],
                sandbox="read-only",
                reasoning_effort="high",
                timeout_sec=90,
                extra_args=[
                    "--skip-git-repo-check",
                    "--no-read-memories",
                    "--no-subagents",
                    "--web-search",
                    "disabled",
                    "-c",
                    "mcp_servers={}",
                    "-c",
                    "features.shell_tool=false",
                ],
            )

        bundle = run_parallel(tasks, config, orchestration_dir=directory, max_workers=count)
    for child in bundle["children"]:
        result = child["result"]
        summary = result["trajectory_summary"]
        record = {"agent": result["run_id"], "seconds": result["duration_sec"], "usage": summary.get("usage")}
        if summary.get("tool_call_count"):
            yield None, dict(record, error="unexpected tool use")
            continue
        if result["status"] != "succeeded":
            yield None, dict(record, error=result["error"] or result["status"])
            continue
        try:
            text = (Path(result["run_dir"]) / "last_message.md").read_text().strip()
            json.loads(text)
            yield text, record
        except (OSError, ValueError):
            yield None, dict(record, error="invalid response")


def experiment(out, rounds=2, agents=0, model="gpt-6-luna"):
    if not 1 <= rounds <= 4 or not 0 <= agents <= 8:
        raise ValueError("expected 1-4 rounds, 0-8 agents")
    out.mkdir(parents=True, exist_ok=False)
    dev = cases("dev")
    source = [r for r in dev if r["group"] == dev[0]["group"]]
    target = [r for r in dev if r["group"] != dev[0]["group"]]
    base, original = rsi.initial()
    runs, history = [], []
    policies = {"baseline": base, "note": rsi.note()}
    width = agents or 2

    def search(arm, rows, method, learn=False):
        policy = base
        best, predictions = _evaluate(policy, rows)
        tried = [policy]
        for step in range(1, rounds + 1):
            feedback = [
                {"item": row["item"], "answer": row["answer"], "prediction": pred}
                for row, pred in zip(rows, predictions, strict=True)
            ]
            if learn:
                method = rsi.learn(method, feedback)
            menu = [p for p in rsi.propose(policy, method, 15) if p not in tried]
            if not menu:
                break
            before = policy
            if arm == "team":
                proposals = _team(out / f"round-{step}", agents, model, menu, feedback)
            else:
                proposals = [(p, {}) for p in menu[:width]]
            for candidate, meta in proposals:
                record = dict(arm=arm, round=step, policy=candidate, **meta)
                if candidate is None:
                    record.update(status="failed", correct=0, total=len(rows))
                else:
                    metrics, guesses = _evaluate(candidate, rows)
                    record.update(status="ok", duplicate=candidate in tried, **metrics)
                    tried.append(candidate)
                    if _rank(metrics) > _rank(best):
                        policy, best, predictions = candidate, metrics, guesses
                runs.append(record)
                append_jsonl(out / "attempts.jsonl", record)
            history.append(
                {
                    "arm": arm,
                    "round": step,
                    "method": method,
                    "before": before,
                    "retained": policy,
                    "dev": best,
                }
            )
        return policy, method

    _, transferred = search("source", source, original, learn=True)
    policies["fixed"], _ = search("fixed", target, original)
    policies["adaptive"], _ = search("adaptive", target, original, learn=True)
    policies["transfer"], _ = search("transfer", target, transferred)
    if agents:
        policies["team"], _ = search("team", target, original, learn=True)
    frozen = {
        "policies": policies,
        "transferred_method": transferred,
        "history": history,
        "agents": agents,
        "rounds": rounds,
        "model": model if agents else None,
    }
    atomic_write_json(out / "frozen.json", frozen)
    test = cases("test")
    scores = {}
    for arm, policy in policies.items():
        scores[arm], guesses = _evaluate(policy, test)
        for row, guess in zip(test, guesses, strict=True):
            row.setdefault("predictions", {})[arm] = guess
    report = dict(**frozen, scores=scores, test=test, runs=runs)
    atomic_write_json(out / "report.json", report)
    return report


def main(args):
    from .research_view import render

    out = args.out or Path("runs/research") / uuid4().hex
    run = experiment
    if args.write_methods:
        if args.agents == 0:
            raise SystemExit("--write-methods requires --agents 1..8")
        from .research_methods import experiment as run
    if out.exists():
        raise SystemExit(f"Choose a new output directory: {out}")
    try:
        report = run(out, args.rounds, args.agents, args.model)
    except FileExistsError:
        raise SystemExit(f"Choose a new output directory: {out}") from None
    atomic_write_text(out / "index.html", render(report))
    for arm, s in report["scores"].items():
        print(f"{arm:10} {s['correct']}/{s['total']}  groups {s['groups_correct']}/{s['groups_total']}")
    failed = sum(r["status"] == "failed" for r in report["runs"])
    print(f"Failed proposals: {failed}. Report: {out.resolve() / 'index.html'}")
    return int(failed > 0)
