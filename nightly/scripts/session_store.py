"""Stable session metadata, one active owner, and durable launch records."""

import fcntl
import json
import os
import re
import tempfile
import tomllib
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from codex_adapter import find_rollout, native_identity, rollouts
from platform_support import process_identity, process_state

UPPER_SUFFIX = "_Upper"


class SessionBusy(ValueError):
    pass


def stamp():
    return datetime.now(timezone.utc).isoformat()


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Invalid KoKoRo SID")
    return value


def validate_name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256 or any(ord(c) < 32 for c in value):
        raise ValueError("Session name must be nonempty printable text, at most 256 characters")
    return value


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".session-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def locked(path, blocking=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            raise SessionBusy("This session is already in use") from None
        yield fd
    finally:
        os.close(fd)


class SessionStore:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()

    def sessions(self):
        result = []
        for path in self.root.glob("*/manifest.json"):
            try:
                row = read_json(path)
                if row.get("schema_version") == 1 and row.get("session_id") == path.parent.name:
                    identity(row["session_id"])
                    session = ManagedSession(self, row["session_id"])
                    _ = session.manifest  # Validate the stored identity before listing it.
                    result.append(session)
            except (OSError, ValueError):
                continue
        return sorted(result, key=lambda s: s.manifest["updated_at"], reverse=True)

    def list(self):
        return [session.info() for session in self.sessions()]

    def get(self, name_or_id):
        # Exact SID takes precedence over a name which happens to look like a SID.
        matches = self.sessions()
        exact = [s for s in matches if s.sid == name_or_id]
        matches = exact or [s for s in matches if s.manifest.get("name") == name_or_id]
        if len(matches) != 1:
            raise ValueError("Session not found or ambiguous; use its exact SID or name")
        return matches[0]

    def create(self, workspace, name=None, native_home=None, native_id=None):
        workspace = Path(workspace).expanduser().resolve()
        if not workspace.is_dir():
            raise ValueError("Session workspace must be an existing directory")
        if name is not None:
            validate_name(name)
        with locked(self.root / ".registry.lock", blocking=True):
            return self._create_locked(workspace, name, native_home, native_id)

    def _create_locked(self, workspace, name, native_home=None, native_id=None, **metadata):
        if name is not None and any(s.manifest.get("name") == name for s in self.sessions()):
            raise ValueError("Session name already exists; use --resume-session")
        sid = uuid.uuid4().hex
        root = self.root / sid
        home = Path(native_home).expanduser().resolve() if native_home else root / "native/codex-home"
        if native_id:
            find_rollout(home, native_identity(native_id), workspace)
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_json(
            root / "manifest.json",
            {
                "schema_version": 1,
                "session_id": sid,
                "name": name or f"{workspace.name}-{sid[:8]}",
                "adapter": "codex_native",
                "workspace": str(workspace),
                "native_home": str(home),
                "native_id": native_id,
                "state": "ready" if native_id else "new",
                "process_state": "idle",
                "turn_status": "idle",
                "created_at": stamp(),
                "updated_at": stamp(),
                "last_launch": None,
                "owner_identity": None,
                "native_identity": None,
                **metadata,
            },
        )
        return ManagedSession(self, sid)

    def rename(self, name_or_id, new_name):
        validate_name(new_name)
        with locked(self.root / ".registry.lock", blocking=True):
            session = self.get(name_or_id)
            self._rename_locked(session, new_name)
        return session

    def _upper_child(self, parent, sessions):
        reverse = [s for s in sessions if s.manifest.get("upper_parent_sid") == parent.sid]
        saved = parent.manifest.get("upper_agent_sid")
        if saved:
            children = [s for s in sessions if s.sid == saved]
            if len(children) != 1 or children[0].manifest.get("upper_parent_sid") != parent.sid:
                raise ValueError("Invalid Upper Agent SID relationship; preserving saved sessions")
            if any(s.sid != saved for s in reverse):
                raise ValueError("Multiple Upper Agents are linked to this session")
            return children[0]
        if len(reverse) > 1:
            raise ValueError("Multiple Upper Agents are linked to this session")
        return reverse[0] if reverse else None

    def _rename_locked(self, session, new_name):
        parent_sid = session.manifest.get("upper_parent_sid")
        if parent_sid:
            expected = self.get(parent_sid).manifest["name"] + UPPER_SUFFIX
            if new_name != expected:
                raise ValueError(f"Upper Agent name is fixed to its parent name + {UPPER_SUFFIX}")
        sessions, plan = self.sessions(), []
        current, name, seen = session, new_name, set()
        while current:
            if current.sid in seen:
                raise ValueError("Cyclic Upper Agent relationship")
            seen.add(current.sid)
            validate_name(name)
            plan.append((current, name))
            current = self._upper_child(current, sessions)
            name += UPPER_SUFFIX
        names = [name for _, name in plan]
        if len(set(names)) != len(names) or any(
            s.sid not in seen and s.manifest["name"] in names for s in sessions
        ):
            raise ValueError("Session name already exists; choose another name")
        # Individual manifests are atomic; the registry lock excludes name
        # races. Resolve on the next entry repairs an interrupted family rename.
        for current, name in reversed(plan):
            if current.manifest["name"] != name:
                current.update(name=name)

    def upper_agent(self, name_or_id):
        """Resolve exactly one independently owned Agent for the parent SID."""
        with locked(self.root / ".registry.lock", blocking=True):
            parent = self.get(name_or_id)
            if parent.manifest.get("upper_parent_sid"):
                raise ValueError("Upper Agent already selected. Switch back to its parent.")
            expected = parent.manifest["name"] + UPPER_SUFFIX
            validate_name(expected)
            child = self._upper_child(parent, self.sessions())
            if child is None:
                child = self._create_locked(
                    Path(parent.manifest["workspace"]),
                    expected,
                    upper_parent_sid=parent.sid,
                    session_kind="upper_agent",
                )
            self._rename_locked(child, expected)
            if parent.manifest.get("upper_agent_sid") != child.sid:
                parent.update(upper_agent_sid=child.sid)
            return child

    def import_native(self, home, native_id, name=None):
        home = Path(home).expanduser().resolve()
        matches = rollouts(home, native_identity(native_id))
        if len(matches) != 1 or not matches[0][1].get("cwd"):
            raise ValueError("Native history must uniquely identify the session and workspace")
        if any(s.home == home and s.manifest.get("native_id") == native_id for s in self.sessions()):
            raise ValueError("This native session is already imported")
        with locked(home / ".kokoro-owner.lock"):
            return self.create(matches[0][1]["cwd"], name, home, native_id)


class ManagedSession:
    def __init__(self, store, sid):
        self.store, self.sid = store, identity(sid)
        self.root = store.root / sid

    @property
    def manifest(self):
        value = read_json(self.root / "manifest.json")
        if value.get("schema_version") != 1 or value.get("session_id") != self.sid:
            raise ValueError("Invalid session manifest")
        if any(
            not isinstance(value.get(key), str) for key in ("workspace", "native_home", "name", "updated_at")
        ):
            raise ValueError("Invalid session metadata")
        if not Path(value["workspace"]).is_absolute() or not Path(value["native_home"]).is_absolute():
            raise ValueError("Saved session paths must be absolute")
        return value

    @property
    def home(self):
        return Path(self.manifest["native_home"])

    def update(self, **values):
        with locked(self.root / ".metadata.lock", blocking=True):
            atomic_json(self.root / "manifest.json", {**self.manifest, **values, "updated_at": stamp()})

    def bind(self, native_id):
        saved = self.manifest.get("native_id")
        if saved and saved != native_id:
            raise ValueError("Native session identity changed; preserving the original SID")
        if not saved:
            self.update(native_id=native_identity(native_id), state="ready")

    def info(self):
        row = self.manifest
        busy = False
        for path in (self.root / ".owner.lock", self.home / ".kokoro-owner.lock"):
            if path.exists():
                try:
                    with locked(path):
                        pass
                except SessionBusy:
                    busy = True
        observed = (
            process_state(row.get("native_identity"))
            if row.get("process_state") in ("running", "launching")
            else "exited"
        )
        owner = self.home / ".kokoro-process.json"
        if owner.exists():
            try:
                saved = read_json(owner)
                if saved.get("process_state") in ("running", "launching"):
                    observed = process_state(saved.get("native_identity"))
            except (OSError, ValueError):
                observed = "unknown"
        busy = busy or observed != "exited"
        if (
            observed == "exited"
            and row.get("process_state") in ("running", "launching")
            and row.get("last_launch")
        ):
            if not (self.root / "launches" / row["last_launch"] / "result.json").exists():
                row = {**row, "state": "interrupted", "warning": "owner_exited_without_result"}
        model = None
        if row.get("last_launch"):
            try:
                launch = read_json(self.root / "launches" / identity(row["last_launch"]) / "launch.json")
                model = launch.get("model")
                from session_arguments import NATIVE_VALUES

                arguments, i = launch.get("arguments", []), 0
                while i < len(arguments):
                    arg = arguments[i]
                    if arg == "--":
                        break
                    flag, equal, value = arg.partition("=")
                    if arg in NATIVE_VALUES and i + 1 < len(arguments):
                        value = arguments[i + 1]
                    if flag in ("-m", "--model") and value:
                        model = value
                    elif flag in ("-c", "--config") and value:
                        try:
                            configured = tomllib.loads(value).get("model")
                            if isinstance(configured, str):
                                model = configured
                        except tomllib.TOMLDecodeError:
                            pass
                    i += 2 if arg in NATIVE_VALUES else 1
            except (OSError, ValueError, AttributeError, TypeError):
                pass
        return {
            **row,
            "busy": busy,
            "observed_process_state": observed,
            "model": model,
            "launch_count": sum(1 for _ in (self.root / "launches").glob("*/launch.json")),
        }

    @contextmanager
    def acquire(self):
        with locked(self.root / ".owner.lock"), locked(self.home / ".kokoro-owner.lock"):
            row = self.manifest
            owner = self.home / ".kokoro-process.json"
            if owner.exists():
                saved = read_json(owner)
                if (
                    saved.get("process_state") in ("running", "launching")
                    and process_state(saved.get("native_identity")) != "exited"
                ):
                    raise SessionBusy(
                        "Native home is used by a surviving or unknown process; reconcile it before resume"
                    )
            if row.get("process_state") in ("running", "launching"):
                observed = process_state(row.get("native_identity"))
                if observed != "exited":
                    raise SessionBusy(
                        "Previous native process is alive or unknown; reconcile it before resume"
                    )
            if row.get("native_id"):
                find_rollout(self.home, row["native_id"], row["workspace"])
            else:
                matches = rollouts(self.home)
                if len(matches) == 1:
                    find_rollout(self.home, matches[0][1]["id"], row["workspace"])
                    self.bind(matches[0][1]["id"])
                elif matches:
                    raise ValueError("Native history is ambiguous; import an exact native ID")
            yield

    def begin_launch(self, arguments, config):
        identifier = uuid.uuid4().hex
        root = self.root / "launches" / identifier
        atomic_json(
            root / "launch.json",
            {
                "launch_id": identifier,
                "session_id": self.sid,
                "workspace": self.manifest["workspace"],
                "arguments": arguments,
                "binary": config.data["codex"]["binary"],
                "started_at": stamp(),
            },
        )
        self.update(
            last_launch=identifier,
            owner_identity=process_identity(os.getpid()),
            native_identity=None,
            process_state="launching",
        )
        atomic_json(
            self.home / ".kokoro-process.json",
            {
                "session_id": self.sid,
                "launch_id": identifier,
                "process_state": "launching",
                "owner_identity": process_identity(os.getpid()),
                "native_identity": None,
            },
        )
        return LaunchRecord(self, root)


class LaunchRecord:
    def __init__(self, session, root):
        self.session, self.root, self.sequence = session, root, 0

    def event(self, kind, **values):
        self.sequence += 1
        fd = os.open(self.root / "events.jsonl", os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as stream:
            stream.write(
                json.dumps({"seq": self.sequence, "at": stamp(), "event": kind, **values}, ensure_ascii=False)
                + "\n"
            )
            stream.flush()

    def started(self, pid):
        native = process_identity(pid)
        self.session.update(native_identity=native, process_state="running")
        atomic_json(
            self.session.home / ".kokoro-process.json",
            {
                "session_id": self.session.sid,
                "launch_id": self.root.name,
                "process_state": "running",
                "native_identity": native,
            },
        )
        self.event("native.started", pid=pid)

    def finish(self, returncode, turn_status, warning=None, reason=None):
        state = "ready" if self.session.manifest.get("native_id") else "new"
        if turn_status in ("interrupted", "failed", "unknown") or (
            returncode != 0 and not self.session.manifest.get("native_id")
        ):
            state = "interrupted"
        result = {
            "session_id": self.session.sid,
            "launch_id": self.root.name,
            "returncode": returncode,
            "turn_status": turn_status,
            "warning": warning,
            "reason": reason,
            "ended_at": stamp(),
        }
        atomic_json(self.root / "result.json", result)
        self.session.update(state=state, process_state="exited", turn_status=turn_status, warning=warning)
        atomic_json(
            self.session.home / ".kokoro-process.json",
            {"session_id": self.session.sid, "launch_id": self.root.name, "process_state": "exited"},
        )
        self.event("native.exited", **result)
