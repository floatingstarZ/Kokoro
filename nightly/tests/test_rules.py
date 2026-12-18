"""Rule persistence, true PTY submission receipts, and rate-limit regression."""

import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import fixtures
from kokoro_config import Config
from runner_protocol import Endpoint
from codex_adapter import NativeObserver
from runner_rules import RuleStore
from runner_delivery import DraftEvidence
from session_store import SessionStore
from session_export import export_session


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sessions = SessionStore(Path(self.tmp.name) / "sessions")
        self.parent = self.sessions.create(self.tmp.name, "parent")
        self.store = RuleStore(self.sessions.root)

    def rule(self, **kw):
        return {
            "id": "progress",
            "trigger": {"type": "interval", "seconds": 10},
            "message": "check progress",
            **kw,
        }

    def test_same_text_requires_new_adjacent_turn_or_explicit_native_id(self):
        from runner_delivery import observed_turn

        row = {"previous_turn": "first", "submitted_message": "same", "native_turn": None}
        users = [("first", "same"), ("first", "same")]
        self.assertIsNone(observed_turn(row, users))
        self.assertIsNone(observed_turn(row, [("second", "same")]))
        self.assertEqual(observed_turn(row, users + [("second", "same")]), "second")
        intervening = users + [("manual", "new"), ("third", "same")]
        self.assertIsNone(observed_turn(row, intervening))
        row["native_turn"] = "third"
        self.assertEqual(observed_turn(row, intervening), "third")

    def test_recovery_budget_persists_and_never_queues_messages(self):
        sid = self.parent.sid
        for invalid in ("-1", "0", "6"):
            with self.assertRaises(ValueError):
                self.store.recovery(sid, invalid)
        self.store.recovery(sid, "2")
        self.assertEqual(self.store.claim_restart(sid), 1)
        reopened = RuleStore(self.sessions.root)
        self.assertEqual(reopened.claim_restart(sid), 2)
        self.assertIsNone(reopened.claim_restart(sid))
        reopened.recovery(sid, "1")
        reopened.recovery(sid, "off")
        self.assertIsNone(reopened.claim_restart(sid))
        self.assertEqual(reopened.tick_rules({sid: {"turn_status": "failed"}}), [])
        self.assertFalse(reopened.receipts())

    def test_cancel_without_id_includes_queued_last_tick(self):
        from timer_menu import timers

        sid = self.parent.sid
        self.store.apply(sid, self.rule(max_events=1), now=100)
        self.store.tick_rules({}, now=110)
        self.assertIn("排队中", " ".join(timers(self.parent)))
        self.store.apply(sid, self.rule(id="other"))
        with self.assertRaises(ValueError):
            timers(self.parent, "cancel")
        timers(self.parent, "cancel other")
        timers(self.parent, "cancel")
        self.assertEqual(self.store.receipts()[0]["status"], "cancelled")
        self.assertFalse(self.store.rules())

    def test_revision_conflicts_pause_resume_delete_and_reopen(self):
        saved = self.store.apply(self.parent.sid, self.rule(), now=100)
        self.assertEqual(saved["next_due"], 110)
        with self.assertRaisesRegex(ValueError, "revision"):
            self.store.apply(self.parent.sid, self.rule())
        self.store.apply(self.parent.sid, self.rule(message="changed"), revision=1, now=100)
        self.assertEqual(RuleStore(self.sessions.root).rules()[0]["revision"], 2)
        self.store.change(self.parent.sid, "progress", "pause")
        self.assertFalse(self.store.rules()[0]["rule"]["enabled"])
        self.store.change(self.parent.sid, "progress", "resume")
        self.assertTrue(self.store.rules()[0]["rule"]["enabled"])
        self.store.change(self.parent.sid, "progress", "delete")
        self.assertEqual(self.store.rules(), [])

    def test_rule_owner_can_see_last_receipt_sent_to_upper(self):
        self.store.apply(self.parent.sid, self.rule(target="upper_agent"), now=100)
        event = self.store.tick_rules({}, now=110)[0]
        self.store.update_delivery(event["id"], "completed", native_turn="upper-reply")
        self.assertEqual(self.store.latest_receipt(self.parent.sid)["native_turn"], "upper-reply")
        self.assertEqual(self.store.latest_receipt(event["target"])["status"], "completed")
        other = self.sessions.create(self.tmp.name, "other")
        self.assertIsNone(self.store.latest_receipt(other.sid))

    def test_target_sid_survives_rename_and_agent_alias(self):
        result = self.store.apply(self.parent.sid, self.rule(target="upper_agent"))
        child = self.sessions.upper_agent(self.parent.sid)
        self.assertEqual(result["rule"]["target"], child.sid)
        self.sessions.rename(self.parent.sid, "renamed")
        self.assertEqual(self.store.rules()[0]["rule"]["target"], child.sid)

    def test_invalid_fields_controls_and_intervals_rejected(self):
        for rule in (
            self.rule(trigger={"type": "interval", "seconds": float("nan")}),
            self.rule(message="escape\x1b[201~\r"),
            self.rule(extra="bad"),
            self.rule(enabled="yes"),
            self.rule(max_events=0),
            self.rule(target="missing"),
        ):
            with self.assertRaises(ValueError):
                self.store.apply(self.parent.sid, rule)
        self.assertEqual(self.store.rules(), [])

    def test_timer_merges_missed_intervals_and_unresolved_receipts(self):
        self.store.apply(self.parent.sid, self.rule(), now=100)
        made = self.store.tick_rules({}, now=145)
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]["data"]["missed_count"], 3)
        self.assertEqual(self.store.rules()[0]["next_due"], 150)
        self.store.update_delivery(made[0]["id"], "submitted", native_turn="turn")
        self.assertEqual(self.store.tick_rules({}, now=175), [])
        self.store.update_delivery(made[0]["id"], "completed")
        self.assertEqual(len(self.store.tick_rules({}, now=185)), 1)

    def test_idle_and_completion_rules_ignore_generated_turns_and_old_initial_state(self):
        self.store.apply(self.parent.sid, self.rule(trigger={"type": "turn_completed"}), now=100)
        samples = {self.parent.sid: {"turn_id": "old", "turn_status": "completed"}}
        self.assertEqual(self.store.tick_rules(samples, now=101), [])
        samples[self.parent.sid] = {"turn_id": "new", "turn_status": "active"}
        self.store.tick_rules(samples, now=102)
        samples[self.parent.sid]["turn_status"] = "completed"
        event = self.store.tick_rules(samples, now=103)[0]
        self.store.update_delivery(event["id"], "completed", native_turn="auto")
        samples[self.parent.sid]["turn_id"] = "auto"
        self.assertEqual(self.store.tick_rules(samples, now=110), [])
        self.store.change(self.parent.sid, "progress", "pause")
        self.store.apply(
            self.parent.sid, self.rule(id="idle", trigger={"type": "idle_for", "seconds": 10}), now=100
        )
        samples[self.parent.sid] = {
            "turn_id": "other",
            "turn_status": "completed",
            "idle_seconds": 11,
            "delivery_ready": False,
        }
        self.assertEqual(len(self.store.tick_rules(samples, now=112)), 1)

    def test_pausing_cancels_queued_but_preserves_submitted_and_restart_marks_unknown(self):
        self.store.apply(self.parent.sid, self.rule(), now=100)
        event = self.store.tick_rules({}, now=110)[0]
        self.store.change(self.parent.sid, "progress", "pause")
        self.assertEqual(self.store.receipts()[0]["status"], "cancelled")
        self.store.update_delivery(event["id"], "sending")
        self.store.recover()
        self.assertEqual(self.store.receipts()[0]["status"], "unknown")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.store.acknowledge(self.parent.sid, event["id"])

    def test_draft_protocol_fragmentation_paste_and_later_typing_block_auto_send(self):
        draft = DraftEvidence()
        for char in b"\x1b]10;rgb:ffff/ffff/ffff\x1b\\":
            draft.feed(bytes([char]))
        self.assertTrue(draft.empty)
        draft.feed(b"hi\r")
        self.assertFalse(draft.empty)
        draft.submitted()
        self.assertTrue(draft.empty)
        draft.feed(b"hi\rnew draft")
        draft.submitted()
        self.assertFalse(draft.empty)
        draft = DraftEvidence()
        draft.feed(b"\x1b[200~multi\nline\x1b[201~")
        self.assertFalse(draft.empty)
        draft.feed(b"\r")
        draft.submitted()
        self.assertTrue(draft.empty)

    def test_paused_or_already_claimed_events_cannot_start_another_attempt(self):
        self.store.apply(self.parent.sid, self.rule(), now=100)
        event = self.store.tick_rules({}, now=110)[0]
        self.store.change(self.parent.sid, "progress", "pause")
        self.assertFalse(self.store.claim(event["id"], "epoch", "message"))
        direct = {
            "id": "direct",
            "kind": "free",
            "source": "user",
            "target": self.parent.sid,
            "at": "2026-12-15T00:00:00+00:00",
            "message": "hello",
            "data": {"delivery": "auto_when_ready"},
        }
        self.store.enqueue(direct)
        self.assertTrue(self.store.claim("direct", "epoch", "hello"))
        self.assertFalse(self.store.claim("direct", "epoch", "hello"))

    def test_auto_enqueue_rejects_terminal_controls_atomically(self):
        event = {
            "id": "bad",
            "kind": "free",
            "source": "user",
            "target": self.parent.sid,
            "at": "2026-12-15T00:00:00+00:00",
            "message": "\x1b[201~\runsafe",
            "data": {"delivery": "auto_when_ready"},
        }
        with self.assertRaises(ValueError):
            self.store.enqueue(event)
        self.assertEqual(self.store.events(self.parent.sid), [])
        self.assertEqual(self.store.receipts(), [])

    def test_structured_task_complete_error_is_failed_and_export_is_failed(self):
        folder = self.parent.home / "sessions"
        folder.mkdir(parents=True)
        error = {"message": "rate limit exceeded", "codex_error_info": "rate_limit_exceeded"}
        rows = [
            {"type": "session_meta", "payload": {"id": "native", "cwd": str(Path(self.tmp.name))}},
            {"type": "event_msg", "payload": {"type": "user_message", "turn_id": "turn", "message": "work"}},
            {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "turn", "error": error}},
        ]
        (folder / "rollout-native.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        emitted = []
        observer = NativeObserver(self.parent, lambda kind, **data: emitted.append((kind, data)))
        observer.scan()
        self.assertEqual(observer.status, "failed")
        self.assertEqual(emitted[-1][1]["error"], error)
        self.assertEqual(export_session(self.parent)["exchanges"][0]["status"], "failed")

    def rate_sample(self, turn="limited", status="failed", code="rate_limit_exceeded", **fields):
        return {self.parent.sid: {"turn_id": turn, "turn_status": status, "turn_error_code": code, **fields}}

    def test_rate_trigger_requires_structured_code_and_records_evidence_once(self):
        self.store.apply(
            self.parent.sid, self.rule(trigger={"type": "rate_limit_exceeded"}, delivery="notify"), now=100
        )
        self.store.tick_rules(self.rate_sample(turn=None, status="idle", code=None), now=101)
        for turn, status, code in (
            ("quoted", "completed", None),
            ("generic", "failed", "other_error"),
            ("candidate", "failed", None),
        ):
            self.assertEqual(
                self.store.tick_rules(
                    self.rate_sample(
                        turn, status, code, last_signal={"code": "rate_limit_text", "confidence": "candidate"}
                    ),
                    now=102,
                ),
                [],
            )
        event = self.store.tick_rules(self.rate_sample(), now=103)[0]
        self.assertEqual(event["kind"], "alert")
        self.assertEqual(event["data"]["observe_sid"], self.parent.sid)
        self.assertEqual(event["data"]["native_turn"], "limited")
        self.assertEqual(event["data"]["confidence"], "confirmed")
        self.assertEqual(event["data"]["signal_source"], "native_jsonl")
        self.assertEqual(event["data"]["error_code"], "rate_limit_exceeded")
        self.assertEqual(self.store.tick_rules(self.rate_sample(), now=110), [])
        self.assertEqual(RuleStore(self.sessions.root).tick_rules(self.rate_sample(), now=111), [])
        self.assertEqual(len(self.store.receipts()), 1)

    def test_rate_trigger_ignores_initial_history_missing_workers_and_generated_turns(self):
        self.store.apply(self.parent.sid, self.rule(trigger={"type": "rate_limit_exceeded"}), now=100)
        self.assertEqual(self.store.tick_rules({}, now=101), [])
        self.assertIsNone(self.store.rules()[0]["signal"])
        self.assertEqual(self.store.tick_rules(self.rate_sample("old"), now=102), [])
        event = self.store.tick_rules(self.rate_sample("new"), now=104)[0]
        self.store.update_delivery(event["id"], "completed", native_turn="generated")
        self.assertEqual(self.store.tick_rules(self.rate_sample("generated"), now=106), [])
        self.store.change(self.parent.sid, "progress", "pause")
        self.assertEqual(self.store.tick_rules(self.rate_sample("paused"), now=108), [])
        self.store.change(self.parent.sid, "progress", "resume")
        self.assertEqual(self.store.tick_rules(self.rate_sample("old-on-resume"), now=110), [])
        self.assertEqual(len(self.store.tick_rules(self.rate_sample("after-resume"), now=112)), 1)

    def test_rate_trigger_waits_for_first_native_history_scan_before_baselining(self):
        self.store.apply(self.parent.sid, self.rule(trigger={"type": "rate_limit_exceeded"}), now=100)
        self.assertEqual(
            self.store.tick_rules(
                self.rate_sample(turn=None, status="idle", code=None, native_observation_ready=False), now=101
            ),
            [],
        )
        self.assertIsNone(self.store.rules()[0]["signal"])
        self.assertEqual(
            self.store.tick_rules(self.rate_sample("restored", native_observation_ready=True), now=102), []
        )
        self.assertEqual(
            len(self.store.tick_rules(self.rate_sample("new", native_observation_ready=True), now=104)), 1
        )

    def test_rate_trigger_cooldown_coalesce_and_limits_preserve_existing_policy(self):
        self.store.apply(
            self.parent.sid,
            self.rule(trigger={"type": "rate_limit_exceeded"}, cooldown_seconds=10, max_events=2),
            now=100,
        )
        self.store.tick_rules(self.rate_sample(turn=None, status="idle", code=None), now=101)
        first = self.store.tick_rules(self.rate_sample("one"), now=102)[0]
        self.assertEqual(self.store.tick_rules(self.rate_sample("cooling"), now=104), [])
        self.assertEqual(self.store.tick_rules(self.rate_sample("pending"), now=114), [])
        self.store.update_delivery(first["id"], "completed")
        self.assertEqual(len(self.store.tick_rules(self.rate_sample("two"), now=116)), 1)
        self.assertEqual(self.store.tick_rules(self.rate_sample("over-limit"), now=130), [])

    def test_rate_trigger_rejects_seconds_and_deduplicates_same_turn_after_state_changes(self):
        with self.assertRaisesRegex(ValueError, "seconds"):
            self.store.apply(
                self.parent.sid, self.rule(trigger={"type": "rate_limit_exceeded", "seconds": 10})
            )
        self.store.apply(
            self.parent.sid, self.rule(trigger={"type": "rate_limit_exceeded"}, coalesce=False), now=100
        )
        self.store.tick_rules(self.rate_sample(turn=None, status="idle", code=None), now=101)
        event = self.store.tick_rules(self.rate_sample(), now=102)[0]
        self.store.update_delivery(event["id"], "completed")
        self.store.tick_rules(self.rate_sample(status="active", code=None), now=104)
        self.assertEqual(self.store.tick_rules(self.rate_sample(), now=106), [])
        self.assertEqual(self.store.rules()[0]["count"], 1)

    def test_native_rate_error_cannot_leak_into_next_turn_or_abort(self):
        folder = self.parent.home / "sessions"
        folder.mkdir(parents=True)
        path = folder / "rollout-native.jsonl"
        error = {"message": "rate limit exceeded", "codex_error_info": "rate_limit_exceeded"}
        rows = [
            {"type": "session_meta", "payload": {"id": "native", "cwd": self.tmp.name}},
            {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "old", "error": error}},
        ]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        emitted = []
        observer = NativeObserver(self.parent, lambda kind, **data: emitted.append((kind, data)))
        observer.scan()
        self.assertEqual(observer.error_turn_id, "old")
        self.assertEqual(observer.turn_id, "old")
        with path.open("a") as f:
            f.write(json.dumps({"type": "turn_context", "payload": {"turn_id": "next"}}) + "\n")
        observer.scan()
        self.assertIsNone(observer.error)
        self.assertIsNone(observer.error_turn_id)
        self.assertNotIn("error", emitted[-1][1])
        with path.open("a") as f:
            f.write(
                json.dumps({"type": "event_msg", "payload": {"type": "turn_aborted", "turn_id": "next"}})
                + "\n"
            )
        observer.scan()
        self.assertEqual(observer.status, "interrupted")
        self.assertIsNone(observer.error)

    def test_same_failed_turn_with_new_structured_error_emits_confirmed_evidence(self):
        folder = self.parent.home / "sessions"
        folder.mkdir(parents=True)
        path = folder / "rollout-native.jsonl"
        rows = [
            {"type": "session_meta", "payload": {"id": "native", "cwd": self.tmp.name}},
            {"type": "event_msg", "payload": {"type": "turn_failed", "turn_id": "turn"}},
        ]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        emitted = []
        observer = NativeObserver(self.parent, lambda kind, **data: emitted.append((kind, data)))
        observer.scan()
        count = len(emitted)
        error = {"codex_error_info": "rate_limit_exceeded"}
        with path.open("a") as f:
            f.write(
                json.dumps(
                    {
                        "type": "event_msg",
                        "payload": {"type": "task_complete", "turn_id": "turn", "error": error},
                    }
                )
                + "\n"
            )
        observer.scan()
        self.assertEqual(len(emitted), count + 1)
        self.assertEqual(emitted[-1][1]["error"], error)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.Sandbox()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        env = patch.dict(os.environ, self.fixture.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.config = Config(self.fixture.config_path)
        self.endpoint = Endpoint(self.config)
        self.endpoint.ensure()
        self.addCleanup(self.stop_service)
        self.store = self.fixture.store

    def stop_service(self):
        state = self.endpoint.status()
        if state.get("reachable"):
            self.endpoint.instance_id = state["instance_id"]
            self.endpoint.call("stop")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.endpoint.status().get("observed_process_state") == "exited":
                return
            time.sleep(0.03)
        self.fail("Runner did not stop its owned PTYs")

    def wait(self, predicate, description, timeout=6):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.03)
        self.fail(description)

    def open(self, session):
        return fixtures.Remote(self.endpoint, session.sid)

    def rules(self):
        return RuleStore(self.endpoint.root)

    def enqueue(self, session, message="自动巡航\n继续推进", **data):
        return self.rules().enqueue(
            {
                "id": "auto-event",
                "kind": "free",
                "source": "user",
                "target": session.sid,
                "at": "2026-12-15T00:00:00+00:00",
                "message": message,
                "data": {"delivery": "auto_when_ready", **data},
            }
        )

    def test_detached_multiline_event_has_one_native_turn_and_completed_receipt(self):
        session = self.store.create(self.fixture.work, "delivery")
        remote = self.open(session)
        self.enqueue(session)
        time.sleep(0.4)
        self.assertEqual(self.rules().receipts()[0]["status"], "queued")
        remote.close()
        self.wait(
            lambda: self.rules().receipts()[0]["status"] == "completed", "event not delivered", timeout=10
        )
        exchanges = export_session(session)["exchanges"]
        self.assertEqual(len(exchanges), 1)
        self.assertIn("[KoKoRo event:auto-event]", exchanges[0]["user"])
        self.assertIn("自动巡航\n继续推进", exchanges[0]["user"])
        self.assertEqual(self.rules().receipts()[0]["native_turn"], exchanges[0]["turn_id"])
        time.sleep(0.4)
        self.assertEqual(len(export_session(session)["exchanges"]), 1)

    def test_busy_and_unsubmitted_draft_remain_queued(self):
        session = self.store.create(self.fixture.work, "draft")
        remote = self.open(session)
        remote.send(b"draft")
        self.enqueue(session)
        remote.close()
        self.wait(lambda: "draft" in (self.rules().receipts()[0]["reason"] or ""), "draft not blocked")
        self.assertEqual(export_session(session)["exchanges"], [])

    def test_active_parent_is_not_interrupted_by_a_timer_event(self):
        session = self.store.create(self.fixture.work, "active")
        remote = self.open(session)
        remote.send(b"WAIT\r")
        self.wait(lambda: session.manifest["turn_status"] == "active", "WAIT turn not active")
        self.enqueue(session)
        remote.close()
        self.wait(lambda: "busy" in (self.rules().receipts()[0]["reason"] or ""), "active turn not protected")
        self.assertEqual(session.manifest["turn_status"], "active")
        self.assertEqual(len(export_session(session)["exchanges"]), 1)

    def test_timer_rule_delivers_to_original_sid_and_pause_stops_next_event(self):
        session = self.store.create(self.fixture.work, "timer")
        remote = self.open(session)
        rules = self.rules()
        rules.apply(
            session.sid,
            {
                "id": "periodic",
                "trigger": {"type": "interval", "seconds": 0.3},
                "message": "定时检查",
                "max_events": 1,
            },
        )
        remote.close()
        self.wait(
            lambda: bool(rules.receipts()) and rules.receipts()[0]["status"] == "completed",
            "timer not submitted",
            timeout=10,
        )
        self.assertEqual(len(export_session(session)["exchanges"]), 1)
        rules.change(session.sid, "periodic", "pause")
        time.sleep(0.5)
        self.assertEqual(len(rules.receipts()), 1)

    def test_confirmed_rate_limit_signal_comes_from_native_error_and_stops_delivery(self):
        session = self.store.create(self.fixture.work, "rate-limit")
        remote = self.open(session)
        remote.send(b"RATE_LIMIT\r")
        self.wait(
            lambda: any(r["code"] == "rate_limit_exceeded" for r in self.rules().observations(session.sid)),
            "rate error not captured",
        )
        signal = next(r for r in self.rules().observations(session.sid) if r["code"] == "rate_limit_exceeded")
        self.assertEqual(signal["confidence"], "confirmed")
        # The native launcher writes its manifest independently from Runner observations.
        self.wait(lambda: session.manifest["turn_status"] == "failed", "native failure not persisted")
        self.enqueue(session)
        remote.close()
        self.wait(
            lambda: "review" in (self.rules().receipts()[0]["reason"] or ""), "failed target not blocked"
        )
        self.assertEqual(len(export_session(session)["exchanges"]), 1)

    def test_expiration_and_unknown_do_not_blindly_resend(self):
        session = self.store.create(self.fixture.work, "unknown")
        remote = self.open(session)
        self.enqueue(session)
        self.rules().update_delivery("auto-event", "unknown", reason="simulated lost acknowledgement")
        remote.close()
        time.sleep(0.6)
        self.assertEqual(self.rules().receipts()[0]["status"], "unknown")
        self.assertEqual(export_session(session)["exchanges"], [])

    def test_attached_event_expires_without_submission(self):
        session = self.store.create(self.fixture.work, "expires")
        self.open(session)
        rules = self.rules()
        rules.apply(
            session.sid,
            {
                "id": "expires",
                "trigger": {"type": "interval", "seconds": 0.1},
                "message": "expired request",
                "while_attached": False,
                "ttl_seconds": 0.1,
                "max_events": 1,
            },
        )
        self.wait(
            lambda: bool(rules.receipts()) and rules.receipts()[0]["status"] == "expired",
            "event did not expire",
        )
        self.assertEqual(export_session(session)["exchanges"], [])

    def test_upper_context_and_manual_cli_save_the_same_parent_rule(self):
        parent = self.store.create(self.fixture.work, "context")
        child = self.store.upper_agent(parent.sid)
        (child.home / "AGENTS.md").write_text("User preferences remain here.\n")
        self.open(child)
        instructions = (child.home / "AGENTS.md").read_text()
        self.assertIn(parent.sid, instructions)
        self.assertIn("User preferences remain here.", instructions)
        self.assertIn("rules apply", instructions)
        self.assertTrue((child.home / "skills/kokoro-upper/SKILL.md").exists())
        path = self.fixture.root / "rule.json"
        path.write_text(
            json.dumps({"id": "manual", "trigger": {"type": "interval", "seconds": 60}, "message": "check"})
        )
        result = self.fixture.call("rules", "apply", parent.sid, "--file", str(path), entry="runner.sh")
        self.assertEqual(json.loads(result.stdout)["rule"]["target"], parent.sid)
        listed = self.fixture.call("rules", "list", parent.sid, entry="runner.sh")
        self.assertEqual(json.loads(listed.stdout)[0]["id"], "manual")

    def test_rate_trigger_delivers_parent_failure_to_independent_upper_agent(self):
        parent = self.store.create(self.fixture.work, "limit-parent")
        child = self.store.upper_agent(parent.sid)
        parent_remote = self.open(parent)
        child_remote = self.open(child)
        child_remote.close()
        rules = self.rules()
        template = json.loads((child.home / "skills/kokoro-upper/examples/rate_limit.json").read_text())
        rules.apply(parent.sid, template)
        self.wait(lambda: rules.rules(parent.sid)[0]["signal"] is not None, "no rule baseline")
        parent_remote.send(b"RATE_LIMIT\r")
        self.wait(
            lambda: bool(rules.receipts(child.sid)) and rules.receipts(child.sid)[0]["status"] == "completed",
            "rate event not delivered to upper",
            timeout=10,
        )
        receipt = rules.receipts(child.sid)[0]
        self.assertEqual(receipt["event"]["data"]["trigger"], "rate_limit_exceeded")
        self.assertEqual(receipt["event"]["data"]["observe_sid"], parent.sid)
        parent_turn = export_session(parent)["exchanges"][0]
        self.assertEqual(parent_turn["status"], "failed")
        self.assertEqual(receipt["event"]["data"]["native_turn"], parent_turn["turn_id"])
        self.assertEqual(len(export_session(parent)["exchanges"]), 1)
        self.assertEqual(len(export_session(child)["exchanges"]), 1)
        time.sleep(0.4)
        self.assertEqual(len(rules.receipts(child.sid)), 1)

    def test_rate_trigger_ignores_screen_quotation_and_generic_failure(self):
        parent = self.store.create(self.fixture.work, "limit-evidence")
        remote = self.open(parent)
        rules = self.rules()
        rules.apply(
            parent.sid,
            {
                "id": "limit",
                "trigger": {"type": "rate_limit_exceeded"},
                "message": "check error",
                "delivery": "notify",
            },
        )
        self.wait(lambda: rules.rules(parent.sid)[0]["signal"] is not None, "no rule baseline")
        remote.send(b"Explain rate limit exceeded\r")
        self.wait(lambda: parent.manifest["turn_status"] == "completed", "quoted turn not complete")
        self.assertFalse(any(o["code"] == "rate_limit_text" for o in rules.observations(parent.sid)))
        self.assertEqual(rules.receipts(), [])
        remote.send(b"FAIL\r")
        self.wait(lambda: parent.manifest["turn_status"] == "failed", "generic failure not complete")
        self.assertEqual(rules.receipts(), [])
        remote.send(b"RATE_LIMIT\r")
        self.wait(lambda: bool(rules.receipts()), "confirmed rate did not trigger")
        self.assertEqual(rules.receipts()[0]["event"]["data"]["confidence"], "confirmed")

    def test_restoring_failed_native_history_does_not_fire_until_a_new_rate_error(self):
        parent = self.store.create(self.fixture.work, "restored-limit")
        parent.bind("native-history")
        folder = parent.home / "sessions"
        folder.mkdir(parents=True)
        rows = [
            {"type": "session_meta", "payload": {"id": "native-history", "cwd": str(self.fixture.work)}},
            {
                "type": "event_msg",
                "payload": {
                    "type": "task_complete",
                    "turn_id": "old-limit",
                    "error": {"codex_error_info": "rate_limit_exceeded", "message": "rate limit exceeded"},
                },
            },
        ]
        (folder / "rollout-native-history.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        rules = self.rules()
        rules.apply(
            parent.sid,
            {
                "id": "limit",
                "trigger": {"type": "rate_limit_exceeded"},
                "message": "inspect new error",
                "delivery": "notify",
            },
        )
        remote = self.open(parent)
        self.wait(lambda: rules.rules(parent.sid)[0]["signal"] is not None, "restored history not baselined")
        time.sleep(0.4)
        self.assertEqual(rules.receipts(), [])
        remote.send(b"RATE_LIMIT\r")
        self.wait(lambda: bool(rules.receipts()), "new rate error not triggered")
        self.assertNotEqual(rules.receipts()[0]["event"]["data"]["native_turn"], "old-limit")
