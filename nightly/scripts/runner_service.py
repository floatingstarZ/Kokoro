"""Own native PTYs independently from the foreground and record durable observations."""

import argparse
import asyncio
import base64
import fcntl
import json
import os
import signal
import sqlite3
import termios
import time
import uuid
from collections import deque
from pathlib import Path

from codex_adapter import NativeObserver
from kokoro_config import Config, extract_config
from runner_delivery import Dispatcher, DraftEvidence, ready_reason
from runner_health import Faults
from runner_protocol import (
    MAX_FRAME,
    PROTOCOL,
    RunnerSettings,
    private_socket_directory,
    signature,
    socket_path,
)
from runner_rules import RuleStore
from runner_store import stamp
from session import PTYSession
from session_arguments import NATIVE_VALUES, explicit_workspace, validate_managed_args
from session_store import (
    SessionStore,
    atomic_json,
    identity,
    process_identity,
    process_state,
)


class Capture:
    def __init__(self, folder, settings):
        self.folder = folder
        self.settings = settings
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.index = self.size = 0
        self.file = None

    def write(self, data):
        while data:
            if self.file is None:
                descriptor = os.open(
                    self.folder / f"output-{self.index:03d}.bin", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600
                )
                self.file = os.fdopen(descriptor, "wb", buffering=0)
                self.size = 0
            count = min(len(data), self.settings["segment_bytes"] - self.size)
            self.file.write(data[:count])
            data = data[count:]
            self.size += count
            if self.size >= self.settings["segment_bytes"]:
                self.file.close()
                self.file = None
                self.index = (self.index + 1) % self.settings["segments"]

    def close(self):
        if self.file:
            self.file.close()
            self.file = None


class Worker:
    def __init__(self, service, managed, command, number):
        self.service, self.managed = service, managed
        self.epoch = uuid.uuid4().hex
        self.seq = 0
        self.lease = None
        self.warning = None
        self.health = Faults(managed.sid)
        self.last_output = time.monotonic()
        self.last_output_at = None
        self.last_sample = 0
        self.last_signal = None
        self.native_observation_ready = False
        self.pending_event_count = 0
        self.raw_start = self.raw_seq = 0
        self.raw_output = deque()
        self.raw_size = 0
        self.draft = DraftEvidence()
        self.idle_since = time.monotonic()
        self.seen_users = None
        self.delivery_reason = None
        self.next_due = self.timer = None
        self.restarts = 0
        self.session = self.make_pty(command, number)
        self.observer = NativeObserver(managed, self.native_event)
        recording = service.settings.data["recording"]
        self.capture = (
            Capture(managed.root / "runner" / self.epoch, recording) if recording["enabled"] else None
        )

    def make_pty(self, command, number):
        pty = PTYSession(
            Path(self.managed.manifest["workspace"]), command, number=number, managed=self.managed
        )
        pty.change = pty.finished = self.changed
        pty.observe_output = self.output
        return pty

    def blank_start(self):
        # Never replace an existing, imported, prompted or ambiguous conversation.
        if (
            self.observer.path
            or self.managed.manifest.get("native_id")
            or self.managed.manifest.get("imported")
        ):
            return False
        args = iter(self.session.command[1:])
        for arg in args:
            if arg in NATIVE_VALUES:
                next(args, None)
            elif not arg.startswith("-") or arg == "--":
                return False
        return True

    def start_first_turn(self, message):
        # Codex queue cannot address a pristine TUI before the first rollout.
        # Preserve the same KoKoRo SID, lease, workspace, flags and CODEX_HOME.
        self.observer.scan()
        if not self.blank_start() or self.observer.warning:
            raise ValueError("native identity changed")
        self.replace_pty([*self.session.command, "--", message])
        self.emit("native.first_prompt", pid=self.session.pid)

    def replace_pty(self, command):
        old = self.session
        old.close()
        self.session = self.make_pty(command, old.number)
        self.raw_start = self.raw_seq
        self.raw_output.clear()
        self.raw_size = 0
        self.session.start(old.width, old.rows)
        self.session.attach(asyncio.get_running_loop())
        self.native_observation_ready = False

    def recover_exit(self):
        from session_arguments import followup_arguments

        old = self.session
        if (
            self.service.stopping.is_set()
            or old.exit_reason != "child-exit"
            or old.status in (0, 130, 143, -2, -15)
        ):
            return False
        self.observer.scan()
        if not self.managed.manifest.get("native_id") and not self.blank_start():
            return False
        attempt = self.service.events.claim_restart(self.managed.sid)
        if not attempt:
            return False
        self.draft = DraftEvidence()
        self.restarts = attempt
        try:
            self.replace_pty([old.command[0], *followup_arguments(old.command[1:])])
        except (OSError, ValueError):
            self.emit("runner.restart_failed", attempt=attempt)
            return False
        self.emit("runner.restarted", attempt=attempt, returncode=old.status, pid=self.session.pid)
        return True

    def emit(self, code, confidence="confirmed", **data):
        self.service.pending.append(
            (
                self.managed.sid,
                code,
                confidence,
                {"epoch": self.epoch, "seq": self.seq, "turn_id": self.observer.turn_id, **data},
            )
        )

    def native_event(self, kind, **data):
        if kind == "turn.observed":
            self.idle_since = time.monotonic()
        if kind == "turn.observed" and data.get("status") in ("failed", "interrupted"):
            self.last_signal = {"code": data["status"], "confidence": "confirmed", "at": stamp()}
        error = data.get("error")
        if isinstance(error, dict) and error.get("codex_error_info") == "rate_limit_exceeded":
            self.emit("rate_limit_exceeded", "confirmed", error=error)
            self.last_signal = {"code": "rate_limit_exceeded", "confidence": "confirmed", "at": stamp()}
        self.emit("native." + kind, **data)

    def changed(self):
        self.seq += 1

    def output(self, data):
        self.last_output = time.monotonic()
        self.last_output_at = stamp()
        self.raw_seq += 1
        self.raw_output.append((self.raw_seq, data))
        self.raw_size += len(data)
        while self.raw_size > 4 * 1024 * 1024 and len(self.raw_output) > 1:
            self.raw_size -= len(self.raw_output.popleft()[1])
        if self.capture:
            try:
                self.capture.write(data)
            except OSError as error:
                self.capture.close()
                self.capture = None
                self.warning = "recording_failed"
                self.emit("recording.failed", error_type=type(error).__name__)

    def metadata(self):
        s = self.session
        error = self.observer.error
        readiness = ready_reason(self, allow_attached=True)
        error_code = (
            error.get("codex_error_info")
            if (
                self.observer.status == "failed"
                and self.observer.error_turn_id == self.observer.turn_id
                and isinstance(error, dict)
            )
            else None
        )
        return {
            "sid": self.managed.sid,
            "epoch": self.epoch,
            "seq": self.seq,
            "raw_start": self.raw_start,
            "pid": s.pid,
            "closed": s.closed,
            "exiting": s.exiting,
            "returncode": s.status,
            "bytes_received": s.bytes_received,
            "last_signal": self.last_signal,
            "pending_events": self.pending_event_count,
            "turn_status": self.observer.status if not self.health.active else "unknown",
            "last_observed_turn_status": self.observer.status,
            "turn_id": self.observer.turn_id,
            "turn_error_code": error_code,
            "native_observation_ready": self.native_observation_ready and not self.health.active,
            "native_id": self.observer.turns.native_id,
            "has_draft": not self.draft.empty,
            "monitor_faults": list(self.health.active.values()),
            "last_output_at": self.last_output_at,
            "output_silence_seconds": round(time.monotonic() - self.last_output, 2),
            "warning": self.warning or self.observer.warning,
            "input_owner": self.lease["identity"]["pid"] if self.lease else None,
            "delivery_ready": readiness is None,
            "readiness_reason": readiness,
            "idle_seconds": round(time.monotonic() - self.idle_since, 2)
            if self.observer.status != "active"
            else 0,
            "delivery_reason": self.delivery_reason,
            "next_due": self.next_due,
            "timer": self.timer,
            "restarts": self.restarts,
            "capture_dir": str(self.managed.root / "runner" / self.epoch)
            if self.service.settings.data["recording"]["enabled"]
            else None,
        }

    def raw_poll(self, after):
        after = int(after)
        if not 0 <= after <= self.raw_seq:
            raise ValueError("Invalid native output cursor")
        gap = bool(self.raw_output and after < self.raw_output[0][0] - 1)
        parts = []
        size = 0
        cursor = after
        for seq, data in self.raw_output:
            if seq > after:
                if size + len(data) > 128 * 1024 and parts:
                    break
                parts.append(data)
                size += len(data)
                cursor = seq
        return {
            **self.metadata(),
            "raw_seq": cursor,
            "gap": gap,
            "data": base64.b64encode(b"".join(parts)).decode(),
        }

    async def sample(self):
        self.observer.scan()
        self.native_observation_ready = self.observer.warning is None
        newest = self.observer.users[-1] if self.observer.users else None
        if newest != self.seen_users:
            self.draft.submitted()
            self.seen_users = newest
        if self.observer.status == "active":
            self.idle_since = time.monotonic()

    def close(self, reason):
        s = self.session
        if not s.closed:
            s.request_exit(reason)
            s.close()
            if self.capture:
                self.capture.close()
            self.emit("runner.session_closed", reason=reason, returncode=s.status)
        self.lease = None


class Service:
    def __init__(self, config, settings):
        self.config, self.settings = config, settings
        self.root = config.root
        self.store = SessionStore(self.root)
        self.events = RuleStore(self.root)
        self.dispatcher = Dispatcher(self)
        self.instance = uuid.uuid4().hex
        self.identity = process_identity(os.getpid())
        self.source_signature = signature(config, settings)
        self.health = Faults("service")
        self.workers = {}
        self.open_locks = {}
        self.pending = deque(maxlen=4096)
        self.stopping = asyncio.Event()
        self.number = 0
        self.last_heartbeat = 0
        self.storage_error = None
        self.next_event_tick = 0
        self.event_scan_seconds = 0.25

    def state(self):
        return {
            "protocol": PROTOCOL,
            "backend": self.config.backend,
            "instance_id": self.instance,
            "identity": self.identity,
            "reachable": True,
            "signature": self.source_signature,
            "session_root": str(self.root),
            "heartbeat_at": stamp(),
            "sessions": [w.metadata() for w in self.workers.values()],
            "monitor_faults": list(self.health.active.values()),
            "monitor_status": "degraded"
            if self.health.active or self.storage_error or any(w.health.active for w in self.workers.values())
            else "healthy",
            "storage_error": self.storage_error,
            "capabilities": {
                "detach_attach": True,
                "signal_observation": True,
                "cruise_events": True,
                "auto_submit": False,
                "rule_auto_submit": True,
                "native_runner": True,
                "native_queue": self.config.backend == "cli",
                "app_server": self.config.backend == "app-server",
                "auto_recovery": True,
            },
        }

    def worker(self, request):
        sid = identity(request["sid"])
        worker = self.workers.get(sid)
        if worker is None:
            raise ValueError("This SID has no PTY in this Runner")
        if request.get("epoch") and request["epoch"] != worker.epoch:
            raise ValueError("PTY epoch changed; attach again")
        return worker

    def control(self, worker, request, peer):
        lease = worker.lease
        if lease is None or request.get("lease") != lease["token"] or lease["identity"]["pid"] != peer:
            raise ValueError("Input ownership is absent or stale")
        if process_state(lease["identity"]) != "alive":
            raise ValueError("Input owner identity cannot be verified")

    async def dispatch(self, request, peer):
        if request.get("protocol") != PROTOCOL:
            raise ValueError("Unsupported Runner protocol")
        op = request.get("operation")
        if op != "status" and request.get("instance_id") != self.instance:
            raise ValueError("Runner instance changed; reconnect")
        if self.stopping.is_set() and op != "status":
            raise ValueError("Runner is stopping")
        if op == "status":
            return self.state()
        if op == "stop":
            self.stopping.set()
            return {"status": "stop_requested"}
        if op in ("events", "observations", "schedule", "acknowledge", "enqueue"):
            sid = identity(request.get("sid") or request.get("event", {}).get("target"))
            self.store.get(sid)  # Do not create data for a nonexistent SID.
            if op == "enqueue":
                return await asyncio.to_thread(self.events.enqueue, request["event"])
            if op == "schedule":
                return await asyncio.to_thread(
                    self.events.schedule,
                    sid,
                    request["schedule_id"],
                    request["interval"],
                    request.get("enabled", True),
                )
            if op == "acknowledge":
                return await asyncio.to_thread(self.events.acknowledge, sid, request["event_id"])
            method = self.events.events if op == "events" else self.events.observations
            return await asyncio.to_thread(method, sid, request.get("limit", 100))
        if op == "open":
            sid = identity(request["sid"])
            async with self.open_locks.setdefault(sid, asyncio.Lock()):
                if self.stopping.is_set():
                    raise ValueError("Runner is stopping")
                return await self.open(request, peer)
        worker = self.worker(request)
        if op == "raw_poll":
            return worker.raw_poll(request.get("raw_seq", 0))
        if op == "close_session":
            worker.close("explicit-cli-close")
            return worker.metadata()
        self.control(worker, request, peer)
        if op == "native_redraw":
            reason = ready_reason(worker, allow_attached=True)
            if reason:
                raise ValueError(reason)
            width, rows = worker.session.width, worker.session.rows
            worker.raw_output.clear()
            worker.raw_size = 0
            cursor = worker.raw_seq
            worker.session.resize(max(1, width - 1), rows)
            await asyncio.sleep(0.1)
            worker.session.resize(width, rows)
            worker.session.send(b"\x0c")
            return {"raw_seq": cursor}
        if op == "input":
            try:
                data = base64.b64decode(request["data"], validate=True)
            except (ValueError, TypeError):
                raise ValueError("Invalid input bytes") from None
            limits = self.settings.data["runner"]
            if (
                len(data) > limits["input_limit_bytes"]
                or len(worker.session.to_child) + len(data) > limits["pending_input_limit_bytes"]
            ):
                raise ValueError("Input backlog exceeds configured limit; input was not accepted")
            if worker.session.exiting:
                raise ValueError("PTY has exited")
            worker.draft.feed(data)
            worker.session.send(data)
            return {"accepted_bytes": len(data)}
        if op == "resize":
            width, rows = self.dimensions(request)
            worker.session.resize(width, rows)
            worker.changed()
            return {"width": width, "rows": rows}
        if op == "detach":
            # Reconcile a freshly submitted turn before a fast reconnect inherits
            # the previous lease's draft status. Never discard unsent text.
            if worker.draft.awaiting:
                worker.last_sample = 0
            worker.lease = None
            worker.emit("runner.detached", client_pid=peer)
            return {"status": "detached", "pid": worker.session.pid}
        if op == "close":
            worker.close("user-close")
            return worker.metadata()
        raise ValueError("Unknown Runner operation")

    async def open(self, request, peer):
        sid = identity(request["sid"])
        worker = self.workers.get(sid)
        if worker is None or worker.session.closed:
            managed = self.store.get(sid)
            if managed.info()["busy"]:
                raise ValueError("Session is owned by another live or unknown process")
            arguments = request.get("arguments", [])
            if not isinstance(arguments, list) or not all(isinstance(x, str) for x in arguments):
                raise ValueError("Native arguments must be strings")
            validate_managed_args(arguments)
            workspace = Path(managed.manifest["workspace"]).resolve()
            if not workspace.is_dir() or explicit_workspace(arguments) not in (None, workspace):
                raise ValueError("Invalid or conflicting workspace")
            command = [str(Path(__file__).resolve().parents[1] / "cli_start.sh"), *arguments]
            self.number += 1
            worker = Worker(self, managed, command, self.number)
            self.workers[sid] = worker
            width, rows = self.dimensions(request)
            try:
                worker.session.start(width, rows)
                worker.session.attach(asyncio.get_running_loop())
            except (ValueError, OSError):
                worker.close("startup_failed")
                raise
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if self.stopping.is_set():
                    worker.close("runner-stop")
                    raise ValueError("Runner is stopping")
                worker.session.poll()
                row = managed.manifest
                if worker.session.exiting:
                    worker.close("startup_failed")
                    raise ValueError("Native PTY startup failed; inspect private output recording")
                # A native program may flush canonical input on its first raw
                # transition. Keep relay input buffered until that has finished.
                try:
                    raw = not (termios.tcgetattr(worker.session.master)[3] & termios.ICANON)
                except termios.error:
                    worker.close("startup_failed")
                    raise ValueError("Native PTY terminal unavailable during startup") from None
                if (
                    (row.get("owner_identity") or {}).get("pid") == worker.session.pid
                    and row.get("process_state") == "running"
                    and raw
                ):
                    break
                await asyncio.sleep(0.02)
            else:
                worker.close("startup_timeout")
                raise ValueError("Native launcher did not acquire this SID")
            worker.emit("runner.session_opened", pid=worker.session.pid)
            if self.settings.data["cruise"]["enabled"]:
                await asyncio.to_thread(
                    self.events.schedule,
                    sid,
                    "periodic",
                    self.settings.data["cruise"]["interval_seconds"],
                    True,
                    None,
                    True,
                )
        if worker.lease is not None and process_state(worker.lease["identity"]) != "exited":
            raise ValueError("Session input is already owned by another frontend")
        worker.lease = {"token": uuid.uuid4().hex, "identity": process_identity(peer), "frontend": "native"}
        worker.emit("runner.attached", client_pid=peer)
        return {"lease": worker.lease["token"], "snapshot": worker.metadata()}

    def dimensions(self, request):
        width, rows = request.get("width", 80), request.get("rows", 24)
        if type(width) is not int or type(rows) is not int or not 1 <= width <= 500 or not 1 <= rows <= 200:
            raise ValueError("PTY dimensions must be 1..500 columns and 1..200 rows")
        return width, rows

    async def connection(self, reader, writer):
        try:
            from platform_support import peer_identity

            peer_pid, peer_uid = peer_identity(writer.get_extra_info("socket"))
            if peer_uid != os.getuid():
                raise ValueError("Runner accepts only its local user")
            line = await asyncio.wait_for(reader.readline(), 3)
            if not line.endswith(b"\n") or len(line) > 1048576:
                raise ValueError("Invalid request frame")
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("Runner request must be an object")
            result = await self.dispatch(request, peer_pid)
            raw = (
                json.dumps({"ok": True, "result": result}, ensure_ascii=False, allow_nan=False).encode()
                + b"\n"
            )
            if len(raw) > MAX_FRAME:
                raise ValueError("Snapshot exceeds protocol limit")
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error, asyncio.TimeoutError) as error:
            raw = json.dumps({"ok": False, "error": str(error)}).encode() + b"\n"
        except Exception as error:
            self.health.record("rpc", error)
            raw = (
                json.dumps(
                    {"ok": False, "error": "Runner request failed; inspect monitor_faults and service.log"}
                ).encode()
                + b"\n"
            )
        try:
            writer.write(raw)
            await asyncio.wait_for(writer.drain(), 2)
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    def scheduled_samples(self):
        samples = {sid: w.metadata() for sid, w in self.workers.items()}
        for schedule in self.events.schedules():
            sid = schedule["sid"]
            if schedule["enabled"] and sid not in samples:
                try:
                    row = self.store.get(sid).info()
                    samples[sid] = {
                        "sid": sid,
                        "pty_owned": False,
                        "turn_status": row.get("turn_status", "unknown"),
                        "native_process_state": row["observed_process_state"],
                        "busy": row["busy"],
                        "coverage": "saved_manifest; no Runner PTY",
                    }
                except (OSError, ValueError):
                    samples[sid] = {
                        "sid": sid,
                        "pty_owned": False,
                        "turn_status": "unknown",
                        "coverage": "manifest_unavailable",
                    }
        return samples

    async def poll(self):
        while not self.stopping.is_set():
            now = time.monotonic()
            for worker in tuple(self.workers.values()):
                phase = "worker_poll"
                try:
                    worker.session.poll()
                    if worker.lease and process_state(worker.lease["identity"]) == "exited":
                        worker.lease = None
                        worker.emit("runner.frontend_exited")
                    if (
                        not worker.session.closed
                        and now - worker.last_sample >= self.settings.data["runner"]["observation_seconds"]
                    ):
                        phase = "sample"
                        worker.last_sample = now
                        await worker.sample()
                        worker.health.clear("sample")
                        worker.health.clear("readiness")
                    if worker.session.exiting and not worker.session.closed:
                        phase = "worker_poll"
                        try:
                            resumed = worker.recover_exit()
                        except Exception as error:
                            worker.emit("runner.restart_failed", error_type=type(error).__name__)
                            resumed = False
                        if not resumed:
                            worker.close("child-exit")
                    worker.health.clear("worker_poll")
                except Exception as error:
                    worker.native_observation_ready = False
                    worker.health.record(phase, error)
            try:
                if now >= self.next_event_tick:
                    schedules = await asyncio.to_thread(self.events.schedules)
                    wall = time.time()
                    due = any(r["enabled"] and r["next_due"] <= wall for r in schedules)
                    samples = self.scheduled_samples() if due else None
                    for event in await asyncio.to_thread(self.events.tick, wall, samples):
                        self.pending.append(
                            (
                                event["target"],
                                "runner.cruise",
                                "confirmed",
                                {"event_id": event["id"], "data": event["data"]},
                            )
                        )
                    # Reconcile native IDs before evaluating completion triggers,
                    # including turns that start and finish between two polls.
                    await self.dispatcher.tick()
                    all_samples = {sid: w.metadata() for sid, w in self.workers.items()}
                    await asyncio.to_thread(self.events.tick_rules, all_samples, wall)
                    rules = await asyncio.to_thread(self.events.rules)
                    receipts = await asyncio.to_thread(self.events.receipts, pending=True)
                    for sid, w in self.workers.items():
                        timers = [
                            r
                            for r in rules
                            if r["rule"]["target"] == sid
                            and r["rule"]["enabled"]
                            and r["next_due"] is not None
                            and r["count"] < r["rule"]["max_events"]
                        ]
                        current = min(timers, key=lambda r: r["next_due"], default=None)
                        w.next_due = current["next_due"] if current else None
                        w.timer = (
                            f"{current['id']} {current['count']}/{current['rule']['max_events']}"
                            if current
                            else None
                        )
                        waiting = [
                            r for r in receipts if r["event"]["target"] == sid and r["status"] == "queued"
                        ]
                        w.delivery_reason = waiting[0]["reason"] if waiting else None
                    next_due = min(
                        (r["next_due"] for r in schedules if r["enabled"]),
                        default=wall + self.event_scan_seconds,
                    )
                    self.next_event_tick = now + max(0, min(self.event_scan_seconds, next_due - wall))
                while self.pending:
                    item = self.pending[0]
                    await asyncio.to_thread(self.events.observe, *item)
                    if self.pending and self.pending[0] is item:
                        self.pending.popleft()
                self.storage_error = None
            except sqlite3.Error as error:
                self.storage_error = type(error).__name__
            if now >= self.last_heartbeat + self.settings.data["runner"]["heartbeat_seconds"]:
                try:
                    counts = await asyncio.to_thread(self.events.pending_counts)
                    for sid, worker in self.workers.items():
                        worker.pending_event_count = counts.get(sid, 0)
                except sqlite3.Error as error:
                    self.storage_error = type(error).__name__
            if now - self.last_heartbeat >= self.settings.data["runner"]["heartbeat_seconds"]:
                atomic_json(self.events.root / "service.json", self.state())
                self.last_heartbeat = now
            self.health.clear("poll")
            self.health.clear("rpc")
            try:
                await asyncio.wait_for(self.stopping.wait(), self.settings.data["runner"]["poll_seconds"])
            except asyncio.TimeoutError:
                pass

    async def supervise_poll(self):
        # A monitor bug must not own the lifetime of every agent PTY. Keep RPC,
        # manual I/O and process ownership alive while retrying observations.
        failures = 0
        while not self.stopping.is_set():
            try:
                await self.poll()
            except Exception as error:
                self.health.record("poll", error)
                for worker in self.workers.values():
                    worker.native_observation_ready = False
                failures += 1
                try:
                    await asyncio.wait_for(self.stopping.wait(), min(5, 0.25 * 2 ** min(failures, 4)))
                except asyncio.TimeoutError:
                    pass

    async def run(self):
        descriptor = os.open(self.events.root / "service.lock", os.O_CREAT | os.O_RDWR, 0o600)
        server = None
        poller = None
        path = socket_path(self.root)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.events.recover()
            private_socket_directory(path)
            path.unlink(missing_ok=True)
            server = await asyncio.start_unix_server(self.connection, path=str(path), limit=1048577)
            path.chmod(0o600)
            atomic_json(self.events.root / "service.json", self.state())
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                loop.add_signal_handler(sig, self.stopping.set)
            poller = asyncio.create_task(self.supervise_poll())
            await self.stopping.wait()
        finally:
            if server:
                server.close()
                await server.wait_closed()
            if poller:
                poller.cancel()
                try:
                    await poller
                except asyncio.CancelledError:
                    pass
                except Exception as error:
                    self.storage_error = "poll_failed_" + type(error).__name__
            for worker in self.workers.values():
                worker.close("runner-stop")
            for item in self.pending:
                try:
                    await asyncio.to_thread(self.events.observe, *item)
                except sqlite3.Error:
                    break
            if server:
                atomic_json(
                    self.events.root / "service.json",
                    {**self.state(), "reachable": False, "stopped_at": stamp()},
                )
                path.unlink(missing_ok=True)
            os.close(descriptor)


def main():
    path, args = extract_config(os.sys.argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner-config")
    arguments = parser.parse_args(args)
    asyncio.run(Service(Config(path), RunnerSettings(arguments.runner_config)).run())


if __name__ == "__main__":
    main()
