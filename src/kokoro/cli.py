from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import shlex
import sys

from .replay import replay


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="KoKoRo · web, tui and the proactive-agent harness", epilog="Workspace: kokoro web --help, kokoro tui --help")
    commands = parser.add_subparsers(dest="command", required=True)

    research = commands.add_parser("research", help="compare memory selectors on synthetic evidence")
    research.add_argument("--write-methods", action="store_true",
                          help="let Codex agents propose text policies and editing methods (requires --agents)")
    research.add_argument("--out", type=Path, help="new run directory")
    research.add_argument("--rounds", type=int, choices=range(1, 5), default=2)
    research.add_argument("--agents", type=int, choices=range(9), default=0,
                          help="also request N parallel Codex proposals per round (default offline)")
    research.add_argument("--model", default="gpt-6-luna")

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

    session = commands.add_parser("session", help="durable Codex app-server sessions")
    session.add_argument("--store", type=Path, default=Path("runs/kokoro/session.sqlite"))
    session.add_argument("--app-server-command", default="codex app-server --stdio")
    session_commands = session.add_subparsers(dest="session_command", required=True)
    create = session_commands.add_parser("create")
    create.add_argument("--workspace", type=Path, default=Path.cwd())
    create.add_argument("--model")
    create.add_argument("--session-id")
    create.add_argument("--request-id")
    create.add_argument("--capture-id")
    create.add_argument("--ephemeral", action="store_true")
    send = session_commands.add_parser("send")
    send.add_argument("session_id")
    send.add_argument("--prompt")
    send.add_argument("--prompt-file", type=Path)
    send.add_argument("--request-id")
    send.add_argument("--wait", action="store_true")
    send.add_argument("--timeout-sec", type=float)
    send.add_argument("--model")
    send.add_argument("--effort")
    read = session_commands.add_parser("read")
    read.add_argument("session_id")
    read.add_argument("--include-turns", action="store_true")
    read.add_argument("--resume", action="store_true")
    resume = session_commands.add_parser("resume")
    resume.add_argument("session_id")
    resume.add_argument("--request-id")
    pause = session_commands.add_parser("pause")
    pause.add_argument("session_id")
    pause.add_argument("--request-id")
    stop = session_commands.add_parser("stop")
    stop.add_argument("session_id")
    stop.add_argument("--request-id")
    status = session_commands.add_parser("status")
    status.add_argument("session_id")
    list_sessions = session_commands.add_parser("list")
    list_sessions.add_argument("--status")
    bind_capture = session_commands.add_parser("bind-capture")
    bind_capture.add_argument("session_id")
    bind_capture.add_argument("capture_id")
    bind_capture.add_argument("--request-id")
    web = session_commands.add_parser("web", help="serve the HTML control UI")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8770)

    goal = commands.add_parser("goal", help="persistent Supervisor Goal and Worker jobs")
    goal.add_argument("--store", type=Path, default=Path("runs/kokoro/session.sqlite"))
    goal.add_argument("--app-server-command", default="codex app-server --stdio")
    goal_commands = goal.add_subparsers(dest="goal_command", required=True)
    goal_create = goal_commands.add_parser("create")
    goal_create.add_argument("supervisor_session_id")
    goal_create.add_argument("objective")
    goal_create.add_argument("--done-when", required=True)
    goal_create.add_argument("--request-id")
    goal_create.add_argument("--interval-seconds", type=int, default=1200)
    goal_dispatch = goal_commands.add_parser("dispatch")
    goal_dispatch.add_argument("goal_id")
    goal_dispatch.add_argument("worker_session_id")
    goal_dispatch.add_argument("--objective")
    goal_dispatch.add_argument("--request-id")
    goal_status = goal_commands.add_parser("status")
    goal_status.add_argument("goal_id")
    goal_complete = goal_commands.add_parser("complete")
    goal_complete.add_argument("goal_id")
    goal_complete.add_argument("--request-id")
    goal_pause = goal_commands.add_parser("pause")
    goal_pause.add_argument("goal_id")
    goal_pause.add_argument("--request-id")
    goal_stop = goal_commands.add_parser("stop")
    goal_stop.add_argument("goal_id")
    goal_stop.add_argument("--request-id")
    goal_deliver = goal_commands.add_parser("deliver")
    goal_deliver.add_argument("job_id")
    goal_deliver.add_argument("--request-id")
    goal_deliver.add_argument("--wait", action="store_true")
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


def _session_controller(args: argparse.Namespace):
    from .infra.app_server import AppServerClient, AppServerConfig
    from .infra.session_store import SessionStore
    from .infra.sessions import SessionController

    store = SessionStore(args.store)
    command = tuple(shlex.split(args.app_server_command))
    client = AppServerClient(AppServerConfig(command=command), store=store)
    return store, client, SessionController(store, client)


def _session(args: argparse.Namespace) -> int:
    store, client, controller = _session_controller(args)
    try:
        if args.session_command == "web":
            from .infra.control_ui import serve_control
            serve_control(store, controller, host=args.host, port=args.port)
            return 0
        if args.session_command == "create":
            result = controller.create(workspace=args.workspace, model=args.model, session_id=args.session_id, request_id=args.request_id, capture_id=args.capture_id, ephemeral=args.ephemeral)
        elif args.session_command == "send":
            options = {key: value for key, value in {"model": args.model, "effort": args.effort}.items() if value is not None}
            result = controller.send(args.session_id, _prompt(args), request_id=args.request_id, wait=args.wait, timeout_sec=args.timeout_sec, **options)
        elif args.session_command == "read":
            result = controller.read(args.session_id, include_turns=args.include_turns, resume=args.resume)
        elif args.session_command == "resume":
            result = controller.resume(args.session_id, request_id=args.request_id)
        elif args.session_command == "pause":
            result = controller.pause(args.session_id, request_id=args.request_id)
        elif args.session_command == "stop":
            result = controller.stop(args.session_id, request_id=args.request_id)
        elif args.session_command == "status":
            result = controller.status(args.session_id)
        elif args.session_command == "list":
            result = controller.list(status=args.status)
        elif args.session_command == "bind-capture":
            result = controller.bind_capture(args.session_id, args.capture_id, request_id=args.request_id)
        else:
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        if client.connected:
            client.disconnect(mark_disconnected=False)
        store.close()


def _goal(args: argparse.Namespace) -> int:
    from .infra.supervisor import SupervisorHost

    store, client, controller = _session_controller(args)
    host = SupervisorHost(store, controller)
    try:
        if args.goal_command == "create":
            result = host.create_goal(args.supervisor_session_id, args.objective, args.done_when, request_id=args.request_id, interval_seconds=args.interval_seconds)
        elif args.goal_command == "dispatch":
            result = host.dispatch_job(args.goal_id, args.worker_session_id, args.objective, request_id=args.request_id)
        elif args.goal_command == "status":
            result = host.status(args.goal_id)
        elif args.goal_command == "complete":
            result = host.complete_goal(args.goal_id, request_id=args.request_id)
        elif args.goal_command == "pause":
            result = host.pause_goal(args.goal_id, request_id=args.request_id)
        elif args.goal_command == "stop":
            result = host.stop_goal(args.goal_id, request_id=args.request_id)
        elif args.goal_command == "deliver":
            result = host.deliver_job(args.job_id, wait=args.wait, request_id=args.request_id)
        else:
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        if client.connected:
            client.disconnect(mark_disconnected=False)
        store.close()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        argv = ["web", "open"]
    if argv in (["-V"], ["--version"]):
        from .runtime import WEB_VERSION
        print(f"KoKoRo {WEB_VERSION}")
        return 0
    if argv[0] in ("web", "tui", "--tui"):
        from .web.launcher import main as web

        web(argv[1:] if argv[0] == "web" else ["tui", *argv[1:]])
        return 0
    args = build_parser().parse_args(argv)
    if args.command == "research":
        from .core.research import main as research_main
        return research_main(args)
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
    if args.command == "session":
        return _session(args)
    if args.command == "goal":
        return _goal(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
