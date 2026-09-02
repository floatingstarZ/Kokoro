"""Optional Hermes-backed Codex OAuth bridge migrated from HAI 040/043.

It converts OpenAI chat/responses traffic to the Codex OAuth Responses API.
Hermes remains an optional runtime dependency and owns token discovery/refresh;
Kokoro never writes the OAuth token to its traces.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, BinaryIO, Callable

from ..runlog import append_jsonl, utc_now

DEFAULT_IDENTITY = "You are a helpful coding assistant."
PASSTHROUGH_INPUT_TYPES = {"additional_tools", "function_call", "function_call_output", "message", "reasoning"}
TERMINAL_EVENT_TYPES = {"response.completed", "response.incomplete", "response.failed"}
_TRACE_LOCK = threading.Lock()


def now_id(prefix: str) -> str:
    return f"{prefix}_{time.time_ns()}_{uuid.uuid4().hex}"


def normalize_content_blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "input_text", "text": content}]
    if not isinstance(content, list):
        return [{"type": "input_text", "text": str(content)}]
    blocks: list[dict[str, Any]] = []
    for block in content:
        if isinstance(block, str):
            blocks.append({"type": "input_text", "text": block})
        elif isinstance(block, dict):
            current = dict(block)
            if current.get("type") == "text":
                current["type"] = "input_text"
            if current.get("type") == "image_url":
                image = current.get("image_url")
                current = {"type": "input_image", "image_url": image.get("url") if isinstance(image, dict) else image}
            blocks.append(current)
    return blocks


def normalize_input_items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, str):
        return [{"role": "user", "content": normalize_content_blocks(value)}]
    if not isinstance(value, list):
        return [{"role": "user", "content": normalize_content_blocks(value)}]
    normalized: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            normalized.append({"role": "user", "content": normalize_content_blocks(item)})
            continue
        current = dict(item)
        if current.get("type") not in PASSTHROUGH_INPUT_TYPES and current.get("role"):
            current["content"] = normalize_content_blocks(current.get("content", ""))
        normalized.append(current)
    return normalized


def normalize_response_payload(payload: dict[str, Any], default_model: str, force_model: str = "") -> dict[str, Any]:
    value = {key: item for key, item in payload.items() if item is not None}
    extra = value.pop("extra_body", None)
    if isinstance(extra, dict):
        for key, item in extra.items():
            value.setdefault(key, item)
    value.update({"model": force_model or str(value.get("model") or default_model), "instructions": str(value.get("instructions") or DEFAULT_IDENTITY), "input": normalize_input_items(value.get("input", "")), "store": False})
    allowed = {"model", "instructions", "input", "tools", "store", "reasoning", "include", "tool_choice", "parallel_tool_calls", "prompt_cache_key", "service_tier", "stream"}
    return {key: item for key, item in value.items() if key in allowed}


def chat_to_response_payload(payload: dict[str, Any], default_model: str, force_model: str = "") -> dict[str, Any]:
    instructions: list[str] = []
    items: list[dict[str, Any]] = []
    for message in payload.get("messages") or []:
        if not isinstance(message, dict):
            continue
        role, content = str(message.get("role") or "user"), message.get("content", "")
        if role == "system":
            instructions.append(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
        else:
            items.append({"role": role, "content": normalize_content_blocks(content)})
    return normalize_response_payload({"model": payload.get("model"), "instructions": "\n\n".join(instructions) or DEFAULT_IDENTITY, "input": items, "tools": payload.get("tools"), "tool_choice": payload.get("tool_choice"), "parallel_tool_calls": payload.get("parallel_tool_calls"), "reasoning": payload.get("reasoning"), "include": payload.get("include"), "stream": bool(payload.get("stream"))}, default_model, force_model)


def parse_sse_events(raw: bytes) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in raw.decode(errors="replace").replace("\r\n", "\n").split("\n\n"):
        data = "\n".join(line.removeprefix("data:").strip() for line in block.splitlines() if line.startswith("data:")).strip()
        if not data or data == "[DONE]":
            continue
        try:
            value = json.loads(data)
            if isinstance(value, dict):
                events.append(value)
        except json.JSONDecodeError:
            pass
    return events


def read_sse_until_terminal(upstream: BinaryIO, on_chunk: Callable[[bytes], None] | None = None) -> bytes:
    chunks: list[bytes] = []
    event_lines: list[bytes] = []
    while True:
        try:
            line = upstream.readline()
        except http.client.IncompleteRead as exc:
            line = exc.partial or b""
        if line:
            chunks.append(line)
            event_lines.append(line)
            if on_chunk:
                on_chunk(line)
        if not line or line in {b"\n", b"\r\n"}:
            block, event_lines = b"".join(event_lines), []
            if any(event.get("type") in TERMINAL_EVENT_TYPES for event in parse_sse_events(block)):
                return b"".join(chunks)
            if not line:
                return b"".join(chunks)


def extract_response_text(body: dict[str, Any]) -> str:
    if isinstance(body.get("output_text"), str):
        return body["output_text"]
    return "".join(str(content["text"]) for item in body.get("output") or [] if isinstance(item, dict) for content in item.get("content") or [] if isinstance(content, dict) and isinstance(content.get("text"), str))


def collect_sse_to_response(raw: bytes, model: str) -> dict[str, Any]:
    final: dict[str, Any] | None = None
    output: list[dict[str, Any]] = []
    deltas: list[str] = []
    for event in parse_sse_events(raw):
        event_type = str(event.get("type") or "")
        if event_type in TERMINAL_EVENT_TYPES and isinstance(event.get("response"), dict):
            final = dict(event["response"])
        elif event_type == "response.output_item.done" and isinstance(event.get("item"), dict):
            output.append(event["item"])
        elif "output_text.delta" in event_type and isinstance(event.get("delta"), str):
            deltas.append(event["delta"])
    text = "".join(deltas)
    final = final or {"id": now_id("resp"), "object": "response", "created_at": int(time.time()), "status": "completed", "model": model}
    if output:
        final["output"] = output
    elif not final.get("output") and text:
        final["output"] = [{"id": now_id("msg"), "type": "message", "status": "completed", "role": "assistant", "content": [{"type": "output_text", "text": text, "annotations": []}]}]
    final.setdefault("usage", {})
    final.setdefault("output", [])
    final["output_text"] = extract_response_text(final) or text
    return final


class HermesCodexRuntime:
    def __init__(self, hermes_root: Path, model: str, timeout_sec: float) -> None:
        self.hermes_root, self.default_model, self.timeout_sec = hermes_root, model, timeout_sec
        root = str(hermes_root)
        if root not in sys.path:
            sys.path.insert(0, root)
        try:
            from hermes_constants import get_hermes_home
            from hermes_cli.codex_models import get_codex_model_ids
            from hermes_cli.env_loader import load_hermes_dotenv
            from hermes_cli.runtime_provider import resolve_runtime_provider
        except ImportError as exc:
            raise RuntimeError(f"Hermes runtime not importable from {hermes_root}: {exc}") from exc
        load_hermes_dotenv(hermes_home=get_hermes_home(), project_env=hermes_root / ".env")
        self._resolve, self._models = resolve_runtime_provider, get_codex_model_ids

    def resolve(self) -> dict[str, str]:
        value = self._resolve(requested="openai-codex", explicit_base_url=None)
        result = {"provider": str(value.get("provider") or ""), "base_url": str(value.get("base_url") or "").rstrip("/"), "api_key": str(value.get("api_key") or ""), "source": str(value.get("source") or "")}
        if result["provider"] != "openai-codex" or not result["base_url"] or not result["api_key"]:
            raise RuntimeError("Hermes did not resolve a usable openai-codex runtime")
        return result

    def models(self) -> list[str]:
        runtime = self.resolve()
        try:
            rows = list(self._models(runtime["api_key"]))
        except Exception:
            rows = []
        return list(dict.fromkeys([self.default_model, *map(str, rows)]))


class ProxyState:
    runtime: HermesCodexRuntime
    local_api_key: str
    force_model: str
    trace_path: Path | None


class CodexProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "KokoroCodexOAuthProxy/1.0"
    @property
    def state(self) -> ProxyState:
        return self.server.state  # type: ignore[attr-defined]
    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))
    def _send_json(self, status: int, payload: dict[str, Any]) -> bytes:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.wfile.write(body)
        return body
    def _authorized(self) -> bool:
        if not self.state.local_api_key or self.headers.get("Authorization", "") == f"Bearer {self.state.local_api_key}":
            return True
        self._send_json(401, {"error": {"type": "authentication_error", "message": "invalid local proxy API key"}})
        return False
    def _trace(self, **record: Any) -> None:
        if self.state.trace_path:
            with _TRACE_LOCK:
                append_jsonl(self.state.trace_path, {"timestamp": utc_now(), **record})
    def do_GET(self) -> None:
        if not self._authorized():
            return
        if self.path.split("?", 1)[0] not in {"/v1/models", "/models"}:
            self._send_json(404, {"error": {"type": "not_found"}})
            return
        self._send_json(200, {"object": "list", "data": [{"id": model, "object": "model", "created": 0, "owned_by": "kokoro"} for model in self.state.runtime.models()]})
    def do_POST(self) -> None:
        if not self._authorized():
            return
        try:
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("body must be an object")
        except (json.JSONDecodeError, ValueError) as exc:
            self._send_json(400, {"error": {"type": "invalid_request_error", "message": str(exc)}})
            return
        path = self.path.split("?", 1)[0]
        as_chat = path in {"/v1/chat/completions", "/chat/completions"}
        if path not in {"/v1/responses", "/responses", "/v1/chat/completions", "/chat/completions"}:
            self._send_json(404, {"error": {"type": "not_found"}})
            return
        outgoing = chat_to_response_payload(payload, self.state.runtime.default_model, self.state.force_model) if as_chat else normalize_response_payload(payload, self.state.runtime.default_model, self.state.force_model)
        if as_chat and outgoing.get("stream"):
            self._send_json(400, {"error": {"type": "unsupported_request_error", "message": "streaming chat/completions is unsupported; use /v1/responses"}})
            return
        self._proxy(outgoing, as_chat)

    def _proxy(self, payload: dict[str, Any], as_chat: bool) -> None:
        trace_id = now_id("codex_proxy")
        binding = {"capture_request_id": self.headers.get("X-Kokoro-Capture-Request-Id") or self.headers.get("X-HAI-Capture-Request-Id"), "capture_request_sha256": self.headers.get("X-Kokoro-Capture-Request-SHA256") or self.headers.get("X-HAI-Capture-Request-SHA256")}
        client_stream = bool(payload.get("stream"))
        try:
            runtime = self.state.runtime.resolve()
            request = urllib.request.Request(f"{runtime['base_url']}/responses", data=json.dumps({**payload, "stream": True}).encode(), headers={"Authorization": f"Bearer {runtime['api_key']}", "Content-Type": "application/json", "Accept": "text/event-stream", "User-Agent": "kokoro-codex-oauth-proxy/1.0"}, method="POST")
            upstream = urllib.request.urlopen(request, timeout=self.state.runtime.timeout_sec)
        except urllib.error.HTTPError as exc:
            body = exc.read()
            self._trace(trace_id=trace_id, event="upstream_http_error", status_code=exc.code, terminal_sha256=hashlib.sha256(body).hexdigest(), **binding)
            self.send_response(exc.code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        except Exception as exc:
            body = self._send_json(502, {"error": {"type": "upstream_error", "message": str(exc)}})
            self._trace(trace_id=trace_id, event="upstream_error", error_type=type(exc).__name__, terminal_sha256=hashlib.sha256(body).hexdigest(), **binding)
            return
        with upstream:
            if client_stream:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                raw = read_sse_until_terminal(upstream, lambda line: (self.wfile.write(line), self.wfile.flush()))
                self._trace(trace_id=trace_id, event="upstream_response", terminal_sha256=hashlib.sha256(raw).hexdigest(), **binding)
                return
            raw = read_sse_until_terminal(upstream)
            response = collect_sse_to_response(raw, str(payload.get("model") or self.state.runtime.default_model))
            if as_chat:
                response = {"id": response.get("id") or now_id("chatcmpl"), "object": "chat.completion", "created": int(time.time()), "model": payload.get("model"), "choices": [{"index": 0, "message": {"role": "assistant", "content": extract_response_text(response)}, "finish_reason": "stop"}], "usage": response.get("usage") or {}}
            body = json.dumps(response, ensure_ascii=False).encode()
            self._trace(trace_id=trace_id, event="upstream_response", response_body=response, terminal_sha256=hashlib.sha256(body).hexdigest(), **binding)
            self._send_json(200, response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hermes-backed Codex OAuth bridge")
    parser.add_argument("--host", default=os.environ.get("KOKORO_CODEX_PROXY_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("KOKORO_CODEX_PROXY_PORT", "8766")))
    parser.add_argument("--api-key", default=os.environ.get("KOKORO_CODEX_PROXY_API_KEY", "local-kokoro-proxy"))
    parser.add_argument("--model", default=os.environ.get("KOKORO_CODEX_PROXY_MODEL", "gpt-5.6-luna"))
    parser.add_argument("--no-force-model", action="store_true")
    parser.add_argument("--hermes-root", default=os.environ.get("KOKORO_HERMES_ROOT", str(Path.home() / "Desktop/work/hermes-agent")))
    parser.add_argument("--upstream-timeout", type=float, default=600)
    parser.add_argument("--trace-path", type=Path, default=None)
    args = parser.parse_args(argv)
    state = ProxyState()
    state.runtime = HermesCodexRuntime(Path(args.hermes_root).expanduser().resolve(), args.model, args.upstream_timeout)
    state.runtime.resolve()  # readiness check without printing the token
    state.local_api_key = args.api_key
    state.force_model = "" if args.no_force_model else args.model
    state.trace_path = args.trace_path
    server = ThreadingHTTPServer((args.host, args.port), CodexProxyHandler)
    server.state = state  # type: ignore[attr-defined]
    print(f"Kokoro Codex OAuth proxy: http://{args.host}:{args.port}/v1", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
