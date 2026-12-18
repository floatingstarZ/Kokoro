"""Optional streaming Responses relay. Archive exact UTF-8 bodies, never transport headers."""

import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import threading
import tomllib
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from kokoro.core.archive import append, stamp
from kokoro.infra.trajectory.capture_proxy import (
    HOP_HEADERS,
    extract_usage,
    read_chunked,
)


def delta(previous, body):
    """Lossless shared prefix/suffix, including whitespace and escaped JSON."""
    lo, hi = 0, min(len(previous), len(body))
    while lo < hi:
        mid = (hi + lo + 1) // 2
        if previous[:mid] == body[:mid]:
            lo = mid
        else:
            hi = mid - 1
    start = lo
    lo, hi = 0, min(len(previous), len(body)) - start
    while lo < hi:
        mid = (hi + lo + 1) // 2
        if previous[-mid:] == body[-mid:]:
            lo = mid
        else:
            hi = mid - 1
    return start, lo, body[start : len(body) - lo]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_error(426 if self.headers.get("Upgrade") else 404)

    def do_POST(self):
        server = self.server
        path = self.path.split("?", 1)[0]
        if (
            self.headers.get("Origin")
            or self.headers.get("Host") != server.host
            or path not in (server.prefix + "/responses", server.prefix + "/responses/compact")
        ):
            return self.send_error(403)
        target = server.upstream
        connection = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
        conn = connection(target.hostname, target.port, timeout=600)
        headers = {
            k: v
            for k, v in self.headers.items()
            if k.lower() not in HOP_HEADERS | {"host", "content-length", "accept-encoding"}
        }
        headers["Accept-Encoding"] = "identity"
        record = bytearray()
        code = None
        complete = False
        body = b""
        try:
            body = (
                read_chunked(self.rfile)
                if self.headers.get("Transfer-Encoding") == "chunked"
                else self.rfile.read(int(self.headers["Content-Length"]))
            )
            conn.request("POST", target.path.rstrip("/") + self.path[len(server.prefix) :], body, headers)
            response = conn.getresponse()
            code = response.status
            self.send_response(code)
            for k, v in response.getheaders():
                if k.lower() not in HOP_HEADERS | {"server", "date"}:
                    self.send_header(k, v)
            self.end_headers()
            while chunk := response.read1(65536):
                record.extend(chunk)
                self.wfile.write(chunk)
            complete = not response.length
        except (OSError, http.client.HTTPException) as exc:
            if code is None:
                self.send_error(502, type(exc).__name__)
        finally:
            conn.close()
            try:
                meta = json.loads(self.headers.get("x-codex-turn-metadata", "{}"))
                tid = meta.get("thread_id") or self.headers.get("thread-id")
                server.record(
                    tid,
                    meta.get("turn_id"),
                    body,
                    bytes(record),
                    code,
                    complete,
                    self.headers.get("Content-Encoding"),
                )
            except Exception as exc:
                server.space.warning = f"采集失败，{type(exc).__name__}"


class Capture(ThreadingHTTPServer):
    def __init__(self, space):
        self.space = space
        config = space.home / "config.toml"
        cfg = tomllib.loads(config.read_text()) if config.exists() else {}
        provider = cfg.get("model_provider", "openai")
        custom = cfg.get("model_providers", {}).get(provider, {})
        upstream = custom.get("base_url")
        if provider == "openai":
            upstream = cfg.get("openai_base_url") or os.getenv("OPENAI_BASE_URL")
            if not upstream:
                auth = space.home / "auth.json"
                mode = json.loads(auth.read_text()).get("auth_mode") if auth.exists() else None
                upstream = (
                    "https://chatgpt.com/backend-api/codex"
                    if mode == "chatgpt"
                    else "https://api.openai.com/v1"
                )
        self.upstream = urlsplit(upstream or "")
        if (
            not re.fullmatch(r"[\w-]+", provider)
            or not self.upstream.hostname
            or self.upstream.username
            or self.upstream.query
            or not (
                self.upstream.scheme == "https"
                or self.upstream.scheme == "http"
                and self.upstream.hostname in ("localhost", "127.0.0.1", "::1")
            )
        ):
            raise ValueError("采集需使用 HTTPS 或本机 HTTP Responses provider")
        super().__init__(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.prefix = "/" + secrets.token_hex(20)
        url = "http://" + self.host + self.prefix
        if provider == "openai":
            self.flags = [
                "-c",
                f'model_providers.kokoro_capture={{ name="KoKoRo", base_url="{url}", wire_api="responses", requires_openai_auth=true, supports_websockets=false }}',
                "-c",
                'model_provider="kokoro_capture"',
            ]
        else:
            self.flags = [
                "-c",
                f'model_providers.{provider}.base_url="{url}"',
                "-c",
                f"model_providers.{provider}.supports_websockets=false",
            ]
        self.previous = {}
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True).start()

    def record(self, tid, turn, raw, response, code, complete, encoding):
        key = uuid.uuid4().hex
        try:
            text = raw.decode() if not encoding else base64.b64encode(raw).decode()
            answer = response.decode()
            kind = "utf-8"
        except UnicodeError:
            text = base64.b64encode(raw).decode()
            encoding = encoding or "binary"
            answer = base64.b64encode(response).decode()
            kind = "base64"
        usage = None
        for line in reversed(answer.splitlines()):
            if '"usage"' in line:
                try:
                    usage = extract_usage(json.loads(line.removeprefix("data:").strip()))
                    break
                except ValueError:
                    pass
        with self.space.lock:
            path = self.space.archive.paths.get(tid)
            if not path:
                self.space.warning = "采集请求无法匹配 thread，未归档"
                return
            root = path.parent / "capture"
            if root.is_symlink():
                raise ValueError("无效采集目录")
            base, prior, depth = self.previous.get(tid, (None, "", 0))
            if depth >= 32:
                base, prior, depth = None, "", 0
            start, end, diff = delta(prior, text)
            append(
                root / "requests.jsonl",
                dict(
                    id=key,
                    base=base,
                    prefix=start,
                    suffix=end,
                    body=diff,
                    encoding=encoding or "utf-8",
                    sha256=hashlib.sha256(text.encode()).hexdigest(),
                ),
            )
            self.previous[tid] = key, text, depth + 1
            append(root / "responses.jsonl", dict(id=key, body=answer, encoding=kind))
            append(
                root / "index.jsonl",
                dict(
                    id=key,
                    time=stamp(),
                    thread_id=tid,
                    turn_id=turn,
                    status=code,
                    complete=complete,
                    usage=usage,
                ),
            )

    def close(self):
        self.shutdown()
        self.server_close()
