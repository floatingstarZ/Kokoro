"""Run the macOS Dock badge check against a disposable local Web Space."""

import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from test_web_refresh import WebRefresh

INITIAL = "a" * 32


def build_probe(directory, lab, env):
    app = directory / "Probe.app"
    shutil.copytree(HERE / "build/KoKoRo.app", app)
    plist = app / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info.update(
        CFBundleIdentifier=f"local.kokoro.desktop.check.{uuid.uuid4().hex}",
        CFBundleName="KoKoRo Check",
        CFBundleDisplayName="KoKoRo Check",
        KoKoRoProject=str(lab.s.cwd),
        KoKoRoLauncher=str(lab.s.cwd / "unused"),
        KoKoRoAgent=INITIAL,
        KoKoRoTestURL=f"http://127.0.0.1:{lab.http.server_port}",
    )
    plist.write_bytes(plistlib.dumps(info))
    exe = app / "Contents/MacOS" / info["CFBundleExecutable"]
    subprocess.run([
        "swiftc", "-swift-version", "5", "-D", "BADGE_TEST",
        "main.swift", "Network.swift", "BadgeProbe.swift", "-o", exe,
        "-framework", "Cocoa", "-framework", "WebKit",
    ], cwd=HERE, env=env, check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", app], env=env, check=True)
    return exe


def check(space, proc):
    action = space.cwd / "action"
    status = space.cwd / "badge"

    def command(value):
        pending = action.with_suffix(".tmp")
        pending.write_text(value, encoding="utf-8")
        pending.replace(action)

    def add(key, name, state="completed"):
        now = time.time()
        answer = f"answer-{key}"
        with space.lock, space.db:
            space.db.execute(
                "INSERT INTO messages(id,name,sender,state,body,output,turn,ts) VALUES(?,?,?,?,?,?,?,?)",
                (key, name, "user", state, "test", answer, key, now),
            )
            space.replies.add(key, now, answer)

    def expect(expected, send=None):
        if send:
            command(send)
        deadline = time.monotonic() + 8
        observed = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"Probe exited with {proc.returncode} while waiting for {expected}")
            if not action.exists() and status.exists():
                observed = status.read_text(encoding="utf-8")
                if observed == expected:
                    print("PASS", observed, flush=True)
                    return
            time.sleep(0.08)
        raise AssertionError(f"Expected {expected}, observed {observed}")

    expect("- hidden")
    add("fail", "甲", "failed")
    time.sleep(2.5)  # Allow a hidden-window poll to observe the failed turn.
    expect("- hidden")
    add("a1", "甲")
    expect("1 hidden")
    add("b1", "乙")
    expect("2 hidden")
    expect("1 active", "show")
    expect("1 minimized", "min")
    add("a2", "甲")
    expect("2 minimized")
    expect("1 active", "show")
    expect("1 hidden", "close")
    add("a3", "甲")
    expect("2 hidden")
    expect("1 active", "show")
    expect("- active", "all")
    expect("- active", "reload")
    command("quit")
    if proc.wait(timeout=4):
        raise AssertionError(f"Probe exited with {proc.returncode}")


def main():
    if not (HERE / "build/KoKoRo.app/Contents/Info.plist").is_file():
        raise SystemExit("Run macos/build.sh first to create macos/build/KoKoRo.app")
    env = os.environ.copy()  # WebRefresh redirects HOME for its Python server.
    lab = WebRefresh()
    try:
        lab.setUp()
        with lab.s.lock, lab.s.db:
            lab.s.db.execute("UPDATE agents SET sid=? WHERE sid='a'", (INITIAL,))
            lab.s.db.execute("UPDATE agents SET sid=? WHERE sid='b'", ("b" * 32,))
        with tempfile.TemporaryDirectory() as tmp:
            exe = build_probe(Path(tmp), lab, env)
            with subprocess.Popen([exe, "--check"], env=env) as proc:
                try:
                    check(lab.s, proc)
                finally:
                    if proc.poll() is None:
                        proc.kill()
    finally:
        lab.doCleanups()


if __name__ == "__main__":
    main()
