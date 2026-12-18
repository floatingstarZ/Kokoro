"""Run a locally installed CLI in an isolated, persistent Codex home."""

from __future__ import annotations

import json
from contextlib import ExitStack
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from kokoro_config import Config, extract_config


def write_private(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".kokoro-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def prepare(config, arguments, session):
    """Only native Codex touches login data. Never put credentials in launch logs."""
    import shutil

    from upper_context import install

    env = dict(os.environ)
    home = session.home
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not session.manifest.get("imported") and home.is_relative_to(session.root):
        # Reuse native login. Isolate config writes (trust decisions, preferences).
        source = config.native_home
        for name in ("auth.json", "config.toml", "rules", "skills", "AGENTS.md"):
            original, local = source / name, home / name
            if not original.exists() or local.exists() or local.is_symlink():
                continue
            if name in ("config.toml", "AGENTS.md"):
                write_private(local, original.read_text())
            elif name == "skills" and session.manifest.get("upper_parent_sid"):
                local.mkdir(mode=0o700, exist_ok=True)
                for skill in original.iterdir():
                    if skill.name != "kokoro-upper":
                        (local / skill.name).symlink_to(skill)
            else:
                local.symlink_to(original)
    env["CODEX_HOME"] = str(home)
    env.pop("KOKORO_MANAGED_SESSION", None)
    env.pop("KOKORO_UPPER_PARENT_SID", None)
    parent = install(session, config)
    if parent:
        env["KOKORO_UPPER_PARENT_SID"] = parent
    binary = shutil.which(config.data["codex"]["binary"])
    if not binary:
        raise ValueError("Codex executable not found. Set KOKORO_CODEX or install codex.")
    return [binary, *arguments], env


def managed_launch(config, session, arguments):
    """Own locks in the supervisor, keep native tools free of lock descriptors."""
    from codex_adapter import NativeObserver
    from session_arguments import (
        explicit_workspace,
        resume_arguments,
        validate_managed_args,
    )

    explicit = explicit_workspace(arguments)
    if explicit is not None and explicit != Path(session.manifest["workspace"]):
        raise ValueError("Workspace differs from the saved session; resume uses its original workspace")
    if explicit is None:
        arguments = ["--cd", session.manifest["workspace"], *arguments]
    validate_managed_args(arguments)
    process, record, observer = None, None, None
    pending, deadline, previous = None, None, {}

    def forward(signum, _frame):
        nonlocal pending, deadline
        pending, deadline = signum, time.monotonic() + 2
        if process is not None and process.poll() is None:
            try:
                process.send_signal(signum)
            except ProcessLookupError:
                pass

    with session.acquire(), ExitStack() as resources:
        arguments = resume_arguments(arguments, session.manifest.get("native_id"))
        command, env = prepare(config, arguments, session)
        server = None
        if config.backend == "app-server":
            from app_transport import local_server

            url, server = resources.enter_context(local_server(session, command[0], env))
            command = [command[0], "--remote", url, *command[1:]]
        elif "--no-daemon" not in command and "exec" not in arguments:
            command.insert(1, "--no-daemon")
        safe_arguments = [a for a in arguments if a in ("--no-alt-screen", "resume")]
        record = session.begin_launch(safe_arguments, config)
        observer = NativeObserver(session, record.event)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            previous[sig] = signal.signal(sig, forward)
        reason, returncode = None, 127
        try:
            process = subprocess.Popen(command, env=env, cwd=session.manifest["workspace"], close_fds=True)
            record.started(process.pid)
            if pending:
                forward(pending, None)
            while process.poll() is None:
                if server and server.poll() is not None and deadline is None:
                    process.terminate()
                    deadline = time.monotonic() + 2
                try:
                    observer.scan()
                    if session.manifest.get("turn_status") != observer.status:
                        session.update(turn_status=observer.status)
                except (OSError, ValueError) as error:
                    observer.warning = str(error)
                try:
                    process.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    pass
                if deadline is not None and time.monotonic() >= deadline and process.poll() is None:
                    process.kill()
            returncode = process.returncode if process.returncode >= 0 else 128 - process.returncode
            if server and server.poll() is not None:
                reason, returncode = "app_server_exited", 70
            if pending:
                reason, returncode = signal.Signals(pending).name, 128 + pending
        except BaseException as error:
            reason = type(error).__name__
            raise
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            try:
                observer.scan()
            except (OSError, ValueError) as error:
                observer.warning = str(error)
            record.finish(returncode, observer.final_status(), observer.warning, reason)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        return returncode


def session_action(config, selected, arguments):
    """Read-only actions share this entry point with the overlay."""
    from session_store import SessionStore

    store = SessionStore(config.root)
    action = next((key for key in ("list", "show", "export", "import", "rename") if key in selected), None)
    if action is None:
        return False
    if arguments:
        raise ValueError("Run session queries/import/export separately from native arguments")
    if action == "list":
        rows = store.list()
        if selected.get("json"):
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        elif not rows:
            print("No saved sessions")
        else:
            from session_presentation import session_tree, tree_summary

            for row, heading, continuation in session_tree(rows):
                print(
                    tree_summary(row, heading, continuation)
                    + f"\n{continuation}    SID: {row['session_id']}\n"
                )
    elif action == "show":
        print(json.dumps(store.get(selected["show"]).info(), ensure_ascii=False, indent=2))
    elif action == "rename":
        session = store.rename(selected["rename"], selected["name"])
        print(json.dumps(session.info(), ensure_ascii=False, indent=2))
    elif action == "import":
        if not selected.get("home"):
            raise ValueError("--import-session requires --native-home")
        session = store.import_native(selected["home"], selected["import"], selected.get("name"))
        print(json.dumps(session.info(), ensure_ascii=False, indent=2))
    else:
        from session_export import export_session, format_export, write_export

        report = export_session(store.get(selected["export"]))
        text = format_export(report, selected.get("format", "json"))
        if selected.get("output"):
            output = write_export(selected["output"], text)
            print(f"Exported {len(report['exchanges'])} user messages to {output}", file=sys.stderr)
        else:
            sys.stdout.write(text)
    return True


def main():
    try:
        from platform_support import acquire_terminal

        acquire_terminal()
        selected, arguments = extract_config(sys.argv[1:])
        from session_arguments import (
            explicit_workspace,
            extract_session_args,
            normalize_workspace,
            validate_managed_args,
        )
        from session_store import SessionStore

        actions, arguments = extract_session_args(arguments)
        if actions.get("root"):
            os.environ["KOKORO_SESSION_ROOT"] = actions["root"]
        config = Config(selected)
        if session_action(config, actions, arguments):
            return 0
        arguments = normalize_workspace(arguments)
        if arguments and arguments[0] == "--":
            arguments = arguments[1:]
        store = SessionStore(config.root)
        managed = None
        if actions.get("new"):
            validate_managed_args(arguments)
            managed = store.create(explicit_workspace(arguments) or Path.cwd(), actions["new"])
        elif actions.get("resume"):
            managed = store.get(actions["resume"])
        elif os.environ.get("KOKORO_MANAGED_SESSION"):
            managed = store.get(os.environ["KOKORO_MANAGED_SESSION"])
        if managed:
            return managed_launch(config, managed, arguments)
        raise ValueError("Use nightly.sh to start a session")
    except (OSError, ValueError) as exc:
        print(f"KoKoRo: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
