"""Local-only common evidence and single-owner primitives for native Mini900."""
import fcntl
import hashlib
import json
import os
import subprocess
import uuid
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
B = ROOT / ".kokoro/benchmarks"
D = B / "hs-native900"
P = ROOT / ".kokoro/shared/workspace/memory-research/HindsightNative900.md"
LOCK = HERE / "expansion/mini900.lock.json"
PLAN = HERE / "HINDSIGHT_NATIVE900_PLAN.md"
CORE = ("long", "locomo", "replay", "beam", "life")
TOTAL = {**dict.fromkeys(CORE, 140), "meme": 144, "mab": 56}


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")).encode()


def digest(obj):
    return sha(encode(obj))


def filehash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj, update=False):
    data = encode(obj)
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    if not update and path.exists():
        if data != path.read_bytes():
            raise ValueError(f"immutable {path}")
        return
    tmp = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    tmp.write_bytes(data)
    tmp.replace(path)


def log(message):
    line = f"{stamp()} PID {os.getpid()} {message}"
    print(line, flush=True)
    with P.open("a") as f:
        f.write(f"\n{line}\n")


@contextmanager
def owner():
    os.umask(0o077)
    D.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        # Check-only runs also take the historical experiment locks. Do not
        # monopolize those locks while independent offline board audits run.
        for name in ("hsops/benchmark-v1.lock","complete/qa/process.lock","complete/mem0/process.lock",
                     "complete/rawrag/lane.lock","ablation700/qa/process.lock","ablation700/inputs/lane.lock",
                     "hsops/qa140/process.lock"):
            path = B/name
            if not path.exists():
                continue
            with path.open("r") as check:
                try:
                    fcntl.flock(check,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    pids = subprocess.check_output(["lsof","-t",path],text=True).split()
                    for pid in pids:
                        if pid == str(os.getpid()):
                            continue
                        cmd = subprocess.check_output(["ps","-o","command=","-p",pid],text=True)
                        if not set(cmd.split()).intersection({"check","verify","status"}):
                            raise
        for name in ("hs-native900/process.lock", "mini700/run.lock", "hs-case/lock"):
            path = B / name
            if not path.exists() and path.parent != D:
                continue
            fd = stack.enter_context(path.open("a" if path.parent == D else "r"))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def load_inputs():
    obj = read(D / "inputs/manifest.json")
    assert obj["plan"] == filehash(PLAN) and obj["lock"] == filehash(LOCK)
    assert obj["total"] == TOTAL and obj["summary"] == digest(obj["banks"])
    for r in obj["banks"]:
        assert filehash(D / "inputs" / (r["bank"] + ".json")) == r["sha"]
    return obj
