"""Submit timers through the native CLI queue or a private app-server. Only native turn records confirm execution."""

import asyncio
import os
import subprocess
import time

from input_protocol import InputDraft
from native_controls import TerminalInput


class DraftEvidence(InputDraft):
    """Runner waits for the native turn before allowing another delivery."""

    def __init__(self):
        super().__init__()
        self.parser = TerminalInput(self.key, self.paste)

    @property
    def empty(self):
        return super().empty and not (self.awaiting or self.parser.pending or self.parser.pasting)

    def paste(self, active):
        if active:
            self.unknown()

    def key(self, data):
        if not self.parser.pasting:
            self.observe(data)

    def feed(self, data):
        self.parser.feed(data)

    def submitted(self):
        self.awaiting = False


def ready_reason(worker, allow_attached=False):
    try:
        return _ready_reason(worker, allow_attached)
    except Exception as error:
        health = getattr(worker, "health", None)
        if health is not None:
            health.record("readiness", error)
        return "readiness check failed; automatic delivery suspended"


def _ready_reason(worker, allow_attached=False):
    if worker.session.closed or worker.session.exiting:
        return "PTY closed"
    health = getattr(worker, "health", None)
    service = getattr(worker, "service", None)
    service_health = getattr(service, "health", None)
    if service_health is not None and service_health.active:
        return "Runner monitor degraded; automatic delivery suspended"
    if getattr(service, "storage_error", None):
        return "Runner storage unavailable; automatic delivery suspended"
    if health is not None and health.active:
        return "session monitor degraded; automatic delivery suspended"
    if not getattr(worker, "native_observation_ready", True):
        return "native history observation not ready"
    if worker.lease and not allow_attached:
        return "frontend attached; detach to allow automatic delivery"
    if worker.observer.status == "active":
        return "target busy"
    if worker.observer.status in ("unknown", "failed", "interrupted") or worker.observer.warning:
        return "target state requires review"
    if not worker.draft.empty:
        return "unsubmitted draft or input state unknown"
    if worker.session.to_child:
        return "input still pending"
    if not worker.observer.turns.native_id and not (allow_attached and worker.blank_start()):
        return "等待 Codex 保存原生会话 ID"
    return None


def queue_native(worker, message):
    """Target the existing thread and its own Codex home. No resume or PTY fallback."""
    binary = worker.service.config.data["codex"]["binary"]
    thread = worker.observer.turns.native_id
    result = subprocess.run(
        [binary, "queue", "--thread", thread, "--message", message],
        cwd=worker.session.workspace,
        env=dict(os.environ, CODEX_HOME=str(worker.managed.home)),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    return result.returncode


def observed_turn(row, users):
    # A timer submits the exact requested text. Never match a previous identical tick.
    anchor = row["previous_turn"]
    if anchor is None:
        marker = "[KoKoRo event:" + row["id"] + "]"
        return next((t for t, text in reversed(users) if t and text.startswith(marker)), None)
    if row["native_turn"]:
        return row["native_turn"] if (row["native_turn"], row["submitted_message"]) in users else None
    after = anchor == ""
    for turn, text in users:
        if turn == anchor:
            after = True
        elif after and turn:
            return turn if text == row["submitted_message"] else None
    return None


class Dispatcher:
    def __init__(self, service):
        self.service = service

    async def tick(self):
        store = self.service.events
        rows = await asyncio.to_thread(store.receipts, pending=True)
        now = time.time()
        issued = set()
        for row in rows:
            if row["status"] not in ("queued", "sending", "submitted", "unknown"):
                continue
            worker = self.service.workers.get(row["event"]["target"])
            if (
                row["status"] == "sending"
                and now - row["updated"] > 15
                and (not worker or not worker.native_observation_ready or worker.health.active)
            ):
                await asyncio.to_thread(
                    store.update_delivery,
                    row["id"],
                    "unknown",
                    reason="native confirmation unavailable; no automatic resend",
                )
                continue
            if row["status"] == "queued" and row["expires"] is not None and now >= row["expires"]:
                await asyncio.to_thread(store.update_delivery, row["id"], "expired", reason="event expired")
                continue
            if row["status"] != "queued":
                if worker and worker.native_observation_ready and not worker.health.active:
                    turn = observed_turn(row, worker.observer.users)
                    if turn:
                        status = worker.observer.outcomes.get(turn, "submitted")
                        if row["status"] == status and row["native_turn"] == turn:
                            continue
                        await asyncio.to_thread(
                            store.update_delivery, row["id"], status, native_turn=turn, reason=None
                        )
                    elif row["status"] == "submitted" and now - row["updated"] > 15:
                        await asyncio.to_thread(
                            store.update_delivery,
                            row["id"],
                            "unknown",
                            reason="turn left observation window; inspect native history",
                        )
                    elif row["status"] == "sending" and now - row["updated"] > 15:
                        await asyncio.to_thread(
                            store.update_delivery,
                            row["id"],
                            "unknown",
                            reason="submission receipt timed out; no automatic resend",
                        )
                continue
            if row["event"]["data"].get("delivery") != "auto_when_ready":
                continue
            live = row["event"]["data"].get("while_attached", False)
            reason = ready_reason(worker, allow_attached=live) if worker else "target has no Runner PTY"
            if not reason and (
                worker.managed.sid in issued
                or any(
                    r["id"] != row["id"]
                    and r["event"]["target"] == row["event"]["target"]
                    and r["status"] in ("sending", "submitted", "unknown")
                    for r in rows
                )
            ):
                reason = "earlier delivery unresolved"
            if reason:
                if row["reason"] != reason:
                    await asyncio.to_thread(store.update_delivery, row["id"], "queued", reason=reason)
                continue
            message = "[KoKoRo event:" + row["id"] + "]\n" + row["event"]["message"]
            previous = None
            if row["event"]["data"].get("trigger") == "interval":
                message = row["event"]["message"]
                previous = worker.observer.users[-1][0] if worker.observer.users else ""
            if not await asyncio.to_thread(store.claim, row["id"], worker.epoch, message, previous):
                continue
            reason = ready_reason(worker, allow_attached=live)
            if reason:
                await asyncio.to_thread(store.update_delivery, row["id"], "queued", reason=reason)
                continue
            issued.add(worker.managed.sid)
            try:
                if worker.service.config.backend == "app-server":
                    from app_transport import start_turn

                    try:
                        turn = await asyncio.to_thread(start_turn, worker, message)
                    except Exception as error:
                        status, detail = "unknown", f"app-server handoff: {type(error).__name__}"
                    else:
                        await asyncio.to_thread(
                            store.update_delivery, row["id"], "submitted", native_turn=turn, reason=None
                        )
                        continue
                elif not worker.observer.turns.native_id:
                    worker.start_first_turn(message)
                    status, detail = "sending", "first native prompt; awaiting native turn"
                else:
                    code = await asyncio.to_thread(queue_native, worker, message)
                    if code:
                        status, detail = "unknown", f"codex queue exited {code}; check CLI support and thread"
                    else:
                        status, detail = "sending", "accepted by codex queue; awaiting native turn"
            except subprocess.TimeoutExpired:
                status, detail = "unknown", "codex queue timed out; inspect native history"
            except (OSError, ValueError):
                status, detail = "unknown", "native handoff failed; inspect native history"
            await asyncio.to_thread(store.update_delivery, row["id"], status, reason=detail)
