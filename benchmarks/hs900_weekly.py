"""Budget control for pending native requests only. Never start or resume a job."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from hs900_common import D, HERE, filehash, stamp

OPS = D / "ops"
CHECK = HERE / "filesearch/weekly.py"
PIN = "20b388c36cc68023ce266bee0cf80656982fd8d99ae9406a0788ac5f15d0100f"
FLOOR = 20


def remaining():
    if filehash(CHECK) != PIN:
        raise ValueError("Weekly reader changed")
    env = os.environ.copy()
    # Hindsight isolates HOME. Check the same credentials used by the provider.
    env["CODEX_HOME"] = env.get("HINDSIGHT_API_LLM_CODEX_HOME") or str(Path.home() / ".codex")
    p = subprocess.run([sys.executable, "-I", "-B", str(CHECK)], env=env,
                       capture_output=True, timeout=30)
    if p.returncode not in (0, 10):
        return None
    result = json.loads(p.stdout)
    values = [w["remaining"] for w in result["windows"].values() if w["minutes"] == 10080]
    if not values or min(values) != result["weekly"]:
        return None
    return min(values)


class Guard:
    def __init__(self, ops=OPS, lookup=remaining):
        self.ops, self.lookup = ops, lookup
        self.lock = threading.Lock()
        self.stage = None
        self.left = self.until = self.count = 0
        self.stopped = False

    def notice(self):
        # Never persist account fields or raw error messages. Touch the flag
        # immediately, even if another lane is reading the account allowance.
        self.stopped = True
        try:
            with (self.ops / "STOP").open("x") as f:
                f.write(json.dumps(dict(at=stamp(), reason="provider limit")) + "\n")
        except FileExistsError:
            pass

    def observe(self, obj):
        method = obj.get("method")
        params = obj.get("params") or {}
        if method == "account/rateLimits/updated":
            limits = params.get("rateLimits") or {}
            if limits.get("limitId") in (None, "codex"):
                for key in ("primary", "secondary"):
                    window = limits.get(key) or {}
                    if window.get("windowDurationMins") == 10080:
                        used = window.get("usedPercent")
                        if type(used) not in (int, float) or not 0 <= used < 100 - FLOOR:
                            self.notice()
        elif method in ("turn/completed", "error"):
            error = (params.get("turn") or {}).get("error") or params.get("error")
            if error and limited(error):
                self.notice()

    def take(self, stage):
        with self.lock:
            stop = self.ops / "STOP"
            if self.stopped or stop.exists():
                self.stopped = True
                raise RuntimeError("Weekly/operator pause. Verify recovery before restart.")
            if stage != self.stage or not self.left or time.monotonic() >= self.until:
                self.stopped = True
                try:
                    value = self.lookup()
                except Exception:
                    value = None
                if type(value) not in (int, float) or not 0 <= value <= 100:
                    value = None
                allowed = value is not None and value > FLOOR
                entry = dict(at=stamp(), pid=os.getpid(), stage=stage, admitted=self.count,
                             remaining=value, floor=FLOOR, allowed=allowed, reader=PIN)
                line = json.dumps(entry) + "\n"
                with (self.ops / "weekly.jsonl").open("a") as f:
                    f.write(line)
                    f.flush()
                    os.fsync(f.fileno())
                if not allowed:
                    try:
                        with stop.open("x") as f:
                            f.write(line)
                    except FileExistsError:
                        pass
                    raise RuntimeError("Weekly unavailable or <=20%. No new model calls.")
                self.left = 64 if value > 28 else 24 if value > 22 else 8 if value > 21 else 1
                self.until = time.monotonic() + 150
                self.stage = stage
                self.stopped = False
            if stop.exists():
                self.stopped = True
                raise RuntimeError("Operator pause")
            self.left -= 1
            self.count += 1


def limited(error):
    message = str(error).lower().replace("_", "").replace(" ", "")
    return any(x in message for x in ("usagelimit", "quota", "ratelimit", "429"))


guard = Guard()
