"""Lossless OpenAI-compatible reverse proxy with prefix-chain indexing.

Derived from HAI 040/041/043. It captures raw transport evidence, redacts
credential-bearing headers, links Codex turns/tool calls, recognizes terminal
SSE events, enforces optional budgets, and indexes growing prompt prefixes.
Deleting superseded captures is opt-in; evidence is lossless by default.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import sys
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..runlog import atomic_write_json, append_jsonl, utc_now

SENSITIVE_HEADER_RE = re.compile(r"authorization|api[-_]?key|cookie|token|secret|credential", re.I)
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade"}
DROP_KEYS = {"system", "instructions", "tools", "tool_choice", "parallel_tool_calls", "functions", "function_call", "metadata"}
DROP_ROLES = {"system", "developer"}
SKILL_MARKERS = ("# skills", "### available skills", "<skills>", "</skills>", "how to use skills")
SSE_TERMINAL_MARKERS = (b'"type":"response.completed"', b'"type": "response.completed"', b'"type":"response.incomplete"', b'"type": "response.incomplete"', b'"type":"response.failed"', b'"type": "response.failed"')


@dataclass(frozen=True, slots=True)
class CaptureBudgetConfig:
    max_requests: int = 2_000
    max_input_tokens: int = 0
    max_output_tokens: int = 0
    max_total_tokens: int = 40_000_000
    chars_per_token: float = 4.0


@dataclass(frozen=True, slots=True)
class CaptureProxyConfig:
    listen_host: str
    listen_port: int
    upstream_base_url: str
    output_dir: Path
    redact_headers: bool = True
    tls_verify: bool = True
    write_text_views: bool = True
    delete_superseded: bool = False
    upstream_timeout_sec: float = 600
    budget: CaptureBudgetConfig = field(default_factory=CaptureBudgetConfig)
    ready_file: Path | None = None

    @property
    def listen_url(self) -> str:
        return f"http://{self.listen_host}:{self.listen_port}"

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["output_dir"] = str(self.output_dir)
        if self.ready_file is not None:
            value["ready_file"] = str(self.ready_file)
        value["listen_url"] = self.listen_url
        return value


def redact_headers(headers: dict[str, str], *, enabled: bool = True) -> dict[str, str]:
    return {key: ("<REDACTED>" if enabled and SENSITIVE_HEADER_RE.search(key) else value) for key, value in headers.items()}


def safe_name(path: str) -> str:
    value = path.strip("/") or "root"
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)[:120]


def read_chunked(rfile: Any) -> bytes:
    """Read an HTTP/1.1 chunked request while validating framing."""
    chunks: list[bytes] = []
    while True:
        line = rfile.readline()
        if not line:
            raise OSError("unexpected EOF while reading chunk size")
        try:
            size = int(line.split(b";", 1)[0].strip(), 16)
        except ValueError as exc:
            raise OSError(f"invalid chunk size: {line!r}") from exc
        if size == 0:
            # Consume trailers, including the final empty line.
            while True:
                trailer = rfile.readline()
                if trailer in (b"\r\n", b"\n", b""):
                    break
            break
        chunk = rfile.read(size)
        if len(chunk) != size:
            raise OSError(f"truncated chunk: received {len(chunk)} bytes, expected {size}")
        terminator = rfile.read(2)
        if terminator != b"\r\n":
            raise OSError(f"invalid chunk terminator: {terminator!r}")
        chunks.append(chunk)
    return b"".join(chunks)


def request_linkage(body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(body.decode()) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    client = payload.get("client_metadata") if isinstance(payload.get("client_metadata"), dict) else {}
    turn_metadata: dict[str, Any] = {}
    raw_turn_metadata = client.get("x-codex-turn-metadata")
    if isinstance(raw_turn_metadata, str):
        try:
            parsed_turn_metadata = json.loads(raw_turn_metadata)
            if isinstance(parsed_turn_metadata, dict):
                turn_metadata = parsed_turn_metadata
        except json.JSONDecodeError:
            pass
    items = payload.get("input") if isinstance(payload.get("input"), list) else payload.get("messages") if isinstance(payload.get("messages"), list) else []
    return {
        "model": payload.get("model"), "stream": payload.get("stream"),
        "prompt_cache_key": payload.get("prompt_cache_key"), "previous_response_id": payload.get("previous_response_id"),
        "thread_id": client.get("thread_id") or client.get("session_id"), "turn_id": client.get("turn_id"), "root_turn_id": client.get("root_turn_id"),
        "kokoro_session_id": turn_metadata.get("kokoro_session_id") or client.get("kokoro_session_id"),
        "input_item_types": [item.get("type") or item.get("role") for item in items if isinstance(item, dict)],
        "call_ids": sorted({str(item["call_id"]) for item in items if isinstance(item, dict) and item.get("call_id")}),
    }


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(filter(None, (_text(value.get(key)) for key in ("text", "content", "message", "input", "output"))))
    if isinstance(value, list):
        return "\n".join(filter(None, map(_text, value)))
    return ""


def _strip_for_prefix(value: Any) -> Any:
    if isinstance(value, dict):
        role = str(value.get("role") or value.get("type") or "").lower()
        text = _text(value).lower()
        if role in DROP_ROLES or any(marker in text for marker in SKILL_MARKERS):
            return None
        return {key: stripped for key, item in value.items() if key not in DROP_KEYS | {"id", "request_id"} and (stripped := _strip_for_prefix(item)) is not None}
    if isinstance(value, list):
        return [stripped for item in value if (stripped := _strip_for_prefix(item)) is not None]
    return value


def comparable_units_from_body(body: bytes) -> tuple[list[str], str, str]:
    raw_hash = hashlib.sha256(body).hexdigest()
    try:
        payload = json.loads(body.decode()) if body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        text = body.decode(errors="replace")
        return [hashlib.sha256(text.encode()).hexdigest()], text, raw_hash
    values: list[Any]
    if isinstance(payload, dict):
        sequence_key = next((key for key in ("messages", "input") if isinstance(payload.get(key), list)), None)
        if sequence_key is None:
            values = [payload]
        else:
            # Prefix matching must not merge requests that only happen to
            # share message items while changing model or generation options.
            # client_metadata is deliberately excluded because Codex updates
            # its turn/session bookkeeping on every request.
            envelope = {key: value for key, value in payload.items() if key not in {sequence_key, "client_metadata", "id", "request_id"}}
            values = [{"__kokoro_request_envelope__": _strip_for_prefix(envelope)}]
            values.extend(payload[sequence_key])
    else:
        values = [payload]
    stripped = [item for value in values if (item := _strip_for_prefix(value)) is not None]
    canonical = [json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":")) for item in stripped]
    return [hashlib.sha256(item.encode()).hexdigest() for item in canonical], "\n".join(canonical), raw_hash


def is_prefix_units(previous: list[str], current: list[str]) -> bool:
    return len(previous) <= len(current) and previous == current[: len(previous)]


def estimate_tokens(data: bytes, chars_per_token: float = 4.0) -> int:
    chars = len(data.decode(errors="replace"))
    return 0 if not chars else max(1, int(chars / max(chars_per_token, 1.0) + 0.999))


def extract_usage(value: Any) -> dict[str, int]:
    best = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    def visit(item: Any) -> None:
        if isinstance(item, dict):
            usage = item.get("usage") if isinstance(item.get("usage"), dict) else item
            aliases = {"input_tokens": ("input_tokens", "prompt_tokens"), "output_tokens": ("output_tokens", "completion_tokens"), "total_tokens": ("total_tokens",)}
            for target, keys in aliases.items():
                for key in keys:
                    try:
                        best[target] = max(best[target], int(usage.get(key) or 0))
                    except (TypeError, ValueError):
                        pass
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)
    visit(value)
    if not best["total_tokens"]:
        best["total_tokens"] = best["input_tokens"] + best["output_tokens"]
    return best


def usage_from_body(path: Path, chars_per_token: float) -> dict[str, int]:
    raw = path.read_bytes()
    candidates: list[dict[str, int]] = []
    for value in [raw.decode(errors="replace"), *[line.removeprefix("data:").strip() for line in raw.decode(errors="replace").splitlines() if line.strip().startswith("data:")]]:
        if not value or value == "[DONE]":
            continue
        try:
            candidates.append(extract_usage(json.loads(value)))
        except json.JSONDecodeError:
            pass
    result = {key: max((item[key] for item in candidates), default=0) for key in ("input_tokens", "output_tokens", "total_tokens")}
    if not result["output_tokens"]:
        result["output_tokens"] = estimate_tokens(raw, chars_per_token)
    if not result["total_tokens"]:
        result["total_tokens"] = result["input_tokens"] + result["output_tokens"]
    return result


def relay_response_body(response: Any, capture_stream: Any, client_stream: Any, content_type: str) -> None:
    if "event-stream" in content_type.lower():
        terminal = False
        while True:
            line = response.readline()
            if not line:
                break
            capture_stream.write(line)
            client_stream.write(line)
            client_stream.flush()
            terminal = terminal or any(marker in line for marker in SSE_TERMINAL_MARKERS)
            if terminal and line in {b"\n", b"\r\n"}:
                break
        return
    while chunk := response.read(65_536):
        capture_stream.write(chunk)
        client_stream.write(chunk)
        client_stream.flush()


def response_chunks(response: Any):
    """Yield response bytes and retain partial data from framing failures."""
    while True:
        try:
            chunk = response.read(65_536)
        except http.client.IncompleteRead as exc:
            if exc.partial:
                yield exc.partial
            raise
        if not chunk:
            return
        yield chunk


def _response_views(capture_dir: Path, path: Path, headers: dict[str, str], write_text: bool) -> None:
    content_type = headers.get("content-type", headers.get("Content-Type", "")).lower()
    if not any(kind in content_type for kind in ("text", "json", "event-stream")):
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    if write_text:
        (capture_dir / "response_body.txt").write_text(text, encoding="utf-8")
    if "event-stream" not in content_type:
        if write_text:
            try:
                atomic_write_json(capture_dir / "response_body.json", json.loads(text))
            except json.JSONDecodeError:
                pass
        return
    if "event-stream" in content_type:
        events: list[dict[str, Any]] = []
        for line in text.splitlines():
            value = line.removeprefix("data:").strip() if line.strip().startswith("data:") else ""
            if not value or value == "[DONE]":
                continue
            try:
                event = json.loads(value)
                events.append(event if isinstance(event, dict) else {"value": event})
            except json.JSONDecodeError:
                events.append({"type": "unparsed", "raw": value})
        with (capture_dir / "response_events.jsonl").open("w", encoding="utf-8") as handle:
            for event in events:
                handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def send_captured_json(handler: BaseHTTPRequestHandler, capture_dir: Path, status: int, payload: Any) -> None:
    """Return a proxy-generated JSON error and persist it as evidence."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Content-Length": str(len(body)), "Connection": "close"}
    atomic_write_json(capture_dir / "response_headers.json", headers)
    (capture_dir / "response_body.bin").write_bytes(body)
    atomic_write_json(capture_dir / "response_body.json", payload)
    handler.send_response(status)
    for key, value in headers.items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.close_connection = True
    handler.wfile.write(body)


@dataclass(slots=True)
class CaptureProxyState:
    config: CaptureProxyConfig
    counter: int = 0
    chains: list[dict[str, Any]] = field(default_factory=list)
    previous_post_dir: Path | None = None
    previous_post_units: list[str] = field(default_factory=list)
    post_lock: threading.Lock = field(default_factory=threading.Lock)
    lock: threading.RLock = field(default_factory=threading.RLock)
    budget: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = self.config.output_dir / "capture_manifest.json"
        budget_path = self.config.output_dir / "budget_state.json"
        if manifest_path.exists():
            value = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError(f"capture manifest must be an object: {manifest_path}")
            self.chains = list(value.get("chains") or [])
            self.counter = int(value.get("counter") or 0)
            if self.chains:
                latest = self.chains[-1]
                self.previous_post_dir = Path(latest["last_dir"]) if latest.get("last_dir") else None
                self.previous_post_units = list(latest.get("unit_hashes") or [])
        if budget_path.exists():
            value = json.loads(budget_path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError(f"budget state must be an object: {budget_path}")
            self.budget = value
        if not self.budget:
            self.budget = {"schema_version": "kokoro-capture-budget-v1", "requests_seen": 0, "requests_forwarded": 0, "requests_blocked": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "last_block_reason": None, "limits": asdict(self.config.budget)}

    def next_id(self) -> str:
        with self.lock:
            self.counter += 1
            # Persist the sequence before any upstream work so a restart
            # cannot reuse a request identifier after a crash window.
            self.save()
            return f"{self.counter:08d}-{uuid.uuid4().hex}"

    def save(self) -> None:
        atomic_write_json(self.config.output_dir / "budget_state.json", {**self.budget, "updated_at": utc_now()})
        atomic_write_json(self.config.output_dir / "capture_manifest.json", {"schema_version": "kokoro-prefix-capture-manifest-v1", "updated_at": utc_now(), "counter": self.counter, "config": self.config.to_dict(), "chains": self.chains, "budget": self.budget})

    def preflight(self, estimated: int) -> str | None:
        with self.lock:
            self.budget["requests_seen"] += 1
            limits = self.config.budget
            reason = None
            if limits.max_requests and self.budget["requests_forwarded"] >= limits.max_requests:
                reason = f"max_requests exceeded: {limits.max_requests}"
            elif limits.max_input_tokens and self.budget["input_tokens"] + estimated > limits.max_input_tokens:
                reason = f"max_input_tokens would exceed: {limits.max_input_tokens}"
            elif limits.max_output_tokens and self.budget["output_tokens"] >= limits.max_output_tokens:
                reason = f"max_output_tokens reached: {limits.max_output_tokens}"
            elif limits.max_total_tokens and self.budget["total_tokens"] + estimated > limits.max_total_tokens:
                reason = f"max_total_tokens would exceed: {limits.max_total_tokens}"
            if reason:
                self.budget["requests_blocked"] += 1
                self.budget["last_block_reason"] = reason
            self.save()
            return reason

    def record_usage(self, estimated: int, usage: dict[str, int]) -> None:
        with self.lock:
            self.budget["requests_forwarded"] += 1
            self.budget["input_tokens"] += usage["input_tokens"] or estimated
            self.budget["output_tokens"] += usage["output_tokens"]
            self.budget["total_tokens"] = self.budget["input_tokens"] + self.budget["output_tokens"]
            self.save()

    def plan(self, capture_dir: Path, body: bytes, method: str = "POST") -> dict[str, Any]:
        if method.upper() != "POST":
            return {"schema_version": "kokoro-prefix-capture-v1", "event": "non_post", "method": method.upper(), "chain_id": None, "unit_count": 0, "comparable_hash": None, "raw_request_hash": hashlib.sha256(body).hexdigest(), "superseded_dir": None, "delete_superseded": False}
        hashes, comparable, raw_hash = comparable_units_from_body(body)
        with self.lock:
            match = bool(self.previous_post_units and is_prefix_units(self.previous_post_units, hashes))
            now = utc_now()
            superseded = None
            if not match:
                chain_id, event = f"chain_{len(self.chains) + 1:04d}", "new_chain"
                self.chains.append({"chain_id": chain_id, "capture_count": 1, "superseded_count": 0, "unit_hashes": hashes, "last_dir": str(capture_dir), "started_at": now, "updated_at": now})
            else:
                chain = self.chains[-1]
                chain_id = chain["chain_id"]
                event = "prefix_extend" if len(hashes) > len(chain["unit_hashes"]) else "prefix_duplicate"
                superseded = self.previous_post_dir or chain.get("last_dir")
                chain.update({"capture_count": chain["capture_count"] + 1, "superseded_count": chain["superseded_count"] + 1, "unit_hashes": hashes, "last_dir": str(capture_dir), "updated_at": now})
            self.previous_post_dir = capture_dir
            self.previous_post_units = hashes
            self.save()
        return {"schema_version": "kokoro-prefix-capture-v1", "event": event, "method": "POST", "chain_id": chain_id, "unit_count": len(hashes), "comparable_hash": hashlib.sha256(comparable.encode()).hexdigest(), "raw_request_hash": raw_hash, "superseded_dir": str(superseded) if superseded else None, "delete_superseded": self.config.delete_superseded}

    def finalize(self, plan: dict[str, Any], capture_dir: Path, status: int | None) -> None:
        record = {**plan, "status": status, "capture_dir": str(capture_dir)}
        atomic_write_json(capture_dir / "dedup_metadata.json", record)
        append_jsonl(self.config.output_dir / "capture_events.jsonl", {"timestamp": utc_now(), **record})
        old = plan.get("superseded_dir")
        if self.config.delete_superseded and old and str(old) != str(capture_dir):
            old_path = Path(old)
            if old_path.is_dir():
                shutil.rmtree(old_path)


class CaptureHTTPServer(ThreadingHTTPServer):
    # Capture finalization writes evidence after the downstream response. Do
    # not abandon those workers when the server is shut down.
    daemon_threads = False

    def __init__(self, address: tuple[str, int], state: CaptureProxyState) -> None:
        super().__init__(address, PrefixDedupCaptureProxy)
        self.state = state


class PrefixDedupCaptureProxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    @property
    def state(self) -> CaptureProxyState:
        return self.server.state  # type: ignore[attr-defined]
    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))
    def do_HEAD(self) -> None: self._handle()
    def do_GET(self) -> None: self._handle()
    def do_POST(self) -> None:
        # Prefix comparison is defined over adjacent POSTs. Serialize POST
        # writers so concurrent turns cannot corrupt that ordering.
        with self.state.post_lock:
            self._handle()
    def do_PUT(self) -> None: self._handle()
    def do_PATCH(self) -> None: self._handle()
    def do_DELETE(self) -> None: self._handle()
    def do_OPTIONS(self) -> None: self._handle()

    def _request_body(self) -> bytes:
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            return read_chunked(self.rfile)
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _handle(self) -> None:
        config, request_id, body = self.state.config, self.state.next_id(), self._request_body()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        safe_path = safe_name(self.path)
        capture_dir = config.output_dir / f"{stamp}_{request_id}_{self.command}_{safe_path}"
        capture_dir.mkdir(parents=True)
        headers = {key: value for key, value in self.headers.items()}
        atomic_write_json(capture_dir / "request_headers.json", redact_headers(headers, enabled=config.redact_headers))
        (capture_dir / "request_body.bin").write_bytes(body)
        atomic_write_json(capture_dir / "request_metadata.json", {"schema_version": "kokoro-capture-request-v1", "request_id": request_id, "started_at": utc_now(), "method": self.command, "path": self.path, "request_bytes": len(body), "request_sha256": hashlib.sha256(body).hexdigest(), "linkage": request_linkage(body)})
        try:
            atomic_write_json(capture_dir / "request_body.json", json.loads(body.decode()))
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
        estimated = estimate_tokens(body, config.budget.chars_per_token)
        if reason := self.state.preflight(estimated):
            payload = {"error": {"type": "kokoro_agent_budget_exceeded", "message": reason}}
            send_captured_json(self, capture_dir, 429, payload)
            self.state.finalize({"event": "budget_blocked", "budget_reason": reason, "raw_request_hash": hashlib.sha256(body).hexdigest()}, capture_dir, 429)
            return
        plan = self.state.plan(capture_dir, body, self.command)
        upstream = urlsplit(config.upstream_base_url.rstrip("/"))
        if not upstream.hostname or upstream.scheme not in {"http", "https"}:
            payload = {"error": {"type": "invalid_upstream", "message": "upstream must be an http(s) URL"}}
            send_captured_json(self, capture_dir, 502, payload)
            self.state.finalize({**plan, "request_id": request_id, "proxy_error": "invalid_upstream"}, capture_dir, 502)
            return
        target_path = (upstream.path.rstrip("/") + self.path) if upstream.path and upstream.path != "/" else self.path
        forward = {key: value for key, value in headers.items() if key.lower() not in HOP_HEADERS | {"host"}}
        forward.update({"Host": upstream.netloc, "Content-Length": str(len(body)), "X-Kokoro-Capture-Request-Id": request_id, "X-Kokoro-Capture-Request-SHA256": hashlib.sha256(body).hexdigest()})
        connection: http.client.HTTPConnection | None = None
        status: int | None = None
        response_started = False
        try:
            if upstream.scheme == "https":
                context = ssl.create_default_context() if config.tls_verify else ssl._create_unverified_context()  # noqa: SLF001
                connection = http.client.HTTPSConnection(upstream.hostname, upstream.port or 443, timeout=config.upstream_timeout_sec, context=context)
            else:
                connection = http.client.HTTPConnection(upstream.hostname, upstream.port or 80, timeout=config.upstream_timeout_sec)
            connection.request(self.command, target_path, body=body, headers=forward)
            response = connection.getresponse()
            status = int(response.status)
            response_headers = {key: value for key, value in response.getheaders()}
            atomic_write_json(capture_dir / "response_headers.json", redact_headers(response_headers, enabled=config.redact_headers))
            self.send_response(response.status, response.reason)
            for key, value in response.getheaders():
                if key.lower() not in HOP_HEADERS | {"connection"}:
                    self.send_header(key, value)
            self.send_header("Connection", "close")
            self.end_headers()
            response_started = True
            self.close_connection = True
            response_path = capture_dir / "response_body.bin"
            content_type = response_headers.get("Content-Type", response_headers.get("content-type", ""))
            if "event-stream" in content_type.lower():
                with response_path.open("wb") as capture_handle:
                    relay_response_body(response, capture_handle, self.wfile, content_type)
            else:
                response_bytes = 0
                with response_path.open("wb") as capture_handle:
                    for chunk in response_chunks(response):
                        capture_handle.write(chunk)
                        response_bytes += len(chunk)
                        self.wfile.write(chunk)
                        self.wfile.flush()
                expected = response.getheader("Content-Length")
                if expected is not None and self.command != "HEAD" and status not in {204, 304}:
                    try:
                        expected_bytes = int(expected)
                    except ValueError as exc:
                        raise OSError(f"invalid upstream Content-Length: {expected!r}") from exc
                    if response_bytes != expected_bytes:
                        raise OSError(f"upstream body truncated: received {response_bytes} bytes, expected {expected_bytes}")
            _response_views(capture_dir, response_path, response_headers, config.write_text_views)
            usage = usage_from_body(response_path, config.budget.chars_per_token)
            atomic_write_json(capture_dir / "budget_usage.json", {"input_tokens_estimate": estimated, "response_usage": usage})
            self.state.record_usage(estimated, usage)
            self.state.finalize({**plan, "request_id": request_id, "linkage": request_linkage(body), "usage": usage}, capture_dir, status)
        except (OSError, http.client.HTTPException, ssl.SSLError, ValueError) as exc:
            atomic_write_json(capture_dir / "proxy_error.json", {"type": type(exc).__name__, "message": str(exc)})
            self.state.finalize({**plan, "proxy_error": repr(exc)}, capture_dir, status)
            if not response_started:
                send_captured_json(self, capture_dir, 502, {"error": {"type": type(exc).__name__, "message": str(exc)}})
            else:
                # A second status line would corrupt an already-started
                # response. Closing exposes the truncation to the client.
                self.close_connection = True
        finally:
            if connection:
                connection.close()


def summarize_capture_dir(path: str | Path) -> dict[str, Any]:
    root = Path(path)
    def load(name: str) -> dict[str, Any]:
        try:
            value = json.loads((root / name).read_text())
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
    manifest, budget = load("capture_manifest.json"), load("budget_state.json")
    return {"enabled": root.is_dir(), "capture_dir": str(root), "capture_count_on_disk": len([item for item in root.iterdir() if item.is_dir()]) if root.is_dir() else 0, "chain_count": len(manifest.get("chains") or []), "budget": budget}


def serve(config: CaptureProxyConfig) -> None:
    state = CaptureProxyState(config)
    state.save()
    server = CaptureHTTPServer((config.listen_host, config.listen_port), state)
    listen_url = f"http://{server.server_address[0]}:{server.server_address[1]}"
    append_jsonl(config.output_dir / "capture_events.jsonl", {"timestamp": utc_now(), "event": "proxy_started", "listen_url": listen_url})
    if config.ready_file is not None:
        atomic_write_json(config.ready_file, {"listen_url": listen_url, "upstream_base_url": config.upstream_base_url, "output_dir": str(config.output_dir), "started_at": utc_now()})
    print(f"Kokoro capture proxy: {listen_url} -> {config.upstream_base_url}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        append_jsonl(config.output_dir / "capture_events.jsonl", {"timestamp": utc_now(), "event": "proxy_stopped"})
        state.save()
        server.server_close()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lossless LLM trajectory capture proxy")
    parser.add_argument("--listen", default=os.environ.get("KOKORO_CAPTURE_LISTEN", "127.0.0.1:18280"))
    parser.add_argument("--upstream", default=os.environ.get("KOKORO_LLM_UPSTREAM_BASE_URL"))
    parser.add_argument("--output-dir", type=Path, default=Path(os.environ.get("KOKORO_CAPTURE_OUTPUT_DIR", "runs/captures")))
    parser.add_argument("--ready-file", type=Path, default=None)
    parser.add_argument("--no-tls-verify", action="store_true")
    parser.add_argument("--delete-superseded", action="store_true")
    parser.add_argument("--max-requests", type=int, default=2000)
    parser.add_argument("--max-input-tokens", type=int, default=0)
    parser.add_argument("--max-output-tokens", type=int, default=0)
    parser.add_argument("--max-total-tokens", type=int, default=40_000_000)
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.summary:
        print(json.dumps(summarize_capture_dir(args.output_dir), indent=2, ensure_ascii=False))
        return 0
    if not args.upstream:
        raise SystemExit("--upstream or KOKORO_LLM_UPSTREAM_BASE_URL is required")
    host, port = args.listen.rsplit(":", 1) if ":" in args.listen else ("127.0.0.1", args.listen)
    serve(CaptureProxyConfig(host or "127.0.0.1", int(port), args.upstream, args.output_dir.resolve(), tls_verify=not args.no_tls_verify, delete_superseded=args.delete_superseded, ready_file=args.ready_file, budget=CaptureBudgetConfig(max_requests=args.max_requests, max_input_tokens=args.max_input_tokens, max_output_tokens=args.max_output_tokens, max_total_tokens=args.max_total_tokens)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
