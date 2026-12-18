"""KoKoRo · Native Codex sessions

  ./nightly.sh                           start or reopen Web and show process status
  ./nightly.sh tui [-C DIR]              browse agents and timers in this terminal
  ./nightly.sh web --help                Web commands and remote access
  ./nightly.sh nightly                   pick a nightly session or start a new one
  ./nightly.sh --new-session NAME [-C DIR]
  ./nightly.sh --resume-session NAME_OR_SID
  ./nightly.sh --list-sessions [--launcher-json]
  ./nightly.sh --show-session NAME_OR_SID
  ./nightly.sh --rename-session NAME_OR_SID --session-name NAME
  ./nightly.sh --export-session NAME_OR_SID --export-format md
  ./nightly.sh --cli                     use native queue
  ./nightly.sh --app-server              local app-server and native TUI (default)
  ./nightly.sh --no-runner               use a direct foreground PTY
  ./nightly.sh runner --help             manage timers and receipts

Press → on an empty prompt for commands and events. Type upper and press Enter to switch.
Override storage with --session-root PATH and executable with KOKORO_CODEX.
"""

import os
import sys

from kokoro_config import ROOT, Config, extract_config
from native_frontend import launch_native_tui
from native_launch import session_action
from runner_protocol import Endpoint, RunnerSettings, extract_runner_options
from session_arguments import command_position, extract_session_args


def main(args):
    if args in (["app", "server"], ["app-server"]):
        args = ["--app-server"]
    path, args = extract_config(args)
    if args[:1] == ["runner"]:
        from runner_cli import main as runner_main

        return runner_main(args[1:], path)
    if args in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if args == ["--version"]:
        print("KoKoRo", (ROOT / "VERSION").read_text().strip())
        return 0
    runner, settings, args = extract_runner_options(args, default=True)
    actions, args = extract_session_args(args)
    if actions.get("root"):
        os.environ["KOKORO_SESSION_ROOT"] = actions["root"]
    config = Config(path)
    if session_action(config, actions, args):
        return 0
    if command_position(args) is not None or "--textual" in args:
        raise ValueError("Use a native TUI session. See nightly.sh --help")
    if not (os.isatty(0) and os.isatty(1)):
        raise ValueError("Interactive sessions require a terminal")
    endpoint = Endpoint(config, RunnerSettings(settings)) if runner else None
    return launch_native_tui(config, actions, args, endpoint=endpoint)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, ValueError) as e:
        print("KoKoRo:", e, file=sys.stderr)
        raise SystemExit(2)
