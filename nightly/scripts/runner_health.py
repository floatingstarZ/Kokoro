"""Bounded fault state and private stack diagnostics without prompt/secret text."""

import json
import time
import traceback

from runner_store import stamp


class Faults:
    def __init__(self, scope):
        self.scope = scope
        self.active = {}
        self.last_logged = {}

    def record(self, phase, error):
        now = time.monotonic()
        previous = self.active.get(phase)
        kind = type(error).__name__
        fresh = previous is None or previous["error_type"] != kind
        row = {
            "phase": phase,
            "error_type": kind,
            "first_at": stamp() if fresh else previous["first_at"],
            "last_at": stamp(),
            "count": 1 if fresh else previous["count"] + 1,
            "stack": [
                {"file": f.filename, "line": f.lineno, "function": f.name}
                for f in traceback.extract_tb(error.__traceback__)[-20:]
            ],
        }
        self.active[phase] = row
        if fresh or now - self.last_logged.get(phase, 0) >= 60:
            self.last_logged[phase] = now
            self.log({"event": "runner.fault", "scope": self.scope, **row})

    def clear(self, phase):
        row = self.active.pop(phase, None)
        if row:
            self.log({"event": "runner.recovered", "scope": self.scope, "phase": phase, "at": stamp()})

    @staticmethod
    def log(row):
        try:
            # Never log exception messages, local variables, or source text.
            print(json.dumps(row, ensure_ascii=False), flush=True)
        except OSError:
            pass  # status still exposes the fault when the log disk is full.
