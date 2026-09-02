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

    @property
    def listen_url(self) -> str:
        return f"http://{self.listen_host}:{self.listen_port}"

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["output_dir"] = str(self.output_dir)
        value["listen_url"] = self.listen_url
        return value


def redact_headers(headers: dict[str, str], *, enabled: bool = True) -> dict[str, str]:
    return {key: ("<REDACTED>" if enabled and SENSITIVE_HEADER_RE.search(key) else value) for key, value in headers.items()}


def request_linkage(body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(body.decode()) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    client = payload.get("client_metadata") if isinstance(payload.get("client_metadata"), dict) else {}
    items = payload.get("input") if isinstance(payload.get("input"), list) else payload.get("messages") if isinstance(payload.get("messages"), list) else []
    return {
        "model": payload.get("model"), "stream": payload.get("stream"),
        "prompt_cache_key": payload.get("prompt_cache_key"), "previous_response_id": payload.get("previous_response_id"),
        "thread_id": client.get("thread_id") or client.get("session_id"), "turn_id": client.get("turn_id"), "root_turn_id": client.get("root_turn_id"),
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
        sequence = next((payload[key] for key in ("messages", "input") if isinstance(payload.get(key), list)), None)
        values = sequence if sequence is not None else [payload]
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


@dataclass(slots=True)
class CaptureProxyState:
    config: CaptureProxyConfig
    counter: int = 0
    chains: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)
    budget: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        if not self.budget:
            self.budget = {"schema_version": "kokoro-capture-budget-v1", "requests_seen": 0, "requests_forwarded": 0, "requests_blocked": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "last_block_reason": None, "limits": asdict(self.config.budget)}

    def next_id(self) -> str:
        with self.lock:
            self.counter += 1
            return f"{self.counter:08d}-{uuid.uuid4().hex}"

    def save(self) -> None:
        atomic_write_json(self.config.output_dir / "budget_state.json", {**self.budget, "updated_at": utc_now()})
        atomic_write_json(self.config.output_dir / "capture_manifest.json", {"schema_version": "kokoro-prefix-capture-manifest-v1", "updated_at": utc_now(), "config": self.config.to_dict(), "chains": self.chains, "budget": self.budget})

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

    def plan(self, capture_dir: Path, body: bytes) -> dict[str, Any]:
        hashes, comparable, raw_hash = comparable_units_from_body(body)
        with self.lock:
            candidates = [(index, len(chain.get("unit_hashes") or [])) for index, chain in enumerate(self.chains) if hashes and chain.get("unit_hashes") and is_prefix_units(list(chain.get("unit_hashes") or []), hashes)]
            match = max(candidates, key=lambda item: item[1])[0] if candidates else None
            now = utc_now()
            superseded = None
            if match is None:
                chain_id, event = f"chain_{len(self.chains) + 1:04d}", "new_chain"
                self.chains.append({"chain_id": chain_id, "capture_count": 1, "superseded_count": 0, "unit_hashes": hashes, "last_dir": str(capture_dir), "started_at": now, "updated_at": now})
            else:
                chain = self.chains[match]
                chain_id = chain["chain_id"]
                event = "prefix_extend" if len(hashes) > len(chain["unit_hashes"]) else "prefix_duplicate"
                superseded = chain["last_dir"]
                chain.update({"capture_count": chain["capture_count"] + 1, "superseded_count": chain["superseded_count"] + 1, "unit_hashes": hashes, "last_dir": str(capture_dir), "updated_at": now})
            self.save()
        return {"schema_version": "kokoro-prefix-capture-v1", "event": event, "chain_id": chain_id, "unit_count": len(hashes), "comparable_hash": hashlib.sha256(comparable.encode()).hexdigest(), "raw_request_hash": raw_hash, "superseded_dir": superseded, "delete_superseded": self.config.delete_superseded}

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
    def do_POST(self) -> None: self._handle()
    def do_PUT(self) -> None: self._handle()
    def do_PATCH(self) -> None: self._handle()
    def do_DELETE(self) -> None: self._handle()
    def do_OPTIONS(self) -> None: self._handle()

    def _request_body(self) -> bytes:
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            chunks: list[bytes] = []
            while size_line := self.rfile.readline():
                size = int(size_line.split(b";", 1)[0].strip(), 16)
                if size == 0:
                    self.rfile.readline()
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)
            return b"".join(chunks)
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _handle(self) -> None:
        config, request_id, body = self.state.config, self.state.next_id(), self._request_body()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        safe_path = re.sub(r"[^A-Za-z0-9_.-]+", "_", self.path.strip("/") or "root")[:120]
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
            response_body = json.dumps(payload).encode()
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            self.wfile.write(response_body)
            self.state.finalize({"event": "budget_blocked", "budget_reason": reason, "raw_request_hash": hashlib.sha256(body).hexdigest()}, capture_dir, 429)
            return
        plan = self.state.plan(capture_dir, body)
        upstream = urlsplit(config.upstream_base_url.rstrip("/"))
        target_path = (upstream.path.rstrip("/") + self.path) if upstream.path and upstream.path != "/" else self.path
        forward = {key: value for key, value in headers.items() if key.lower() not in HOP_HEADERS | {"host"}}
        forward.update({"Host": upstream.netloc, "Content-Length": str(len(body)), "X-Kokoro-Capture-Request-Id": request_id, "X-Kokoro-Capture-Request-SHA256": hashlib.sha256(body).hexdigest()})
        connection: http.client.HTTPConnection | None = None
        status: int | None = None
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
            atomic_write_json(capture_dir / "response_headers.json", response_headers)
            self.send_response(response.status, response.reason)
            for key, value in response.getheaders():
                if key.lower() not in HOP_HEADERS | {"connection"}:
                    self.send_header(key, value)
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            response_path = capture_dir / "response_body.bin"
            with response_path.open("wb") as capture_handle:
                relay_response_body(response, capture_handle, self.wfile, response_headers.get("Content-Type", ""))
            _response_views(capture_dir, response_path, response_headers, config.write_text_views)
            usage = usage_from_body(response_path, config.budget.chars_per_token)
            atomic_write_json(capture_dir / "budget_usage.json", {"input_tokens_estimate": estimated, "response_usage": usage})
            self.state.record_usage(estimated, usage)
            self.state.finalize({**plan, "request_id": request_id, "linkage": request_linkage(body), "usage": usage}, capture_dir, status)
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            atomic_write_json(capture_dir / "proxy_error.json", {"type": type(exc).__name__, "message": str(exc)})
            self.state.finalize({**plan, "proxy_error": repr(exc)}, capture_dir, status)
            self.send_error(502, f"proxy error: {exc!r}")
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
    append_jsonl(config.output_dir / "capture_events.jsonl", {"timestamp": utc_now(), "event": "proxy_started", "listen_url": config.listen_url})
    server = CaptureHTTPServer((config.listen_host, config.listen_port), state)
    print(f"Kokoro capture proxy: {config.listen_url} -> {config.upstream_base_url}", flush=True)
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
    serve(CaptureProxyConfig(host or "127.0.0.1", int(port), args.upstream, args.output_dir.resolve(), tls_verify=not args.no_tls_verify, delete_superseded=args.delete_superseded, budget=CaptureBudgetConfig(max_requests=args.max_requests, max_input_tokens=args.max_input_tokens, max_output_tokens=args.max_output_tokens, max_total_tokens=args.max_total_tokens)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
