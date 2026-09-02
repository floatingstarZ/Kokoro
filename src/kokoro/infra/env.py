"""Small dotenv and secret-redaction helpers.

Migrated from HAI 041, with experiment-specific root discovery removed.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable

_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "AUTH", "COOKIE", "CREDENTIAL")


def project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return here.parents[3]


def find_default_env_file(start: str | Path | None = None) -> Path | None:
    starts = [Path(start).resolve()] if start is not None else []
    starts.extend((Path.cwd().resolve(), project_root()))
    seen: set[Path] = set()
    for candidate_start in starts:
        path = candidate_start if candidate_start.is_dir() else candidate_start.parent
        for parent in (path, *path.parents):
            if parent in seen:
                continue
            seen.add(parent)
            candidate = parent / ".env"
            if candidate.is_file():
                return candidate
            if (parent / "pyproject.toml").is_file():
                break
    return None


def resolve_env_file(path: str | Path | None) -> Path | None:
    if path is None or not str(path).strip():
        return find_default_env_file()
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate if candidate.is_file() else None
    for root in (Path.cwd(), project_root()):
        resolved = (root / candidate).resolve()
        if resolved.is_file():
            return resolved
    return None


def parse_env_lines(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        if not key:
            continue
        if len(value) >= 2 and value[:1] == value[-1:] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def load_env_file(path: str | Path | None = None, *, override: bool = False) -> Path | None:
    resolved = resolve_env_file(path)
    if resolved is None:
        return None
    for key, value in parse_env_lines(resolved.read_text(encoding="utf-8", errors="ignore")).items():
        if override or key not in os.environ:
            os.environ[key] = value
    return resolved


def is_secret_key(key: str) -> bool:
    upper = key.upper()
    return any(hint in upper for hint in _SECRET_HINTS)


def redact_value(key: str, value: Any) -> Any:
    if value is None or value == "":
        return value
    if is_secret_key(key):
        return "<redacted>"
    if isinstance(value, str) and len(value) > 256:
        return value[:128] + "...<truncated>"
    return value


def redact_mapping(value: Any) -> Any:
    """Recursively redact values whose keys look secret-bearing."""

    if isinstance(value, dict):
        return {str(key): redact_value(str(key), redact_mapping(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_mapping(item) for item in value]
    if isinstance(value, tuple):
        return [redact_mapping(item) for item in value]
    return value


def redacted_env(keys: Iterable[str]) -> dict[str, Any]:
    return {key: redact_value(key, os.environ.get(key)) for key in keys if key in os.environ}
