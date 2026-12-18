from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

from kokoro.infra.agent import AgentActivity, AgentBudget, AgentControlSession, AgentRunConfig, run_agent
from kokoro.infra.artifacts import ArtifactStore
from kokoro.infra.env import parse_env_lines, redact_mapping
from kokoro.infra.llm.gateway import LLMRequest, ProviderConfig, call_llm_once
from kokoro.infra.process import ProcessRunner
from kokoro.infra.trajectory.capture_proxy import (
    CaptureBudgetConfig,
    CaptureHTTPServer,
    CaptureProxyConfig,
    CaptureProxyState,
    comparable_units_from_body,
    is_prefix_units,
    read_chunked,
    redact_headers,
    relay_response_body,
    request_linkage,
)
from kokoro.infra.trajectory.codex_oauth_proxy import normalize_response_payload
from kokoro.infra.trajectory.events import summarize_trajectory


class FakeHTTPResponse:
    status = 200
    def __enter__(self):
        return self
    def __exit__(self, *_args):
        return None
    def read(self):
        return json.dumps({"choices": [{"message": {"content": "pong"}}], "usage": {"total_tokens": 5}}).encode()


class FakeUpstreamHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        payload = json.dumps({"echo_bytes": len(body), "usage": {"input_tokens": 2, "output_tokens": 1}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Set-Cookie", "session=upstream-secret")
        self.end_headers()
        self.wfile.write(payload)


class InfrastructureTests(unittest.TestCase):
    def test_env_parser_and_recursive_redaction(self) -> None:
        self.assertEqual(parse_env_lines('export A="x"\nB=y\n'), {"A": "x", "B": "y"})
        self.assertEqual(redact_mapping({"api_key": "secret", "nested": {"token": "x"}}), {"api_key": "<redacted>", "nested": {"token": "<redacted>"}})

    def test_artifact_store_and_process_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = ArtifactStore(Path(temporary) / "artifacts")
            ref = store.put_text("stable", logical_name="test/value.txt")
            self.assertEqual(store.read_text(ref), "stable")
            result = ProcessRunner(store).run([sys.executable, "-c", "print('ok')"], logical_prefix="smoke")
            self.assertTrue(result.ok)
            self.assertEqual(store.read_text(result.stdout).strip(), "ok")

    def test_gateway_returns_structured_response(self) -> None:
        provider = ProviderConfig("test", api_key="secret", base_url="https://example.test/v1")
        response = call_llm_once(LLMRequest.from_prompt("ping"), provider=provider, opener=lambda *_args, **_kwargs: FakeHTTPResponse())
        self.assertTrue(response.ok)
        self.assertEqual(response.response_text, "pong")
        self.assertEqual(response.usage, {"total_tokens": 5})

    def test_agent_runner_writes_native_and_normalized_trajectories(self) -> None:
        script = "import json,sys; sys.stdin.read(); print(json.dumps({'type':'thread.started','thread_id':'t1'})); print(json.dumps({'type':'item.completed','item':{'type':'command_execution','command':'pwd','status':'completed'}})); print(json.dumps({'type':'turn.completed','usage':{'input_tokens':3,'output_tokens':2}}))"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = AgentRunConfig(workspace=root, runs_root=root / "runs", command=[sys.executable, "-c", script], timeout_sec=5)
            result = run_agent("do it", config)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.trajectory_summary["event_count"], 3)
            self.assertEqual(result.trajectory_summary["tool_call_count"], 1)
            self.assertEqual(result.trajectory_summary["thread_ids"], ["t1"])
            self.assertTrue((Path(result.run_dir) / "manifest.json").is_file())

    def test_agent_control_workspace_activity_and_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "session"
            session = AgentControlSession(root, session_id="s1", budget=AgentBudget(max_requests=2, max_tokens=10))
            session.bootstrap(prompt_template="Goal: {objective}", values={"objective": "test"})
            session.record(AgentActivity("decision", "Proposed a reversible action.", files_changed=["a.py"]))
            session.spend(requests=1, tokens=4)
            self.assertEqual(session.budget.tokens_used, 4)
            self.assertEqual(summarize_trajectory(root / "trajectory" / "activity.jsonl")["event_count"], 3)
            with self.assertRaises(RuntimeError):
                session.spend(tokens=7)

    def test_prefix_chain_linkage_and_lossless_sse(self) -> None:
        first = json.dumps({"input": [{"type": "message", "role": "user", "content": "a"}]}).encode()
        second = json.dumps({"input": [{"type": "message", "role": "user", "content": "a"}, {"type": "function_call_output", "call_id": "c1", "output": "ok"}], "client_metadata": {"thread_id": "t1", "turn_id": "u1"}}).encode()
        first_units, _, _ = comparable_units_from_body(first)
        second_units, _, _ = comparable_units_from_body(second)
        self.assertTrue(is_prefix_units(first_units, second_units))
        different_model = json.dumps({"model": "other", "input": [{"type": "message", "role": "user", "content": "a"}]}).encode()
        different_model_units, _, _ = comparable_units_from_body(different_model)
        self.assertFalse(is_prefix_units(first_units, different_model_units))
        self.assertEqual(request_linkage(second)["call_ids"], ["c1"])
        self.assertEqual(request_linkage(second)["thread_id"], "t1")
        linked = json.dumps({"input": [], "client_metadata": {"x-codex-turn-metadata": json.dumps({"kokoro_session_id": "s1"})}}).encode()
        self.assertEqual(request_linkage(linked)["kokoro_session_id"], "s1")
        self.assertEqual(redact_headers({"Authorization": "secret", "Content-Type": "x"})["Authorization"], "<REDACTED>")
        source = io.BytesIO(b'data: {"type":"response.completed"}\n\ndata: {"type":"must.not.be.read"}\n\n')
        captured, relayed = io.BytesIO(), io.BytesIO()
        relay_response_body(source, captured, relayed, "text/event-stream")
        self.assertNotIn(b"must.not.be.read", captured.getvalue())

    def test_capture_proxy_forwards_and_persists_one_request(self) -> None:
        from kokoro.infra.trajectory.capture_proxy import PrefixDedupCaptureProxy
        with tempfile.TemporaryDirectory() as temporary:
            upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeUpstreamHandler)
            upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
            upstream_thread.start()
            output = Path(temporary) / "captures"
            config = CaptureProxyConfig("127.0.0.1", 0, f"http://127.0.0.1:{upstream.server_port}", output, budget=CaptureBudgetConfig(max_requests=10))
            state = CaptureProxyState(config)
            proxy = CaptureHTTPServer(("127.0.0.1", 0), state)
            proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
            proxy_thread.start()
            try:
                body = json.dumps({"messages": [{"role": "user", "content": "ping"}]}).encode()
                request = Request(f"http://127.0.0.1:{proxy.server_port}/v1/chat/completions", data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer local"})
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(json.load(response)["echo_bytes"], len(body))
            finally:
                proxy.shutdown()
                proxy.server_close()
                upstream.shutdown()
                upstream.server_close()
            capture_dirs = [path for path in output.iterdir() if path.is_dir()]
            self.assertEqual(len(capture_dirs), 1)
            self.assertEqual(json.loads((capture_dirs[0] / "response_body.json").read_text())["usage"]["output_tokens"], 1)
            self.assertEqual(json.loads((capture_dirs[0] / "request_headers.json").read_text())["Authorization"], "<REDACTED>")
            self.assertEqual(json.loads((capture_dirs[0] / "response_headers.json").read_text())["Set-Cookie"], "<REDACTED>")
            self.assertEqual(state.budget["requests_forwarded"], 1)

    def test_capture_state_persists_and_only_compares_adjacent_posts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "captures"
            config = CaptureProxyConfig("127.0.0.1", 0, "http://127.0.0.1:9", output)
            state = CaptureProxyState(config)
            first = json.dumps({"messages": [{"role": "user", "content": "a"}]}).encode()
            second = json.dumps({"messages": [{"role": "user", "content": "b"}]}).encode()
            extended = json.dumps({"messages": [{"role": "user", "content": "a"}, {"role": "user", "content": "c"}]}).encode()
            self.assertEqual(state.plan(output / "one", first)["event"], "new_chain")
            self.assertEqual(state.plan(output / "two", second)["event"], "new_chain")
            self.assertEqual(state.plan(output / "three", extended)["event"], "new_chain")
            restored = CaptureProxyState(config)
            self.assertEqual(restored.chains, state.chains)
            restored.next_id()
            self.assertGreater(restored.counter, state.counter)

    def test_chunked_request_reader_validates_framing(self) -> None:
        source = io.BytesIO(b"4;foo=bar\r\ntest\r\n3\r\n123\r\n0\r\nX-Test: ok\r\n\r\n")
        self.assertEqual(read_chunked(source), b"test123")
        with self.assertRaises(OSError):
            read_chunked(io.BytesIO(b"4\r\ntest\n0\r\n\r\n"))

    def test_codex_additional_tools_remains_untouched(self) -> None:
        tool = {"type": "additional_tools", "role": "developer", "tools": [{"type": "custom", "name": "exec"}]}
        normalized = normalize_response_payload({"model": "m", "input": [tool], "stream": True}, "fallback")
        self.assertEqual(normalized["input"][0], tool)
        self.assertNotIn("content", normalized["input"][0])

    def test_summary_tolerates_unparsed_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "events.jsonl"
            path.write_text('{"type":"ok"}\nnot-json\n', encoding="utf-8")
            summary = summarize_trajectory(path)
            self.assertEqual(summary["event_count"], 2)


if __name__ == "__main__":
    unittest.main()
