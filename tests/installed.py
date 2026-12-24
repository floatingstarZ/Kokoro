"""Run with the Python of a fresh wheel installation, outside the checkout."""

import os
from importlib.metadata import distribution, version
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import ProxyHandler, build_opener


def check(root):
    # Set HOME before importing KoKoRo. Never attach to the caller's Space.
    os.environ.update(HOME=str(root), KOKORO_NATIVE_HOME=str(root / "empty"), KOKORO_NO_BROWSER="1")
    for key in ("KOKORO_SPACES", "KOKORO_SPACE", "KOKORO_PORT", "CODEX_HOME", "PYTHONPATH"):
        os.environ.pop(key, None)
    from kokoro.runtime import BUNDLED, DATA, WEB_VERSION
    from kokoro.tui.attach import api_client
    from kokoro.tui.dashboard import Dashboard
    from kokoro.web.server import WEB_FILES

    assert BUNDLED.is_dir() and BUNDLED.is_relative_to(Path(sys.prefix).resolve())
    assert DATA.is_relative_to(root)
    assert (BUNDLED / "AGENTS.md").is_file()
    for name in ("kokoro", "kokoro-preferences", "kokoro-space"):
        assert (BUNDLED / "skills" / name / "SKILL.md").is_file()
    for script in ("kokoro-space/scripts/peers.py", "kokoro-space/scripts/read_capture.py",
                   "kokoro-preferences/scripts/preferences.py"):
        assert (BUNDLED / "skills" / script).is_file()
    assert (BUNDLED / "skills/kokoro-space/references/sessions.md").is_file()
    assert (BUNDLED.parent / "tui" / Dashboard.CSS_PATH).is_file()
    work = root / "示例 project"
    work.mkdir()

    def cli(*args):
        command = [str(Path(sys.executable).with_name("kokoro")), *args]
        return subprocess.check_output(command, cwd=work, text=True, timeout=40).strip()

    assert cli("--version") == "KoKoRo " + version("kokoro-proactive") == "KoKoRo " + WEB_VERSION
    assert "tui" in cli("web", "--help")
    for entry in distribution("kokoro-proactive").entry_points:
        if entry.group == "console_scripts":
            subprocess.run([str(Path(sys.executable).with_name(entry.name)), "--help"],
                           cwd=work, check=True, stdout=subprocess.DEVNULL, timeout=10)
    assert cli("web", "status") == "未运行"
    assert not (work / ".kokoro").exists()
    summary = cli()
    try:
        address = cli("web", "status")
        assert address in summary and str(work / ".kokoro/shared") in summary
        code = work / ".kokoro/code"
        assert str(code) in summary
        assert (code / "shared/skills/kokoro-space/scripts/peers.py").is_file()
        assert cli("web", "start", "--port", "0") == address
        assert Path(cli("web", "path")) == work / ".kokoro/shared"
        client = api_client(address, work)
        assert client("web-version")["backend_match"] is True
        assert client("preferences")["notes"] == []
        preferences = DATA / "preferences"
        preferences.mkdir(parents=True, exist_ok=True)
        (preferences / ("test--" + "0" * 32 + ".md")).write_text("shared preference")
        assert client("preferences")["notes"][0]["lines"] == ["shared preference"]
        assert not (code / "shared/preferences").exists()
        assert client("list")["agents"] == []
        opener = build_opener(ProxyHandler({}))
        for route, asset in WEB_FILES.items():
            with opener.open(address.split("/#")[0] + route, timeout=4) as response:
                assert response.read() == asset.read_bytes(), route
        sid = client("create", name="发布验证")["sid"]
        client("pin", sid=sid, pinned=True)
        cli("web", "stop")
        with (code / "src/kokoro/runtime.py").open("a") as f:
            f.write('\nWEB_VERSION = "local-edit"\n')
        work = work.rename(root / "已移动 project")
        client = api_client(cli("web", "start", "--port", "0"), work)
        assert client("web-version")["version"] == "local-edit"
        session, = client("list")["agents"]
        assert session["sid"] == sid and session["pinned"]
        client("delete", sid=sid, name=session["name"], direct=True)
        assert not client("list")["agents"]
        print(f"{WEB_VERSION} · installed CLI, skills, TUI style, isolated Space and {len(WEB_FILES)} assets OK")
    finally:
        cli("web", "stop")
    assert cli("web", "status") == "未运行"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory).resolve())
