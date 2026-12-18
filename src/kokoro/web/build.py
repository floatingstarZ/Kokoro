"""Local Web build identity. Git is optional and only consulted at server startup."""

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

from kokoro.runtime import MODULES, PROJECT

ROOT = PROJECT if MODULES.name == "src" else MODULES


def digest(content):
    return hashlib.sha256(content).hexdigest()


def backend_files():
    files = {MODULES / "kokoro_web.py"}
    for name, module in sys.modules.copy().items():
        if name != "kokoro" and not name.startswith("kokoro."):
            continue
        filename = getattr(module, "__file__", None)
        if isinstance(filename, str) and filename.endswith(".py"):
            # PYTHONPATH may use a symlink, e.g. /tmp versus /private/tmp.
            path = Path(filename).resolve()
            if path.is_relative_to(MODULES / "kokoro"):
                files.add(path)
    return sorted(path.relative_to(ROOT) for path in files)


def source_id(files):
    h = hashlib.sha256()
    try:
        for path in files:
            h.update(str(path).encode() + b"\0")
            h.update(hashlib.sha256((ROOT / path).read_bytes()).digest())
    except OSError:
        return None
    return h.hexdigest()


def revision(files):
    if not (ROOT / ".git").exists() or any(k in os.environ for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")):
        return None
    try:
        status = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "status",
             "--porcelain=v2", "--branch", "--no-ahead-behind", "--untracked-files=all", "--", *files],
            cwd=ROOT, capture_output=True, timeout=1, check=True,
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.fullmatch(rb"# branch.oid ([0-9a-f]{40,64})", status[0]) if status else None
    if match:
        return dict(head=match[1][:10].decode(), dirty=any(not line.startswith(b"# ") for line in status))


class WebBuild:
    def __init__(self):
        self.files = backend_files()
        self.start = source_id(self.files)
        self.git = revision(self.files)

    def check(self, assets):
        current = source_id(self.files)
        try:
            page = {url: digest(path.read_bytes()) for url, path in assets.items()}
        except OSError:
            page = None
        return dict(
            startup=self.start and self.start[:12], git=self.git, page=page,
            backend_match=self.start == current if self.start and current else None,
        )
