"""Local Runner endpoint, configuration and identity-safe daemon startup."""

import errno
import fcntl
import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

from kokoro_config import ROOT
from session_store import process_state

PROTOCOL = 1
MAX_FRAME = 32 * 1024 * 1024


def extract_runner_options(arguments, default=False):
    from session_arguments import NATIVE_VALUES

    enabled, path, result = default, None, []
    i = 0
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            result.extend(arguments[i:])
            break
        if arg == "--runner":
            enabled = True
        elif arg == "--no-runner":
            enabled = False
        elif arg == "--runner-config" or arg.startswith("--runner-config="):
            enabled = True
            if "=" in arg:
                path = arg.split("=", 1)[1]
            else:
                i += 1
                if i == len(arguments):
                    raise ValueError("--runner-config requires a path")
                path = arguments[i]
        else:
            result.append(arg)
            if arg in NATIVE_VALUES:
                i += 1
                if i == len(arguments):
                    raise ValueError(f"{arg} requires a value")
                result.append(arguments[i])
        i += 1
    return enabled, path, result


class RunnerSettings:
    def __init__(self, path=None):
        self.path = Path(path or ROOT / "config/runner.toml").resolve()
        self.data = tomllib.loads(self.path.read_text())
        expected = {
            "runner": {
                "poll_seconds",
                "observation_seconds",
                "heartbeat_seconds",
                "input_limit_bytes",
                "pending_input_limit_bytes",
            },
            "recording": {"enabled", "segment_bytes", "segments"},
            "cruise": {"enabled", "interval_seconds"},
        }
        if set(self.data) != set(expected) or any(
            set(self.data[k]) != fields for k, fields in expected.items()
        ):
            raise ValueError("Unknown or missing Runner configuration fields")
        for group, fields in expected.items():
            for key in fields:
                value = self.data[group][key]
                if key == "enabled":
                    if type(value) is not bool:
                        raise ValueError("Runner enabled flags must be booleans")
                elif type(value) not in (int, float) or value <= 0 or not value < float("inf"):
                    raise ValueError("Runner limits must be finite positive numbers")
        for key in ("input_limit_bytes", "pending_input_limit_bytes"):
            if type(self.data["runner"][key]) is not int:
                raise ValueError("Runner byte and row limits must be integers")
        if self.data["runner"]["input_limit_bytes"] > 262144:
            raise ValueError("Runner input limit is too large")
        if self.data["runner"]["poll_seconds"] < 0.01 or self.data["cruise"]["interval_seconds"] < 0.1:
            raise ValueError("Runner sampling interval is too small")
        if any(type(self.data["recording"][k]) is not int for k in ("segment_bytes", "segments")):
            raise ValueError("Recording limits must be integers")


def signature(config, settings):
    return hashlib.sha256(
        json.dumps(
            {
                "config_path": str(config.path),
                "home": str(config.native_home),
                "config": config.data,
                "settings": settings.data,
                "source_root": str(ROOT),
                "version": (ROOT / "VERSION").read_text().strip(),
                "protocol": PROTOCOL,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()


def socket_path(root):
    folder = Path("/tmp") / f"kokoro-runner-{os.getuid()}"
    digest = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:32]
    return folder / (digest + ".sock")


def private_socket_directory(path):
    folder = path.parent
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid():
        raise ValueError("Runner socket directory has an unexpected owner")
    folder.chmod(0o700)


class Endpoint:
    def __init__(self, config, settings=None):
        self.config = config
        self.settings = settings or RunnerSettings()
        self.root = config.root
        self.runtime = self.root / ".runner"
        self.socket = socket_path(self.root)
        self.instance_id = None
        self.process = None

    def call(self, operation, timeout=2, **arguments):
        request = {"protocol": PROTOCOL, "operation": operation, **arguments}
        if self.instance_id is not None:
            request["instance_id"] = self.instance_id
        raw = json.dumps(request, ensure_ascii=False, allow_nan=False).encode() + b"\n"
        if len(raw) > 1048576:
            raise ValueError("Runner request exceeds one MiB")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                sock.connect(str(self.socket))
                sock.sendall(raw)
                with sock.makefile("rb") as stream:
                    line = stream.readline(MAX_FRAME + 1)
            if len(line) > MAX_FRAME or not line.endswith(b"\n"):
                raise ValueError("Invalid Runner response frame")
            response = json.loads(line)
            if not response.get("ok"):
                raise ValueError(response.get("error", "Runner request failed"))
            return response["result"]
        except (OSError, json.JSONDecodeError) as error:
            raise RunnerConnectionError(error, self.runtime) from None

    def status(self):
        try:
            return {**self.call("status", timeout=0.5), "connection_status": "ready"}
        except ValueError as error:
            record = "valid"
            try:
                saved = json.loads((self.runtime / "service.json").read_text())
                if not isinstance(saved, dict):
                    raise ValueError("Invalid service record")
            except FileNotFoundError:
                saved = {}
                record = "missing"
            except (OSError, ValueError):
                saved = {}
                record = "unreadable"
            connection = error.kind if isinstance(error, RunnerConnectionError) else "unavailable"
            observed = (
                process_state(saved["identity"])
                if saved.get("identity")
                else ("not_started" if record == "missing" and connection == "socket_missing" else "unknown")
            )
            return {
                **saved,
                "reachable": False,
                "observed_process_state": observed,
                "service_record": record,
                "connection_status": connection,
                "connection_error": str(error),
            }

    def ensure(self):
        self.runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(self.runtime / "start.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            deadline = time.monotonic() + 12
            while True:
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        raise ValueError("Runner startup is owned by another launcher")
                    time.sleep(0.02)
            state = self.status()
            if not state.get("reachable"):
                if state.get("connection_status") == "permission_denied":
                    raise ValueError(
                        "Runner socket access denied; check caller sandbox/permissions. No replacement was started"
                    )
                if state.get("observed_process_state") not in ("exited", "not_started"):
                    raise ValueError(
                        "Runner identity is alive or unknown but socket unavailable; no replacement was started"
                    )
                log = os.open(self.runtime / "service.log", os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
                env = dict(os.environ)
                env.pop("KOKORO_MANAGED_SESSION", None)
                env["KOKORO_NATIVE_HOME"] = str(self.config.native_home)
                env["KOKORO_SESSION_ROOT"] = str(self.root)
                env["KOKORO_CONFIG"] = str(self.config.path)
                try:
                    child = subprocess.Popen(
                        [
                            sys.executable,
                            str(ROOT / "scripts/runner_service.py"),
                            "--kokoro-config",
                            str(self.config.path),
                            "--runner-config",
                            str(self.settings.path),
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=log,
                        env=env,
                        start_new_session=True,
                        close_fds=True,
                        cwd=ROOT,
                    )
                    self.process = child
                    # Retain/reap our child even if the frontend detaches while
                    # the independent service keeps running.
                    threading.Thread(target=child.wait, daemon=True).start()
                finally:
                    os.close(log)
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    state = self.status()
                    if state.get("reachable"):
                        break
                    if child.poll() is not None:
                        raise ValueError(f"Runner startup failed; inspect {self.runtime / 'service.log'}")
                    time.sleep(0.03)
                if not state.get("reachable"):
                    raise ValueError("Runner startup did not become ready")
            if state.get("signature") != signature(self.config, self.settings):
                raise ValueError(
                    "Running Runner uses different configuration or source; stop it explicitly before changing configuration"
                )
            self.instance_id = state["instance_id"]
            return state
        finally:
            os.close(descriptor)


class RunnerConnectionError(ValueError):
    """Keep transport evidence distinct from daemon process evidence."""

    def __init__(self, error, runtime):
        number = getattr(error, "errno", None)
        self.kind = (
            "permission_denied"
            if number in (errno.EACCES, errno.EPERM)
            else "socket_missing"
            if number == errno.ENOENT
            else "connection_refused"
            if number == errno.ECONNREFUSED
            else "timeout"
            if isinstance(error, TimeoutError)
            else "transport_error"
        )
        hint = (
            "; local socket access may be blocked by the caller sandbox/permissions"
            if self.kind == "permission_denied"
            else ""
        )
        super().__init__(
            f"Runner connection failed: {type(error).__name__}{hint}; inspect {runtime / 'service.json'}"
        )
