"""Session storage, backup, restore, and capture paths for experiment 001-004r.

Codex remains the owner of native history.  This module only chooses the
``CODEX_HOME`` used by the PTY, keeps a small Kokoro control database beside
it, and stores reversible backups and PTY capture evidence.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any

from kokoro.infra.session_store import SessionStore
from kokoro.infra.trajectory.capture_proxy import summarize_capture_dir


CONFIG_PATH = Path(os.environ.get("KOKORO_WEB_STORAGE_CONFIG", "~/.kokoro/web-storage.json")).expanduser()


def _safe_name(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip())
    return value.strip(".-")[:80] or "backup"


@dataclass(frozen=True, slots=True)
class StoragePaths:
    root: Path
    codex_home: Path
    sessions: Path
    captures: Path
    backups: Path
    database: Path


class StorageManager:
    """Own the active native session home without copying Codex transcripts."""

    def __init__(self, root: str | Path | None = None, *, config_path: Path = CONFIG_PATH) -> None:
        self.config_path = config_path.expanduser().resolve()
        chosen = root or self._configured_root()
        self._set_paths(Path(chosen).expanduser().resolve())

    def _configured_root(self) -> Path:
        try:
            value = json.loads(self.config_path.read_text(encoding="utf-8"))
            root = value.get("active_root") if isinstance(value, dict) else None
            if root:
                return Path(str(root))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        return Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser()

    def _set_paths(self, root: Path) -> None:
        self.root = root
        system_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser().resolve()
        # Preserve the existing Codex layout by default.  A user-selected
        # project directory gets a contained codex-home so it is portable.
        self.native_home = root == system_home or root.name == ".codex"
        codex_home = root if self.native_home else root / "codex-home"
        self.paths = StoragePaths(root, codex_home, codex_home / "sessions", root / "captures", root / "backups", root / "kokoro.sqlite3")
        self.paths.codex_home.mkdir(parents=True, exist_ok=True)
        self.paths.sessions.mkdir(parents=True, exist_ok=True)
        self.paths.captures.mkdir(parents=True, exist_ok=True)
        self.paths.backups.mkdir(parents=True, exist_ok=True)
        self._bridge_codex_files(system_home)

    def _bridge_codex_files(self, system_home: Path) -> None:
        """Make a custom home usable with local Codex auth without copying secrets."""
        if self.native_home or not system_home.is_dir():
            return
        for name in ("auth.json", "config.toml"):
            source, target = system_home / name, self.paths.codex_home / name
            if source.exists() and not target.exists():
                try:
                    target.symlink_to(source)
                except OSError:
                    # A copy is only a compatibility fallback for files that
                    # are not present; the session archive never includes it.
                    if name == "config.toml":
                        shutil.copy2(source, target)

    def configure(self, root: str | Path) -> dict[str, Any]:
        if not str(root).strip():
            raise ValueError("storage root is required")
        root_path = Path(root).expanduser().resolve()
        self._set_paths(root_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps({"active_root": str(root_path)}, indent=2) + "\n", encoding="utf-8")
        return self.to_dict()

    def open_store(self) -> SessionStore:
        return SessionStore(self.paths.database)

    def capture_summary(self) -> dict[str, Any]:
        dirs = [item for item in self.paths.captures.iterdir() if item.is_dir()]
        total_bytes = sum(path.stat().st_size for item in dirs for path in item.rglob("*") if path.is_file())
        proxy = summarize_capture_dir(self.paths.captures)
        manifest = self.paths.captures / "capture_manifest.json"
        if manifest.exists():
            try:
                value = json.loads(manifest.read_text(encoding="utf-8"))
                proxy["request_count"] = sum(int(item.get("capture_count") or 0) for item in value.get("chains") or [])
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                proxy["error"] = "invalid capture manifest"
        return {"enabled": True, "capture_dir": str(self.paths.captures), "pty_capture_count": len(dirs), "bytes": total_bytes, "proxy": proxy}

    def to_dict(self) -> dict[str, Any]:
        files = list(self.paths.sessions.rglob("*.jsonl"))
        return {"root": str(self.paths.root), "codex_home": str(self.paths.codex_home), "sessions_dir": str(self.paths.sessions), "captures_dir": str(self.paths.captures), "backups_dir": str(self.paths.backups), "database": str(self.paths.database), "native_home": self.native_home, "session_file_count": len(files), "capture": self.capture_summary(), "backups": self.list_backups()}

    def list_backups(self) -> list[dict[str, Any]]:
        result = []
        for path in sorted(self.paths.backups.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                result.append({"name": path.name, "path": str(path), "size": path.stat().st_size, "updated_at": path.stat().st_mtime})
            except OSError:
                continue
        return result

    def backup(self, name: str | None = None) -> dict[str, Any]:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        filename = f"{_safe_name(name or 'kokoro-session-backup')}-{stamp}.zip"
        destination = self.paths.backups / filename
        manifest = {"schema_version": "kokoro-session-storage-backup-v1", "created_at": time.time(), "source_root": str(self.paths.root), "session_file_count": len(list(self.paths.sessions.rglob("*.jsonl")))}
        if self.paths.database.exists():
            with sqlite3.connect(self.paths.database) as connection:
                connection.execute("PRAGMA wal_checkpoint(FULL)")
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for path in self.paths.sessions.rglob("*"):
                if path.is_file():
                    archive.write(path, Path("codex_sessions") / path.relative_to(self.paths.sessions))
            if self.paths.database.exists():
                archive.write(self.paths.database, "kokoro.sqlite3")
            for path in self.paths.captures.rglob("*"):
                if path.is_file():
                    archive.write(path, Path("captures") / path.relative_to(self.paths.captures))
        return {"path": str(destination), "name": destination.name, "size": destination.stat().st_size, "manifest": manifest}

    def load(self, archive_path: str | Path) -> dict[str, Any]:
        source = Path(archive_path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
            if "manifest.json" not in names:
                raise ValueError("backup manifest.json is missing")
            manifest = json.loads(archive.read("manifest.json"))
            if manifest.get("schema_version") != "kokoro-session-storage-backup-v1":
                raise ValueError("unsupported backup schema")
            for name in names:
                if name == "manifest.json" or name == "kokoro.sqlite3" or name.startswith("codex_sessions/") or name.startswith("captures/"):
                    continue
                raise ValueError(f"unsupported archive entry: {name}")
            auto_backup = self.backup("before-load") if self.paths.database.exists() or any(self.paths.sessions.rglob("*.jsonl")) else None
            restored_sessions = restored_captures = 0
            for name in names:
                if name.startswith("codex_sessions/") and not name.endswith("/"):
                    relative = PurePosixPath(name).relative_to("codex_sessions")
                    if any(part in {"", ".", ".."} for part in relative.parts):
                        raise ValueError(f"unsafe archive entry: {name}")
                    target = self.paths.sessions.joinpath(*relative.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as handle, target.open("wb") as output:
                        shutil.copyfileobj(handle, output)
                    restored_sessions += 1
                elif name.startswith("captures/") and not name.endswith("/"):
                    relative = PurePosixPath(name).relative_to("captures")
                    if any(part in {"", ".", ".."} for part in relative.parts):
                        raise ValueError(f"unsafe archive entry: {name}")
                    target = self.paths.captures.joinpath(*relative.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as handle, target.open("wb") as output:
                        shutil.copyfileobj(handle, output)
                    restored_captures += 1
                elif name == "kokoro.sqlite3":
                    with archive.open(name) as handle, self.paths.database.open("wb") as output:
                        shutil.copyfileobj(handle, output)
            return {"source": str(source), "manifest": manifest, "restored_sessions": restored_sessions, "restored_capture_files": restored_captures, "auto_backup": auto_backup}

