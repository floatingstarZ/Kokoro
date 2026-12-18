"""The local CLI owns all model, provider and permission settings."""

import os
import tomllib
from pathlib import Path

from session_arguments import NATIVE_VALUES

ROOT = Path(__file__).resolve().parents[1]


def extract_config(args):
    path = os.getenv("KOKORO_CONFIG")
    rest = []
    it = iter(args)
    for arg in it:
        if arg in ("--app-server", "--cli"):
            os.environ["KOKORO_BACKEND"] = arg[2:]
            continue
        if arg == "--":
            rest.extend([arg, *it])
            break
        if arg == "--kokoro-config" or arg.startswith("--kokoro-config="):
            path = arg.partition("=")[2] or next(it, None)
            if not path:
                raise ValueError("Missing --kokoro-config value")
        else:
            rest.append(arg)
            if arg in NATIVE_VALUES:
                value = next(it, None)
                if value is None:
                    raise ValueError(f"{arg} requires a value")
                rest.append(value)
    return path, rest


class Config:
    def __init__(self, path=None):
        self.path = Path(path or ROOT / "config/kokoro.toml").expanduser().resolve()
        self.data = tomllib.loads(self.path.read_text())
        self.backend = os.getenv("KOKORO_BACKEND", "app-server")
        if self.backend not in ("cli", "app-server"):
            raise ValueError("Choose cli or app-server")
        self.data["backend"] = self.backend
        self.native_home = (
            Path(os.getenv("KOKORO_NATIVE_HOME") or os.getenv("CODEX_HOME") or "~/.codex")
            .expanduser()
            .resolve()
        )
        raw = os.getenv("KOKORO_SESSION_ROOT")
        self.root = (
            Path(raw).expanduser()
            if raw
            else ROOT.parent / Path(self.data["paths"]["session_root"]).expanduser()
        ).resolve()
        if self.backend == "app-server" and not raw:
            self.root = self.root.with_name(self.root.name + "-app")
        self.data["paths"]["session_root"] = str(self.root)
        binary = os.getenv("KOKORO_CODEX") or self.data["codex"]["binary"]
        if "/" in binary:
            binary = str(Path(binary).expanduser().resolve())
        self.data["codex"]["binary"] = binary
