"""Minimal persistent Supervisor/Worker/Goal orchestration.

This is deliberately a thin host: Codex owns thread history and computation;
SQLite owns Goal/Job lifecycle, idempotency, and result delivery receipts.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .session_store import GoalRecord, JobRecord, SessionStore, SessionStoreError, utc_now
from .sessions import SessionController


def _now_plus(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _due(value: str | None) -> bool:
    if value is None:
        return True
    return datetime.fromisoformat(value) <= datetime.now(timezone.utc)


class SupervisorHost:
    """Coordinates a Supervisor session, one Goal fork, and Worker jobs."""

    def __init__(self, store: SessionStore, controller: SessionController) -> None:
        self.store = store
        self.controller = controller

    def create_goal(
        self,
        supervisor_session_id: str,
        objective: str,
        done_when: str,
        *,
        request_id: str | None = None,
        interval_seconds: int = 1_200,
    ) -> dict[str, Any]:
        request_id = request_id or str(uuid.uuid4())
        payload = {"supervisor_session_id": supervisor_session_id, "objective": objective, "done_when": done_when, "interval_seconds": interval_seconds}
        is_new, prior = self.store.begin_request("goal:create", request_id, "goal.create", payload)
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "result": prior.result}
        try:
            parent = self.store.require_session(supervisor_session_id)
            if not parent.native_thread_id:
                raise SessionStoreError("Supervisor session has no native thread")
            existing = [goal for goal in self.store.list_goals() if goal.supervisor_session_id == supervisor_session_id and goal.status in {"active", "paused", "blocked"}]
            if existing:
                raise SessionStoreError(f"Supervisor already has an unfinished Goal: {existing[0].goal_id}")
            goal_session_id = str(uuid.uuid4())
            self.controller.ensure_connected()
            forked = self.controller.client.fork_thread(supervisor_session_id, new_session_id=goal_session_id, ephemeral=False, deferGoalContinuation=True)
            goal = self.store.create_goal(supervisor_session_id=supervisor_session_id, goal_session_id=goal_session_id, objective=objective, done_when=done_when, interval_seconds=interval_seconds, next_wake=_now_plus(interval_seconds))
            result = {"goal": goal.to_dict(), "fork": forked}
            self.store.complete_request("goal:create", request_id, status="completed", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except Exception as exc:
            self.store.complete_request("goal:create", request_id, status="failed", result={"error": f"{type(exc).__name__}: {exc}"})
            raise

    def dispatch_job(self, goal_id: str, worker_session_id: str, objective: str | None = None, *, request_id: str | None = None) -> dict[str, Any]:
        goal = self.store.require_goal(goal_id)
        if goal.status != "active":
            raise SessionStoreError(f"Goal is not active: {goal.status}")
        if worker_session_id == goal.supervisor_session_id:
            raise SessionStoreError("Worker must use an independent session")
        if goal.goal_session_id and worker_session_id == goal.goal_session_id:
            raise SessionStoreError("Worker must not reuse the Goal fork session")
        unresolved = self.store.list_jobs(goal_id, statuses={"queued", "accepted", "running", "unknown"})
        if unresolved:
            raise SessionStoreError(f"Goal already has unresolved job: {unresolved[0].job_id}")
        request_id = request_id or str(uuid.uuid4())
        objective = objective or goal.objective
        is_new, prior = self.store.begin_request(goal_id, request_id, "job.dispatch", {"worker_session_id": worker_session_id, "objective": objective})
        if not is_new:
            return {"request_id": request_id, "idempotent_replay": True, "result": prior.result}
        job = self.store.create_job(goal_id=goal_id, worker_session_id=worker_session_id, objective=objective, request_id=request_id)
        try:
            sent = self.controller.send(worker_session_id, objective, request_id=request_id, wait=False)
            status = sent.get("result", {}).get("session", {}).get("status")
            job = self.store.update_job(job.job_id, status="unknown" if status == "unknown" else "accepted", result=sent.get("result"))
            result = {"job": job.to_dict(), "send": sent}
            self.store.complete_request(goal_id, request_id, status="accepted" if job.status == "accepted" else "unknown", result=result)
            return {"request_id": request_id, "idempotent_replay": False, "result": result}
        except Exception as exc:
            job = self.store.update_job(job.job_id, status="failed", result={"error": f"{type(exc).__name__}: {exc}"})
            self.store.complete_request(goal_id, request_id, status="failed", result={"job": job.to_dict()})
            raise

    def reconcile_job(self, job_id: str) -> JobRecord:
        job = self.store.require_job(job_id)
        session = self.store.require_session(job.worker_session_id)
        if job.status in {"completed", "failed", "cancelled"}:
            return job
        if session.status == "unknown":
            return self.store.update_job(job_id, status="unknown", result={"session": session.to_dict()})
        if session.status == "running":
            return self.store.update_job(job_id, status="running", result={"session": session.to_dict()})
        if session.status == "idle" and session.last_event:
            completion_id = f"{job_id}:{session.last_event_at or session.updated_at}"
            evidence = {"last_event": session.last_event, "last_event_type": session.last_event_type, "observed_at": session.last_event_at}
            return self.store.update_job(job_id, status="completed", completion_id=completion_id, result={"session": session.to_dict()}, evidence=evidence)
        if session.status in {"stopped", "error"}:
            return self.store.update_job(job_id, status="failed", result={"session": session.to_dict()})
        return job

    def deliver_job(self, job_id: str, *, wait: bool = False, request_id: str | None = None) -> dict[str, Any]:
        job = self.reconcile_job(job_id)
        if job.status != "completed" or not job.evidence:
            raise SessionStoreError(f"job is not complete with evidence: {job.status}")
        goal = self.store.require_goal(job.goal_id)
        delivery_id = request_id or str(uuid.uuid4())
        payload = {"goal_id": goal.goal_id, "job_id": job.job_id, "objective": job.objective, "result": job.result, "evidence": job.evidence}
        try:
            delivery = self.store.create_delivery(goal_id=goal.goal_id, job_id=job.job_id, target_session_id=goal.supervisor_session_id, payload=payload, delivery_id=delivery_id)
        except Exception:
            existing = self.store.get_delivery(delivery_id) or self.store.get_delivery_for_job(job.job_id, goal.supervisor_session_id)
            if existing is None:
                raise
            delivery = existing
        if delivery.status in {"delivered", "accepted"}:
            return {"delivery": delivery.to_dict(), "replayed": True}
        sent = self.controller.send(goal.supervisor_session_id, _delivery_text(payload), request_id=delivery.delivery_id, wait=wait)
        status = "delivered" if wait and sent.get("result", {}).get("session", {}).get("status") == "idle" else "accepted"
        delivery = self.store.update_delivery(delivery.delivery_id, status=status)
        return {"delivery": delivery.to_dict(), "send": sent, "replayed": False}

    def complete_goal(self, goal_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        goal = self.store.require_goal(goal_id)
        jobs = [self.reconcile_job(job.job_id) for job in self.store.list_jobs(goal_id)]
        if not jobs or any(job.status != "completed" or not job.evidence for job in jobs):
            raise SessionStoreError("Goal completion requires completed jobs with evidence")
        if goal.status in {"paused", "stopped", "complete"}:
            raise SessionStoreError(f"Goal cannot complete from status {goal.status}")
        updated = self.store.update_goal(goal_id, status="complete", next_wake=None)
        return {"goal": updated.to_dict(), "jobs": [job.to_dict() for job in jobs], "request_id": request_id}

    def pause_goal(self, goal_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        return {"goal": self.store.update_goal(goal_id, status="paused", next_wake=None).to_dict(), "request_id": request_id}

    def stop_goal(self, goal_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        return {"goal": self.store.update_goal(goal_id, status="stopped", next_wake=None).to_dict(), "request_id": request_id}

    def tick(self, goal_id: str, worker_session_id: str, *, request_id: str | None = None) -> dict[str, Any] | None:
        goal = self.store.require_goal(goal_id)
        if goal.status != "active" or not _due(goal.next_wake):
            return None
        self.store.update_goal(goal_id, next_wake=_now_plus(goal.interval_seconds))
        return self.dispatch_job(goal_id, worker_session_id, request_id=request_id)

    def status(self, goal_id: str) -> dict[str, Any]:
        goal = self.store.require_goal(goal_id)
        jobs = self.store.list_jobs(goal_id)
        deliveries = [delivery.to_dict() for job in jobs for delivery in self.store.list_deliveries(goal.supervisor_session_id, status=None) if delivery.job_id == job.job_id]
        return {"goal": goal.to_dict(), "jobs": [job.to_dict() for job in jobs], "deliveries": deliveries}


def _delivery_text(payload: dict[str, Any]) -> str:
    return "Worker completion for Goal {goal_id} / Job {job_id}:\n{result}\nEvidence: {evidence}".format(goal_id=payload["goal_id"], job_id=payload["job_id"], result=payload["result"], evidence=payload["evidence"])


__all__ = ["SupervisorHost"]
