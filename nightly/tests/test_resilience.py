"""Real mock PTYs survive monitor/parser faults; no network or model requests."""

import asyncio
import base64
from contextlib import redirect_stdout
import io
import os
import signal
import time
import unittest
from unittest.mock import patch

import fixtures
from kokoro_config import Config
from runner_health import Faults
from runner_protocol import Endpoint, RunnerSettings
from runner_service import Service
from runner_delivery import ready_reason
from session_export import export_session


class HealthTests(unittest.TestCase):
    def test_fault_log_retains_stack_but_not_exception_text_and_throttles_repeats(self):
        health = Faults("synthetic")
        out = io.StringIO()
        with redirect_stdout(out):
            for _ in range(3):
                try:
                    raise IndexError("PRIVATE_PROMPT_OR_SECRET")
                except IndexError as error:
                    health.record("sample", error)
        self.assertNotIn("PRIVATE_PROMPT_OR_SECRET", out.getvalue())
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        self.assertEqual(health.active["sample"]["count"], 3)
        self.assertTrue(health.active["sample"]["stack"])


class RunnerFaultPTYTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = fixtures.Sandbox()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        env = patch.dict(os.environ, self.fixture.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.config = Config(self.fixture.config_path)
        os.environ["KOKORO_CONFIG"] = str(self.config.path)
        os.environ["KOKORO_SESSION_ROOT"] = str(self.fixture.store.root)
        self.service = Service(self.config, RunnerSettings())
        self.service.settings.data["runner"]["observation_seconds"] = 0.1
        self.endpoint = Endpoint(self.config)
        self.previous_signals = {
            s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
        }
        self.task = asyncio.create_task(self.service.run())
        self.addAsyncCleanup(self.close_service)
        await self.wait(lambda: self.endpoint.socket.exists(), "Runner socket missing")
        self.endpoint.instance_id = self.service.instance

    async def close_service(self):
        self.service.stopping.set()
        await asyncio.wait_for(self.task, 8)
        loop = asyncio.get_running_loop()
        for sig, handler in self.previous_signals.items():
            loop.remove_signal_handler(sig)
            signal.signal(sig, handler)

    async def wait(self, predicate, description, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            await asyncio.sleep(0.02)
        self.fail(description)

    async def call(self, operation, **kwargs):
        return await asyncio.to_thread(self.endpoint.call, operation, **kwargs)

    async def open(self, name):
        session = self.fixture.store.create(self.fixture.work, name)
        result = await self.call("open", sid=session.sid, width=100, rows=24, arguments=[], frontend="native")
        worker = self.service.workers[session.sid]
        await self.wait(
            lambda: (
                worker.native_observation_ready
                and b"MOCK_TUI_READY" in b"".join(v for _, v in worker.raw_output)
            ),
            "mock not ready",
        )
        return session, worker, result["lease"]

    async def send(self, worker, lease, data):
        return await self.call(
            "input",
            sid=worker.managed.sid,
            epoch=worker.epoch,
            lease=lease,
            data=base64.b64encode(data).decode(),
        )

    async def test_sample_failure_holds_only_target_delivery_and_recovers_same_pid(self):
        parent, bad, lease = await self.open("sample-fault")
        other, good, other_lease = await self.open("unaffected")
        pid = bad.session.pid
        with patch.object(bad.observer, "scan", side_effect=IndexError("PRIVATE_FAULT_TEXT")):
            await self.wait(lambda: "sample" in bad.health.active, "sample fault not isolated")
            state = await self.call("status")
            self.assertEqual(state["monitor_status"], "degraded")
            self.assertFalse(self.task.done())
            await self.send(good, other_lease, b"healthy input\r")
            await self.wait(lambda: bool(export_session(other)["exchanges"]), "unaffected PTY stopped")
            self.service.events.apply(
                parent.sid,
                {
                    "id": "timer",
                    "trigger": {"type": "interval", "seconds": 0.1},
                    "message": "one automatic message",
                    "max_events": 1,
                },
            )
            await self.call("detach", sid=parent.sid, epoch=bad.epoch, lease=lease)
            await self.wait(lambda: bool(self.service.events.receipts(parent.sid)), "event not queued")
            await asyncio.sleep(0.2)
            self.assertEqual(self.service.events.receipts(parent.sid)[0]["status"], "queued")
            self.assertEqual(export_session(parent)["exchanges"], [])
        await self.wait(lambda: not bad.health.active, "sample did not recover")
        await self.wait(
            lambda: self.service.events.receipts(parent.sid)[0]["status"] == "completed",
            "queued event not confirmed after recovery",
        )
        self.assertEqual(bad.session.pid, pid)
        self.assertEqual(len(export_session(parent)["exchanges"]), 1)

    async def test_global_monitor_exception_retains_socket_and_manual_io(self):
        parent, worker, lease = await self.open("global-fault")
        with patch.object(self.service.events, "tick_rules", side_effect=IndexError("private")):
            self.service.next_event_tick = 0
            await self.wait(lambda: "poll" in self.service.health.active, "supervisor did not record failure")
            self.assertTrue((await self.call("status"))["reachable"])
            self.assertIn("suspended", ready_reason(worker))
            await self.send(worker, lease, b"still connected\r")
            await self.wait(
                lambda: b"reply:still connected" in b"".join(v for _, v in worker.raw_output),
                "manual I/O stopped",
            )
            self.assertFalse(worker.session.closed)
            self.assertFalse(self.task.done())
        await self.wait(lambda: not self.service.health.active, "monitor did not recover")
        await self.wait(lambda: worker.native_observation_ready, "observations not revalidated")

    async def test_heartbeat_write_failure_does_not_stop_owned_pty(self):
        parent, worker, lease = await self.open("heartbeat-fault")
        with patch("runner_service.atomic_json", side_effect=OSError("private path")):
            self.service.last_heartbeat = 0
            await self.wait(lambda: "poll" in self.service.health.active, "heartbeat fault not observed")
            self.assertTrue((await self.call("status"))["reachable"])
            self.assertFalse(worker.session.closed)
            await self.send(worker, lease, b"after heartbeat failure\r")
            await self.wait(
                lambda: b"reply:after heartbeat failure" in b"".join(v for _, v in worker.raw_output),
                "heartbeat failure stopped input",
            )
        await self.wait(lambda: not self.service.health.active, "heartbeat did not recover")

    async def test_readiness_failure_is_reported_without_breaking_raw_poll(self):
        parent, worker, lease = await self.open("readiness-fault")
        await self.call("detach", sid=parent.sid, epoch=worker.epoch, lease=lease)
        # Leave the next sample in the future so metadata is the fault boundary.
        worker.last_sample = time.monotonic() + 10
        worker.last_output = time.monotonic() - 1
        with patch("runner_delivery._ready_reason", side_effect=IndexError("private")):
            result = await self.call("raw_poll", sid=parent.sid, epoch=worker.epoch, raw_seq=0)
            self.assertTrue(result["data"])
            self.assertFalse(result["delivery_ready"])
            self.assertIn("readiness", worker.health.active)
        worker.last_sample = 0
        await self.wait(lambda: not worker.health.active, "readiness fault not cleared by successful sample")
