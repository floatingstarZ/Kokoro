"""An editable runtime for one project. Never copy the installation's data directory."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

from kokoro.runtime import DATA, MODULES, SHARED, WEB_VERSION


def sources():
    yield MODULES / "kokoro_web.py", Path("src/kokoro_web.py")
    package = MODULES / "kokoro"
    for path in sorted(package.rglob("*")):
        relative = path.relative_to(package)
        if any(p.startswith(".") or p in ("_defaults", "__pycache__") for p in relative.parts):
            continue
        if path.suffix in {".py", ".html", ".css", ".js", ".tcss"} and path.is_file():
            yield path, Path("src/kokoro") / relative
    yield SHARED / "AGENTS.md", Path("shared/AGENTS.md")
    for skill in ("kokoro", "kokoro-space", "kokoro-preferences"):
        folder = SHARED / "skills" / skill
        for path in [folder / "SKILL.md", *sorted((folder / "references").glob("*.md")),
                     *sorted((folder / "scripts").glob("*.py"))]:
            yield path, Path("shared") / path.relative_to(SHARED)


def install(code):
    """Publish a complete copy once. Existing files belong to the project."""
    with tempfile.TemporaryDirectory(dir=code.parent, prefix=".code-") as tmp:
        folder = Path(tmp)
        for src, relative in sources():
            if src.is_symlink():
                raise ValueError(f"不复制链接文件：{src}")
            dest = folder / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        (folder / "README.md").write_text(
            f"# KoKoRo {WEB_VERSION} · 本项目的运行代码\n\n"
            "后台在 `src/kokoro/core/`，Web 在 `src/kokoro/web/`，TUI 在 `src/kokoro/tui/`。"
            "项目级 Agent 约定和技能在 `shared/`，会话和成果在上一级的 `../shared/`。\n\n"
            "复用启动器的 Python 和依赖。修改静态资源后刷新页面，修改 Python 后保存草稿，"
            "等任务结束，在项目根目录运行 `kokoro web stop`，再运行 `kokoro`。\n\n"
            "副本不会被启动器覆盖。修复期间可先停服，再用 `kokoro web open --global` 运行安装版。\n",
            encoding="utf8",
        )
        try:
            folder.rename(code)
        except OSError:
            if not code.is_dir():
                raise
            return False
    return True


def launch(code, argv, trust=False):
    """Switch interpreters before importing project modules, including the TUI."""
    project = code.parent
    if code.is_symlink():
        raise ValueError(f"项目代码目录不能是符号链接：{code}")
    created = not code.exists() and install(code)
    # Only a copy we made on this device is enabled by default. Directory identity
    # survives a rename but doesn't grant execution to a different copy of the tree.
    st = code.stat()
    marker = Path.home() / ".local/share/kokoro/local-code" / (
        f"{(project / 'id').read_text().strip()}-{st.st_dev}-{st.st_ino}"
    )
    entry = code / "src/kokoro_web.py"
    if not created and not trust and not marker.is_file():
        raise ValueError(
            "项目已有来自其他位置的 KoKoRo 代码。确认可信后用 kokoro web open --local 启用，"
            "或用 kokoro web open --global 运行安装版。"
        )
    if not entry.is_file() or entry.resolve() != entry or not (code / "src/kokoro/__init__.py").is_file():
        raise ValueError(f"项目代码不完整：{code}。可用 kokoro web open --global 启动安装版。")
    if created or trust:
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        marker.touch(mode=0o600)
    env = dict(os.environ, KOKORO_CODE=str(code), KOKORO_PREFERENCES=str(DATA / "preferences"))
    os.execve(sys.executable, [sys.executable, "-B", str(entry), *argv], env)
