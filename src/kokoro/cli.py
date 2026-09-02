from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from .replay import replay


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kokoro proactive-agent harness")
    commands = parser.add_subparsers(dest="command", required=True)

    replay_parser = commands.add_parser("replay", help="score a labeled intervention JSONL stream")
    replay_parser.add_argument("path", type=Path)
    replay_parser.add_argument("--json", action="store_true")

    llm = commands.add_parser("llm", help="provider-neutral LLM gateway")
    llm_commands = llm.add_subparsers(dest="llm_command", required=True)
    ready = llm_commands.add_parser("readiness", help="inspect provider configuration without a network call")
    ready.add_argument("--provider-pool-json")
    ready.add_argument("--env-file", type=Path)
    ready.add_argument("--model", default="gpt-5.5")
    call = llm_commands.add_parser("call", help="perform one chat completion")
    call.add_argument("--prompt")
    call.add_argument("--prompt-file", type=Path)
    call.add_argument("--system")
    call.add_argument("--provider", default="auto")
    call.add_argument("--provider-pool-json")
    call.add_argument("--env-file", type=Path)
    call.add_argument("--model", default="gpt-5.5")
    call.add_argument("--max-tokens", type=int, default=16_000)
    call.add_argument("--temperature", type=float, default=0.0)
    call.add_argument("--retries", type=int, default=2)

    agent = commands.add_parser("agent", help="run an agent and capture a replayable bundle")
    agent_commands = agent.add_subparsers(dest="agent_command", required=True)
    run = agent_commands.add_parser("run")
    run.add_argument("--prompt")
    run.add_argument("--prompt-file", type=Path)
    run.add_argument("--workspace", type=Path, default=Path.cwd())
    run.add_argument("--runs-root", type=Path, default=Path("runs/agents"))
    run.add_argument("--model", default="gpt-5.6-luna")
    run.add_argument("--reasoning-effort", default="medium")
    run.add_argument("--sandbox", default="workspace-write")
    run.add_argument("--timeout-sec", type=float, default=900)
    run.add_argument("--command", dest="agent_base_command", help="alternative base command; prompt is supplied on stdin")
    run.add_argument("--extra-arg", action="append", default=[])
    run.add_argument("--env-file", type=Path)
    run.add_argument("--dry-run", action="store_true")

    trajectory = commands.add_parser("trajectory", help="inspect captured trajectories")
    trajectory_commands = trajectory.add_subparsers(dest="trajectory_command", required=True)
    summary = trajectory_commands.add_parser("summarize")
    summary.add_argument("path", type=Path)
    monitor = trajectory_commands.add_parser("serve")
    monitor.add_argument("runs_root", type=Path, nargs="?", default=Path("runs/agents"))
    monitor.add_argument("--host", default="127.0.0.1")
    monitor.add_argument("--port", type=int, default=8767)
    return parser


def _prompt(args: argparse.Namespace) -> str:
    if args.prompt_file:
        return args.prompt_file.read_text(encoding="utf-8")
    if args.prompt is not None:
        return args.prompt
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise SystemExit("provide --prompt, --prompt-file, or stdin")


def _replay(args: argparse.Namespace) -> int:
    rows, metrics = replay(args.path)
    if args.json:
        print(json.dumps({"rows": [asdict(row) for row in rows], "metrics": asdict(metrics)}, default=str, indent=2))
        return 0
    print("event_id\tpredicted\texpected\tutility\treason")
    for row in rows:
        print(f"{row.event_id}\t{row.predicted}\t{row.expected}\t{row.net_utility:.3f}\t{row.reason}")
    print(f"\nsamples: {metrics.samples}\nexact_accuracy: {metrics.exact_accuracy:.3f}\nintervention_precision: {metrics.intervention_precision:.3f}\nintervention_recall: {metrics.intervention_recall:.3f}\nfalse_alarms: {metrics.false_alarms}\nmissed_interventions: {metrics.missed_interventions}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "replay":
        return _replay(args)
    if args.command == "llm" and args.llm_command == "readiness":
        from .infra.llm.readiness import check_readiness
        report = check_readiness(provider_pool_json=args.provider_pool_json, env_file=args.env_file, model=args.model)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 0 if report.ready else 1
    if args.command == "llm" and args.llm_command == "call":
        from .infra.llm import LLMRequest, call_llm
        request = LLMRequest.from_prompt(_prompt(args), system=args.system, model=args.model, max_tokens=args.max_tokens, temperature=args.temperature)
        response = call_llm(request, provider=args.provider, provider_pool_json=args.provider_pool_json, env_file=args.env_file, retries=args.retries)
        print(json.dumps(response.to_dict(), ensure_ascii=False, indent=2))
        return 0 if response.ok else 1
    if args.command == "agent" and args.agent_command == "run":
        from .infra.agent import AgentRunConfig, run_agent
        config = AgentRunConfig(workspace=args.workspace, runs_root=args.runs_root, model=args.model, reasoning_effort=args.reasoning_effort, sandbox=args.sandbox, timeout_sec=args.timeout_sec, command=args.agent_base_command, extra_args=args.extra_arg, env_file=args.env_file)
        result = run_agent(_prompt(args), config, dry_run=args.dry_run)
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0 if result.ok else 1
    if args.command == "trajectory" and args.trajectory_command == "summarize":
        from .infra.trajectory import summarize_trajectory
        print(json.dumps(summarize_trajectory(args.path), ensure_ascii=False, indent=2))
        return 0
    if args.command == "trajectory" and args.trajectory_command == "serve":
        from .infra.monitor import serve
        serve(args.runs_root, host=args.host, port=args.port)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
