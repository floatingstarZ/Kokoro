"""Tiny read-only web UI/API for Kokoro agent run bundles."""

from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from .runlog import read_jsonl

INDEX_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kokoro Trajectories</title><style>
:root{color-scheme:dark;background:#10120f;color:#e7eadf;font:15px ui-monospace,SFMono-Regular,monospace}
body{max-width:1200px;margin:0 auto;padding:28px}h1{font:700 30px system-ui;color:#d7ff6a}a{color:#91d7ff}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px}.card{border:1px solid #343a30;border-radius:10px;padding:14px;background:#181b16}
.ok{color:#9ee493}.bad{color:#ff8f8f}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0a0c09;padding:12px;border-radius:8px}
</style></head><body><h1>Kokoro / trajectory monitor</h1><p id="meta"></p><div id="runs" class="grid"></div><h2 id="title"></h2><pre id="detail">Select a run.</pre><script>
const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
async function load(){const rows=await fetch('/api/runs').then(r=>r.json());meta.textContent=`${rows.length} runs`;
runs.innerHTML=rows.map(x=>`<div class="card"><b>${esc(x.run_id)}</b><p class="${x.status==='succeeded'?'ok':'bad'}">${esc(x.status)}</p><p>${esc(x.model||'')} · ${esc(x.duration_sec||0)}s · ${esc(x.event_count||0)} events</p><a href="#" data-id="${encodeURIComponent(x.run_id)}">inspect</a></div>`).join('');
document.querySelectorAll('[data-id]').forEach(a=>a.onclick=async e=>{e.preventDefault();const id=decodeURIComponent(a.dataset.id);title.textContent=id;detail.textContent=JSON.stringify(await fetch('/api/runs/'+encodeURIComponent(id)).then(r=>r.json()),null,2)});}
load();setInterval(load,5000);
</script></body></html>"""


def _safe_child(root: Path, relative: str) -> Path | None:
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def inspect_run(path: Path, *, include_events: int = 200) -> dict[str, Any]:
    def load_json(name: str) -> dict[str, Any]:
        try:
            value = json.loads((path / name).read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
    result, command = load_json("result.json"), load_json("command.json")
    events = read_jsonl(path / "trajectory.jsonl", tolerate_invalid=True)
    return {"run_id": path.name, "result": result, "command": command, "last_message": (path / "last_message.md").read_text(encoding="utf-8", errors="replace") if (path / "last_message.md").is_file() else "", "events": events[-include_events:]}


def list_runs(root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not root.is_dir():
        return rows
    for path in root.iterdir():
        result_path = path / "result.json"
        if not path.is_dir() or not result_path.is_file():
            continue
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        summary = result.get("trajectory_summary") or {}
        command = {}
        try:
            command = json.loads((path / "command.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        rows.append({"run_id": path.name, "status": result.get("status"), "started_at": result.get("started_at"), "duration_sec": result.get("duration_sec"), "model": command.get("model"), "event_count": summary.get("event_count", 0), "tool_call_count": summary.get("tool_call_count", 0)})
    return sorted(rows, key=lambda row: str(row.get("started_at") or ""), reverse=True)


def make_handler(runs_root: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return
        def send_body(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/":
                self.send_body(INDEX_HTML.encode(), "text/html; charset=utf-8")
            elif path == "/api/runs":
                self.send_body(json.dumps(list_runs(runs_root), ensure_ascii=False).encode(), "application/json")
            elif path.startswith("/api/runs/"):
                run = _safe_child(runs_root, unquote(path.removeprefix("/api/runs/")))
                if run is None or not run.is_dir():
                    self.send_body(b'{"error":"not found"}', "application/json", HTTPStatus.NOT_FOUND)
                else:
                    self.send_body(json.dumps(inspect_run(run), ensure_ascii=False).encode(), "application/json")
            elif path.startswith("/files/"):
                relative = unquote(path.removeprefix("/files/"))
                file_path = _safe_child(runs_root, relative)
                if file_path is None or not file_path.is_file():
                    self.send_body(b"not found", "text/plain", HTTPStatus.NOT_FOUND)
                else:
                    self.send_body(file_path.read_bytes(), mimetypes.guess_type(file_path.name)[0] or "application/octet-stream")
            else:
                self.send_body(b"not found", "text/plain", HTTPStatus.NOT_FOUND)
    return Handler


def serve(runs_root: str | Path, *, host: str = "127.0.0.1", port: int = 8767) -> None:
    root = Path(runs_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((host, port), make_handler(root))
    print(f"Kokoro trajectory monitor: http://{host}:{port} (runs: {root})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the Kokoro trajectory monitor")
    parser.add_argument("runs_root", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args(argv)
    serve(args.runs_root, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
