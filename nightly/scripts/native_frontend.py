"""Managed native TUI using the user's terminal directly, without repainting."""

from pathlib import Path

from session_arguments import (
    NATIVE_VALUES,
    explicit_workspace,
    normalize_workspace,
    validate_managed_args,
)
from session_store import SessionStore

STATUS_LINE = 'tui.status_line=["model-with-reasoning","current-dir","context-remaining"]'


def native_tui_arguments(arguments):
    arguments = normalize_workspace(arguments)
    # The terminal owns scrollback and soft wrapping in the main screen.
    index = 0
    while index < len(arguments):
        arg = arguments[index]
        if arg == "--":
            break
        if arg == "--no-alt-screen":
            return ["-c", STATUS_LINE, *arguments]
        index += 2 if arg in NATIVE_VALUES else 1
    return ["--no-alt-screen", "-c", STATUS_LINE, *arguments]


def launch_native_tui(config, actions, arguments, endpoint=None):
    from session_picker import choose_startup

    arguments = normalize_workspace(arguments)
    validate_managed_args(arguments)
    store = SessionStore(config.root)
    name, session = actions.get("new"), None
    if actions.get("resume"):
        session = store.get(actions["resume"])
    elif name is None and not arguments:
        session, name = choose_startup(store, endpoint, backend=config.backend)
    session = session or store.create(explicit_workspace(arguments) or Path.cwd(), name)
    from native_sessions import NativeSessions

    return NativeSessions(config, store, session, arguments, endpoint=endpoint).run()
