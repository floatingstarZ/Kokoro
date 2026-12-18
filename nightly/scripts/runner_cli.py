"""Control and inspect the nightly Runner without sending model prompts."""

import argparse
import json
import os
import sqlite3
import time
import uuid

from kokoro_config import Config, extract_config
from runner_protocol import Endpoint, RunnerSettings
from runner_rules import RuleStore as EventStore
from runner_store import stamp
from session_store import SessionStore


def main(args=None, path=None):
    try:
        if args is None:
            path, args = extract_config(os.sys.argv[1:])
        parser = argparse.ArgumentParser(prog="kokoro runner", description=__doc__)
        parser.add_argument("--runner-config")
        parser.add_argument("--session-root")
        sub = parser.add_subparsers(dest="action", required=True)
        for op in ("start", "status", "stop", "schedules"):
            sub.add_parser(op)
        sub.choices["status"].add_argument(
            "--session", help="Explain Runner ownership and delivery readiness for this session"
        )
        close = sub.add_parser("close")
        close.add_argument("session")
        for op in ("events", "observations"):
            p = sub.add_parser(op)
            p.add_argument("session")
            p.add_argument("--limit", type=int, default=100)
        p = sub.add_parser("receipts")
        p.add_argument("session")
        rules = sub.add_parser("rules").add_subparsers(dest="rule_action", required=True)
        for op in ("list", "apply", "pause", "resume", "delete"):
            p = rules.add_parser(op)
            p.add_argument("session", nargs="?", default=os.environ.get("KOKORO_UPPER_PARENT_SID"))
            if op == "apply":
                p.add_argument("--file", required=True)
            if op in ("pause", "resume", "delete"):
                p.add_argument("rule_id")
            if op != "list":
                p.add_argument("--revision", type=int)
        p = sub.add_parser("cancel", help="Cancel a rule and its unsubmitted events")
        p.add_argument("session")
        p.add_argument("rule_id")
        p = sub.add_parser("recovery", help="Restart after abnormal native exit, 1-5 times or off")
        p.add_argument("session")
        p.add_argument("limit")
        p = sub.add_parser("timer", help="Schedule a bounded interval on an open work session")
        p.add_argument("session")
        p.add_argument("interval", help="10s, 20m, 1h")
        p.add_argument("count")
        p.add_argument("message")
        p = sub.add_parser("enqueue")
        p.add_argument("session")
        p.add_argument("--message", required=True)
        p.add_argument("--id")
        p.add_argument("--kind", default="free")
        p.add_argument("--source", default="user")
        p.add_argument(
            "--auto", action="store_true", help="Deliver when detached and ready; otherwise persist only"
        )
        p = sub.add_parser("schedule")
        p.add_argument("session")
        p.add_argument("--id", default="periodic")
        p.add_argument("--interval", type=float, default=1800)
        p.add_argument("--disable", action="store_true")
        p = sub.add_parser("acknowledge")
        p.add_argument("session")
        p.add_argument("event_id")
        p = sub.add_parser("monitor")
        p.add_argument("--interval", type=float, default=5)
        p.add_argument("--once", action="store_true")
        selected = parser.parse_args(args)
        if selected.session_root:
            os.environ["KOKORO_SESSION_ROOT"] = selected.session_root
        config = Config(path)
        endpoint = Endpoint(config, RunnerSettings(selected.runner_config))
        if selected.action == "start":
            result = endpoint.ensure()
        elif selected.action == "status":
            result = endpoint.status()
            if selected.session:
                session = SessionStore(endpoint.root).get(selected.session)
                info = session.info()
                worker = next(
                    (
                        w
                        for w in result.get("sessions", [])
                        if w["sid"] == session.sid and not w.get("closed") and not w.get("exiting")
                    ),
                    None,
                )
                if not result.get("reachable"):
                    blocker = "Runner unavailable: " + result.get("connection_status", "unknown")
                elif worker is None:
                    blocker = (
                        "session running outside this Runner; reconnect through nightly.sh after exiting its direct frontend"
                        if info["busy"]
                        else "session not open in this Runner; resume through nightly.sh"
                    )
                else:
                    blocker = (
                        None
                        if worker.get("delivery_ready")
                        else (
                            worker.get("readiness_reason")
                            or worker.get("delivery_reason")
                            or "target readiness unverified"
                        )
                    )
                result["session"] = {
                    "sid": session.sid,
                    "name": info["name"],
                    "busy": info["busy"],
                    "managed_by_runner": worker is not None if result.get("reachable") else None,
                    "delivery_ready": bool(
                        result.get("reachable") and worker and worker.get("delivery_ready")
                    ),
                    "delivery_blocker": blocker,
                }
        elif selected.action == "stop":
            state = endpoint.status()
            if not state.get("reachable"):
                raise ValueError("Runner socket is unavailable; no PID was signalled")
            endpoint.instance_id = state["instance_id"]
            result = endpoint.call("stop")
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                state = endpoint.status()
                if state.get("observed_process_state") == "exited":
                    result = {"status": "stopped", **state}
                    break
                time.sleep(0.05)
        elif selected.action == "monitor":
            if selected.interval < 0.1:
                raise ValueError("Monitor interval must be at least 0.1 seconds")
            events = EventStore(endpoint.root)
            while True:
                state = endpoint.status()
                for worker in state.get("sessions", []):
                    events.observe(
                        worker["sid"],
                        "monitor.runner",
                        "confirmed" if state.get("reachable") else "candidate",
                        {
                            "observed_at": stamp(),
                            "instance_id": state.get("instance_id"),
                            "reachable": state.get("reachable"),
                            "process_state": state.get("observed_process_state"),
                            "heartbeat_at": state.get("heartbeat_at"),
                        },
                    )
                print(json.dumps(state, ensure_ascii=False), flush=True)
                if selected.once:
                    return 0
                time.sleep(selected.interval)
        else:
            events = EventStore(endpoint.root)
            if selected.action == "schedules":
                result = events.schedules()
            else:
                if not selected.session:
                    raise ValueError("Specify rule owner SID or enter its Upper Agent")
                sid = SessionStore(endpoint.root).get(selected.session).sid
                if selected.action == "timer":
                    from timer_menu import periodic

                    result = events.apply(sid, periodic(selected.interval, selected.message, selected.count))
                elif selected.action == "cancel":
                    result = events.change(sid, selected.rule_id, "delete")
                elif selected.action == "recovery":
                    result = events.recovery(sid, selected.limit)
                elif selected.action == "rules":
                    if selected.rule_action == "list":
                        result = events.rules(sid)
                    elif selected.rule_action == "apply":
                        from pathlib import Path

                        result = events.apply(
                            sid, json.loads(Path(selected.file).read_text()), selected.revision
                        )
                    else:
                        result = events.change(sid, selected.rule_id, selected.rule_action, selected.revision)
                elif selected.action == "receipts":
                    result = events.receipts(sid)
                elif selected.action == "enqueue":
                    event = {
                        "id": selected.id or uuid.uuid4().hex,
                        "kind": selected.kind,
                        "source": selected.source,
                        "target": sid,
                        "at": stamp(),
                        "message": selected.message,
                        "data": {"delivery": "auto_when_ready"} if selected.auto else {},
                    }
                    if selected.auto:
                        events.validate_rule(
                            sid,
                            {
                                "id": "manual",
                                "trigger": {"type": "interval", "seconds": 1},
                                "message": selected.message,
                            },
                        )
                    result = events.enqueue(event)
                    result["model_submitted"] = False
                elif selected.action == "schedule":
                    result = events.schedule(sid, selected.id, selected.interval, not selected.disable)
                elif selected.action == "acknowledge":
                    result = events.acknowledge(sid, selected.event_id)
                elif selected.action in ("events", "observations"):
                    result = getattr(events, selected.action)(sid, selected.limit)
                elif selected.action == "close":
                    state = endpoint.status()
                    if not state.get("reachable"):
                        raise ValueError("Runner is unavailable; no native PID was signalled")
                    endpoint.instance_id = state["instance_id"]
                    result = endpoint.call("close_session", sid=sid)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"Runner: {error}", file=os.sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
