"""Run the source checkout's isolated checks. See docs/verification.md."""

import argparse
import importlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UNIT = Path("tests")
NIGHTLY = Path("nightly/tests")
NET = UNIT / "network"
QUICK = ("launcher", "subagent", "team", "tui_timer_flow")
FULL = ("web", "watch", "chat", "peer", "rework", "preferences", "decision", "alignment", "tabs",
        "reading_resume", "history_page", "history_search", "needs_attention", "goal_summary", "star_summary",
        "version", "tui_pty", "tui_reader", "tui_goal_control")
# The value names the Python test that starts this browser script.
BROWSER = {
    "chat_focus": "chat.browser_focus", "chat": "chat.browser", "watch": "watch.browser", "alignment": "alignment.browser", "decision": "decision.browser",
    "version": "version.browser", "reading_resume": "reading_resume.desktop",
    "tabs": "tabs.browser", "delete": "tabs.delete", "preferences": "tabs.preferences",
    "reply": "tabs.replies", "reply_window": "tabs.reply_window",
    "history_search": "history_search.desktop",
    "needs_attention": "needs_attention.narrow_queue",
    "history_scroll": "tabs.history_scroll", "history_page": "history_page.desktop",
}
NODE = ("flow", "flow_trace", "network", "subagent", "compare",
        "goal_progress", "font", "refresh", "star_navigation", "network_trace",
        "guide", "marks", "composer")


def suites(full):
    """Keep required files even if deleted. Also collect new suites by convention."""
    for folder, names in [(UNIT, ("gate", "infra", "sessions", "state_queries", "web_refresh")),
                          (NIGHTLY, ("input", "resilience", "rules", "terminal"))]:
        required = {folder / f"test_{name}.py" for name in names}
        for path in sorted(required.union(folder.glob("test_*.py"))):
            yield path, ""
    quick = [NET / f"{name}_checks.py" for name in QUICK]
    for path in quick:
        yield path, ""
    if full:
        for mode in ("cli", "app-server"):
            yield NIGHTLY / "native_smoke.py", mode
        yield NET / "lifecycle.py", ""
        yield NET / "space_probe.py", ""
        required = {NET / f"{name}_checks.py" for name in FULL}
        compare = NET / "compare_checks.py"
        for path in sorted(required.union(NET.glob("*_checks.py")).difference(quick, [compare])):
            yield path, ""
        wrapped = {NET / f"{name}_checks.cjs" for name in BROWSER}
        required = {NET / f"{name}_checks.cjs" for name in NODE}
        for path in sorted(required.union(NET.glob("*_checks.cjs")) - wrapped):
            yield path, "node"


def run_tests():
    """Child process. Network labs inherit other suites, including their tests."""
    path = Path(sys.argv[1])
    sys.path.insert(0, str(path.parent.resolve()))
    module = importlib.import_module(path.stem)
    suite = unittest.TestSuite()
    methods = set()
    for cls in vars(module).values():
        if isinstance(cls, type) and issubclass(cls, unittest.TestCase) and cls.__module__ == module.__name__:
            for name in unittest.defaultTestLoader.getTestCaseNames(cls):
                if name in vars(cls):
                    methods.add(name)
                    suite.addTest(cls(name))
    expected = suite.countTestCases()
    for owner in (*BROWSER.values(), "reading_resume.narrow"):
        group, method = owner.split(".")
        if path == NET / f"{group}_checks.py" and f"test_{method}" not in methods:
            sys.exit(f"missing browser test: {owner}")
    if not expected:
        sys.exit(f"no tests: {path}")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun != expected:
        sys.exit(1)
    print(f"\nverified {result.testsRun}")


def environment(home):
    cache = "Library/Caches" if sys.platform == "darwin" else ".cache"
    browsers = Path.home() / cache / "ms-playwright"
    path = [str(Path(sys.executable).parent), os.environ["PATH"]]
    if sys.platform == "darwin":
        # Some PTY fixtures retain PATH but drop KOKORO_NO_BROWSER.
        guard = Path(home) / "bin" / "open"
        guard.parent.mkdir()
        guard.symlink_to("/usr/bin/false")
        path.insert(0, str(guard.parent))
    return dict(
        PATH=os.pathsep.join(path),
        HOME=home, TMPDIR=home, LANG="en_US.UTF-8", TERM="xterm-256color",
        PYTHON=sys.executable, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1",
        KOKORO_SPACES=home + "/spaces", KOKORO_NATIVE_HOME=home + "/empty",
        KOKORO_SESSION_ROOT=home + "/sessions", KOKORO_NO_BROWSER="1",
        NO_PROXY="127.0.0.1,localhost", GIT_CONFIG_NOSYSTEM="1",
        NODE_PATH=os.environ.get("NODE_PATH", str(Path.home() / "node_modules")),
        PLAYWRIGHT_BROWSERS_PATH=os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(browsers)),
    )


def check_dependencies(plan, full):
    files = [path for path, _ in plan]
    if full:
        files += [NET / "compare_checks.py", *(NET / f"{name}_checks.cjs" for name in BROWSER)]
    for path in files:
        if not (ROOT / path).is_file():
            sys.exit(f"missing suite: {path}")
        if path.suffix == ".cjs" and path.stem.removesuffix("_checks") in BROWSER:
            if not re.search(r"\bchromium\s*\.\s*launch\s*\(", (ROOT / path).read_text()):
                sys.exit(f"missing Chromium launch: {path}")
    with tempfile.TemporaryDirectory() as home:
        env = environment(home)
        imports = "import psutil, websockets, yaml, textual, agentrecall" + (", pyte" if full else "")
        subprocess.run([sys.executable, "-B", "-c", imports], cwd=ROOT, env=env, check=True)
        if full:
            for tool in ("git", "codex", "node"):
                subprocess.run([tool, "--version"], cwd=ROOT, env=env, check=True)
            subprocess.run(["node", "-e", "require('playwright').chromium.launch().then(b=>b.close())"],
                           cwd=ROOT, env=env, check=True)


def run(path, mode):
    with tempfile.TemporaryDirectory() as home:
        env = environment(home)
        if mode == "node":
            env["NODE_OPTIONS"] = "--test-reporter=tap"
            cmd = ["node", path]
            if path.name == "compare_checks.cjs":
                cmd = [sys.executable, "-Bu", path.with_suffix(".py")]
        else:
            if mode:
                env["KOKORO_TEST_MODE"] = mode
            cmd = [sys.executable, "-Bu", "-c", "from scripts.verify import run_tests; run_tests()", path]
        result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
        print(result.stdout, end="", flush=True)
        result.check_returncode()
        if mode == "node":
            # node --test reports an empty file itself as a passing test.
            if re.search(r"^# Subtest: .*\.cjs$", result.stdout, re.M):
                return 0
            counts = dict(re.findall(r"^# (tests|pass) (\d+)$", result.stdout, re.M))
            if counts.get("tests") == counts.get("pass"):
                return int(counts.get("pass", 0))
            return 0
        match = re.search(r"^verified (\d+)$", result.stdout, re.M)
        return int(match[1]) if match else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--quick", action="store_true", help="unit, nightly, launcher, native events and Textual")
    modes.add_argument("--full", action="store_true", help="also run native Codex, network, PTY and Chromium")
    args = parser.parse_args()
    plan = list(suites(args.full))
    try:
        check_dependencies(plan, args.full)
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"dependency check failed: {exc} (see docs/verification.md)")
    total = 0
    failed = []
    for path, mode in plan:
        label = f"{path} {mode}".strip()
        print(f"\n>>> {label}", flush=True)
        try:
            count = run(path, mode)
            if not count:
                raise ValueError("empty or incomplete results")
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"FAIL {label}: {exc}", file=sys.stderr)
            failed.append(label)
        else:
            print(f"PASS {label} ({count})", flush=True)
            total += count
    if failed:
        sys.exit("Failed suites: " + ", ".join(failed))
    print(f"PASS {len(plan)} suites, {total} tests")


if __name__ == "__main__":
    main()
