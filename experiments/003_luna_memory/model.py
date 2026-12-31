"""One ephemeral, tool-free Codex reader per unique public payload. No implicit network calls."""

import concurrent.futures
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

MODEL = "gpt-6-luna"


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def infer(value, schema):
    with tempfile.TemporaryDirectory() as td:
        spec = Path(td) / "format.json"
        spec.write_text(json.dumps(schema))
        cmd = [
            "codex",
            "exec",
            "--ephemeral",
            "--no-read-memories",
            "--ignore-user-config",
            "--no-subagents",
            "--web-search",
            "disabled",
            "--skip-git-repo-check",
            "-s",
            "read-only",
            "-m",
            MODEL,
            "--effort",
            "low",
            "--output-schema",
            str(spec),
            "--json",
            "-",
        ]
        started = time.monotonic()
        r = subprocess.run(cmd, cwd=td, input=value, text=True, capture_output=True, timeout=120, check=True)
    events = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
    if not events or events[-1]["type"] != "turn.completed":
        raise ValueError("Incomplete model output")
    items = [e["item"] for e in events if "item" in e]
    if any(x["type"] not in ("agent_message", "reasoning") for x in items):
        raise ValueError("Unexpected tool use")
    msg = next(x["text"] for x in reversed(items) if x["type"] == "agent_message")
    return dict(
        output=json.loads(msg),
        seconds=round(time.monotonic() - started, 3),
        usage=events[-1].get("usage", {}),
    )


def run(cache, jobs, *, live=False, workers=3):
    """Each job is (instruction, data, schema). Refuse to reuse a different input."""
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    index = {}
    unique = {}
    for key, (prompt, payload, schema) in jobs.items():
        s = prompt + "\n" + json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        stamp = digest([MODEL, "low", s, schema])
        unique[stamp] = (s, schema)
        index[key] = stamp

    def one(stamp):
        path = cache / (stamp + ".json")
        if path.exists():
            r = json.loads(path.read_text())
            if r.get("id") != stamp or r.get("model") != MODEL or digest(r["output"]) != r["checksum"]:
                raise ValueError("Invalid cache")
            return r
        if not live:
            raise FileNotFoundError(f"Missing {stamp[:10]} in offline mode")
        for attempt in range(2):
            try:
                r = infer(*unique[stamp])
                break
            except (ValueError, subprocess.SubprocessError):
                if attempt:
                    raise
        r.update(id=stamp, model=MODEL, checksum=digest(r["output"]), attempts=attempt + 1)
        with tempfile.NamedTemporaryFile("w", dir=cache, delete=False) as f:
            json.dump(r, f, ensure_ascii=False)
        os.replace(f.name, path)
        print(stamp[:9], r["seconds"], flush=True)
        return r

    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        result = dict(zip(unique, pool.map(one, unique)))
    return {k: result[v] for k, v in index.items()}
