#!/usr/bin/env python3
"""Offline native-session fixture with real files, processes and PTY input."""

import json
import os
from pathlib import Path
import signal
import sys
import time
import tty
import uuid

args = sys.argv[1:]
if args == ["--version"]:
    print("codex-cli 0.177.4")
    raise SystemExit(0)
home = Path(os.environ["CODEX_HOME"])
home.mkdir(parents=True, exist_ok=True)
index = args.index("exec") if "exec" in args else None
resume = args.index("resume") if "resume" in args else None
queue = args[:1] == ["queue"]
native_id = args[resume + 1] if resume is not None else str(uuid.uuid4())
if queue:
    assert args[1] == "--thread" and args[3] == "--message" and len(args) == 5
    native_id = args[2]
    with (home / "queue-calls.jsonl").open("a") as log:
        log.write(json.dumps(args) + "\n")
    if (home / "reject-queue").exists():
        raise SystemExit(2)
    if (home / "delay-queue").exists():
        raise SystemExit(0)

path = home / "sessions" / f"rollout-{native_id}.jsonl"
path.parent.mkdir(exist_ok=True)
if (queue or resume is not None) and not path.exists():
    print("Wrong native ID/home; refusing a new conversation", file=sys.stderr)
    raise SystemExit(9)


def write(kind, payload):
    with path.open("a") as stream:
        stream.write(json.dumps({"type": kind, "payload": payload}) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


if not path.exists():
    write("session_meta", {"id": native_id, "cwd": str(Path.cwd())})
if not queue:
    fds = []
    for fd in Path("/dev/fd").iterdir():
        try:
            target = os.readlink(fd)
            if "owner.lock" in target:
                fds.append(target)
        except OSError:
            pass
    (home / "fixture.json").write_text(
        json.dumps(
            {
                "args": args,
                "cwd": str(Path.cwd()),
                "lock_fds": fds,
                "upper_context_at_start": json.loads((home / "upper-context.json").read_text())
                if (home / "upper-context.json").exists()
                else None,
                "managed_environment_leaked": "KOKORO_MANAGED_SESSION" in os.environ,
            }
        )
    )


def turn(prompt):
    previous = [
        json.loads(line)["payload"]["message"]
        for line in path.read_text().splitlines()
        if json.loads(line).get("payload", {}).get("type") == "user_message"
    ]
    turn_id = str(uuid.uuid4())
    write("event_msg", {"type": "task_started", "turn_id": turn_id})
    write("event_msg", {"type": "user_message", "turn_id": turn_id, "message": prompt})
    write("turn_context", {"turn_id": turn_id})
    if prompt == "WAIT":
        signal.pause()
        return
    if prompt == "FAIL":
        write("event_msg", {"type": "turn_failed", "turn_id": turn_id})
        return None
    if prompt.endswith("RATE_LIMIT"):
        write(
            "event_msg",
            {
                "type": "task_complete",
                "turn_id": turn_id,
                "last_agent_message": None,
                "error": {"message": "rate limit exceeded", "codex_error_info": "rate_limit_exceeded"},
            },
        )
        return None
    answer = f"reply:{prompt}; previous:{previous[-1] if previous else 'none'}"
    write(
        "response_item",
        {
            "type": "message",
            "role": "assistant",
            "phase": "commentary",
            "content": [{"type": "output_text", "text": "working"}],
        },
    )
    write(
        "response_item",
        {
            "type": "message",
            "role": "assistant",
            "phase": "final_answer",
            "content": [{"type": "output_text", "text": answer}],
        },
    )
    write("event_msg", {"type": "task_complete", "turn_id": turn_id, "last_agent_message": answer})
    return answer


if queue:
    turn(args[4])
    raise SystemExit(0)

if index is not None:
    prompt = sys.stdin.read() if args[-1] == "-" else args[-1]
    print(json.dumps({"type": "thread.started", "thread_id": native_id}), flush=True)
    print(json.dumps({"type": "turn.started"}), flush=True)
    answer = turn(prompt)
    print(json.dumps({"type": "turn.completed" if answer is not None else "turn.failed"}), flush=True)
    raise SystemExit(0 if answer is not None else 7)

time.sleep(float(os.environ.get("KOKORO_MOCK_RAW_DELAY", "0")))
tty.setraw(0)


def composer():
    return f"\x1b[{max(1, os.get_terminal_size(0).lines - 1)};1H› \r"


print(
    f"\x1b[?2004hMOCK_TUI_READY {native_id} resumed={resume is not None}\r\n" + composer(), end="", flush=True
)
buffer = b""
pending = b""
pasting = False
while True:
    data = os.read(0, 4096)
    if not data or b"\x04" in data:
        break
    pending += data
    while pending:
        if pending.startswith(b"\x1b[200~"):
            pasting = True
            pending = pending[6:]
            continue
        if pending.startswith(b"\x1b[201~"):
            pasting = False
            pending = pending[6:]
            continue
        if any(marker.startswith(pending) for marker in (b"\x1b[200~", b"\x1b[201~")):
            break
        char, pending = pending[:1], pending[1:]
        if char == b"\x0c":
            continue
        if not pasting and char in (b"\r", b"\n"):
            prompt, buffer = buffer.decode(), b""
            print(
                f"\x1b[{max(1, os.get_terminal_size(0).lines - 4)};1H\x1b[K"
                + str(turn(prompt))
                + "\r\n"
                + composer(),
                end="",
                flush=True,
            )
        elif not pasting and char == b"\x15":
            buffer = b""
        elif not pasting and char in (b"\x7f", b"\x08"):
            buffer = buffer[:-1]
        elif char != b"\x05" or pasting:
            buffer += char
    if not pasting and buffer.isascii() and (not buffer or buffer.isalnum() or buffer.lower() == b"upper:"):
        sys.stdout.buffer.write(composer().removesuffix("\r").encode() + buffer + b"\x1b[K")
        sys.stdout.buffer.flush()
