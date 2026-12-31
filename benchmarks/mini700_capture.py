"""Local, per-attempt App Server I/O. Only public task input and final answer frames."""

from contextlib import contextmanager
from contextvars import ContextVar
import json
from codex_reader import sha, require

_current = ContextVar("mini700_attempt", default=None)


def write_frame(directory, name, data):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    file = directory / (name + ".json")
    with file.open("xb") as f:
        file.chmod(0o600)
        f.write(data.encode() if isinstance(data, str) else data)


class Frames:
    def __init__(self, ws, root):
        self.ws = ws
        self.root = root

    def __getattr__(self, key):
        return getattr(self.ws, key)

    def send(self, data, *args, **kw):
        msg = json.loads(data)
        if msg.get("method") == "turn/start":
            write_frame(self.root, "request", data)
        return self.ws.send(data, *args, **kw)

    def recv(self, *args, **kw):
        raw = self.ws.recv(*args, **kw)
        msg = json.loads(raw)
        if msg.get("method") == "turn/completed":
            turn = msg["params"]["turn"]
            if (
                turn.get("status") == "failed"
                and "workspace routing discovery failed"
                in str(turn.get("error", "")).lower()
            ):
                write_frame(
                    self.root,
                    "failure",
                    json.dumps({"code": "workspace routing discovery failed"}),
                )
        if msg.get("method") == "item/completed":
            item = msg["params"]["item"]
            if item["type"] == "agentMessage" and item.get("phase") in (
                None,
                "final_answer",
            ):
                write_frame(self.root, "response", raw)
        return raw


def install(experiment):
    # Only in this evaluation process. No change to the KoKoRo runtime or network.
    start = experiment.start
    if getattr(start, "mini700", False):
        return

    def wrapped(*args, **kw):
        client = start(*args, **kw)
        folder = _current.get()
        if folder is not None:
            client.ws = Frames(client.ws, folder)
        return client

    wrapped.mini700 = True
    experiment.start = wrapped


@contextmanager
def capture(folder, key, n):
    root = folder / "raw" / key / str(n)
    require(not root.exists(), "unpaired frame, inspect before resuming")
    token = _current.set(root)
    try:
        yield root
    finally:
        _current.reset(token)


def hashes(root):
    return {p.stem: sha(p.read_bytes()) for p in root.glob("*.json")}
