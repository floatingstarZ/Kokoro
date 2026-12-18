"""Workspace data travels with the project. Machine credentials never do."""

import fcntl
import hashlib
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

MODULES = Path(__file__).resolve().parents[1]
PROJECT = MODULES.parent
BUNDLED = MODULES / "kokoro/_defaults"
SHARED = BUNDLED if BUNDLED.is_dir() else PROJECT / "shared"
DATA = Path.home() / ".local/share/kokoro" if SHARED == BUNDLED else SHARED
LOCAL_CODE = PROJECT if os.getenv("KOKORO_CODE") == str(PROJECT) else None
WEB_VERSION = "0.13.0"


def uid():
    return uuid.uuid4().hex


def legacy_paths(workdir):
    """v0.12 layout, still used when KOKORO_SPACES is explicitly set."""
    override = os.getenv("KOKORO_SPACES")
    key = hashlib.sha256(os.fsencode(workdir)).hexdigest()[:24]
    root = Path(override or DATA / "state/spaces").expanduser().resolve() / key
    base = root.parent / "public" if override else DATA / "spaces"
    name = re.sub(r"[^\w.-]", "_", workdir.name)[:48] or "root"
    return root, base / f"{name}-{key[:10]}"


def paths(workdir):
    cwd = workdir.resolve()
    if os.getenv("KOKORO_SPACES"):
        return legacy_paths(cwd)
    project = cwd / ".kokoro"
    state, shared = project / "state", project / "shared"
    for path in (project, state, shared):
        if path.is_symlink():
            raise ValueError(f"工作空间目录不能是符号链接：{path}")
    if project.exists():
        if not (project / "id").is_file():
            raise ValueError(f"{project} 已存在但缺少 KoKoRo 标识，请先核对目录")
    else:
        old, archive = legacy_paths(cwd)
        if not (old / "migrated").exists() and (old.exists() or archive.exists()):
            return old, archive
    return state, shared


def space_dir(workdir):
    return paths(workdir)[0]


def public_dir(workdir):
    return paths(workdir)[1]


def machine_dir(root):
    """Keep service keys, logs, credentials and path-dependent Codex indexes local."""
    if root.name != "state" or root.parent.name != ".kokoro":
        return root
    identity = root.parent / "id"
    if not identity.exists():
        return root  # read-only discovery before the first start
    if identity.is_symlink() or not re.fullmatch("[a-f0-9]{32}", token := identity.read_text().strip()):
        raise ValueError(f"无效的工作空间标识：{identity}")
    key = hashlib.sha256(os.fsencode(root) + token.encode()).hexdigest()[:24]
    return Path.home() / ".local/share/kokoro/runtime" / key


def _copy_legacy(old, archive, staging):
    # The old archive and native sessions share rollouts. Preserve those links
    # within the new tree without sharing any mutable files with the backup.
    copied = {}

    def copy(src, dst):
        st = os.stat(src)
        if st.st_nlink > 1:
            first = copied.setdefault((st.st_dev, st.st_ino), dst)
            if first != dst:
                return os.link(first, dst)
        return shutil.copy2(src, dst)

    for source, dest in ((archive, staging / "shared"), (old / "codex/sessions", staging / "state/sessions")):
        if source.is_dir():
            shutil.copytree(source, dest, symlinks=True, copy_function=copy)
    for name in ("space.sqlite", "space.sqlite-wal", "space.sqlite-journal"):
        if (old / name).is_file():
            shutil.copy2(old / name, staging / "state" / name)


def prepare_workspace(workdir):
    """Initialize on start only. An already-running legacy server keeps its paths."""
    cwd = workdir.resolve()
    root, archive = paths(cwd)
    if os.getenv("KOKORO_SPACES"):
        return root
    project = cwd / ".kokoro"
    if project.exists():
        state = project / "state"
        machine_dir(state)  # validate before opening any writable files
        ignore = project / ".gitignore"
        if ignore.is_symlink():
            raise ValueError(f"忽略文件不能是符号链接：{ignore}")
        if not ignore.exists():
            ignore.write_text("*\n")
        return state

    def install():
        with tempfile.TemporaryDirectory(dir=cwd, prefix=".kokoro-init-") as tmp:
            staging = Path(tmp)
            (staging / ".gitignore").write_text("*\n")
            (staging / "id").write_text(uid() + "\n")
            (staging / "state").mkdir(mode=0o700)
            if root != project / "state":
                _copy_legacy(root, archive, staging)
            try:
                staging.rename(project)
            except OSError:
                if not (project / "id").is_file():
                    raise

    if root == project / "state":
        install()
    else:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (root / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not project.exists():
                install()
                (root / "migrated").touch()
    return space_dir(cwd)
