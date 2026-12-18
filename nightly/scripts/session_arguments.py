"""KoKoRo session options; native option values and -- remain untouched."""

from pathlib import Path

NATIVE_VALUES = {
    "-c",
    "--config",
    "-m",
    "--model",
    "-p",
    "--profile",
    "-i",
    "--image",
    "-s",
    "--sandbox",
    "-a",
    "--ask-for-approval",
    "--add-dir",
    "--enable",
    "--disable",
    "-C",
    "--cd",
    "--workspace",
    "-w",
    "--output-last-message",
    "-o",
    "--output-schema",
    "--local-provider",
    "--remote",
    "--remote-auth-token-env",
    "--thread-source",
    "--cyber-access-program",
    "--env",
}
VALUES = {
    "--new-session": "new",
    "--resume-session": "resume",
    "--show-session": "show",
    "--export-session": "export",
    "--export-format": "format",
    "--export-output": "output",
    "--session-root": "root",
    "--import-session": "import",
    "--native-home": "home",
    "--session-name": "name",
    "--rename-session": "rename",
}
FLAGS = {"--list-sessions": "list", "--launcher-json": "json"}


def extract_session_args(arguments):
    selected, native, i = {}, [], 0
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            native.extend(arguments[i:])
            break
        flag, equal, value = arg.partition("=")
        if flag in VALUES:
            if not equal:
                i += 1
                if i >= len(arguments):
                    raise ValueError(f"{flag} requires a value")
                value = arguments[i]
            if not value or VALUES[flag] in selected:
                raise ValueError(f"Invalid or repeated {flag}")
            selected[VALUES[flag]] = value
        elif arg in FLAGS:
            selected[FLAGS[arg]] = True
        else:
            native.append(arg)
            if arg in NATIVE_VALUES:
                i += 1
                if i >= len(arguments):
                    raise ValueError(f"{arg} requires a value")
                native.append(arguments[i])
        i += 1
    if sum(key in selected for key in ("new", "resume", "list", "show", "export", "import", "rename")) > 1:
        raise ValueError("Choose one session action")
    if any(key in selected for key in ("format", "output")) and "export" not in selected:
        raise ValueError("--export-format/--export-output require --export-session")
    if "home" in selected and "import" not in selected:
        raise ValueError("--native-home requires --import-session")
    if "name" in selected and not any(key in selected for key in ("import", "rename")):
        raise ValueError("--session-name requires --import-session or --rename-session")
    if "rename" in selected and "name" not in selected:
        raise ValueError("--rename-session requires --session-name NEW_NAME")
    if selected.get("format", "json") not in ("json", "markdown", "md"):
        raise ValueError("Export format must be json or markdown")
    return selected, native


def explicit_workspace(arguments):
    i = 0
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            break
        if arg in ("-C", "--cd", "--workspace", "-w"):
            return Path(arguments[i + 1]).expanduser().resolve()
        if arg.startswith(("--cd=", "--workspace=")):
            return Path(arg.split("=", 1)[1]).expanduser().resolve()
        i += 2 if arg in NATIVE_VALUES else 1
    return None


def command_position(arguments):
    i = 0
    commands = {
        "exec",
        "e",
        "resume",
        "fork",
        "review",
        "login",
        "logout",
        "mcp",
        "app-server",
        "queue",
        "features",
        "help",
        "completion",
        "debug",
        "sandbox",
    }
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            return None
        if arg in NATIVE_VALUES:
            i += 2
            continue
        if not arg.startswith("-"):
            return i if arg in commands else None
        i += 1
    return None


def resume_arguments(arguments, native_id):
    if not native_id:
        return list(arguments)
    index = command_position(arguments)
    if index is None:
        return ["resume", native_id, *arguments]
    if arguments[index] not in ("exec", "e"):
        raise ValueError("Managed resume accepts a TUI prompt or exec, without another native command")
    if arguments[index + 1 : index + 2] == ["resume"]:
        raise ValueError("Use --resume-session without a second native resume")
    prefix, rest, suffix, i = list(arguments[:index]), [], arguments[index + 1 :], 0
    global_values = {
        "-s",
        "--sandbox",
        "-a",
        "--ask-for-approval",
        "-p",
        "--profile",
        "-C",
        "--cd",
        "--add-dir",
    }
    while i < len(suffix):
        arg = suffix[i]
        if arg == "--":
            rest.extend(suffix[i:])
            break
        size = 2 if arg in NATIVE_VALUES else 1
        target = prefix if arg.split("=", 1)[0] in global_values else rest
        target.extend(suffix[i : i + size])
        i += size
    return [*prefix, "exec", "resume", native_id, *rest]


def normalize_workspace(arguments):
    result, i = [], 0
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            result.extend(arguments[i:])
            break
        size = 2 if arg in NATIVE_VALUES else 1
        group = list(arguments[i : i + size])
        if arg in ("--workspace", "-w"):
            group[0] = "--cd"
        elif arg.startswith("--workspace="):
            group[0] = "--cd=" + arg.split("=", 1)[1]
        result.extend(group)
        i += size
    return result


def validate_managed_args(arguments, new=False):
    index = command_position(arguments)
    if index is not None and arguments[index] not in ("exec", "e"):
        raise ValueError("Managed sessions accept a TUI prompt or exec; use --resume-session to restore")
    if index is not None and arguments[index + 1 : index + 2] == ["resume"]:
        raise ValueError("Use --resume-session without a second native resume")
    i = 0
    while i < len(arguments):
        arg = arguments[i]
        if arg == "--":
            break
        if arg.split("=", 1)[0] in ("--ephemeral", "--remote"):
            raise ValueError("Managed local sessions require persistent local history")
        i += 2 if arg in NATIVE_VALUES else 1


def followup_arguments(arguments):
    """Keep native options, without replaying a startup prompt into new sessions."""
    result, index = [], 0
    while index < len(arguments):
        arg = arguments[index]
        if arg == "--":
            break
        size = 2 if arg in NATIVE_VALUES else 1
        if arg.split("=", 1)[0] not in ("--cd", "-C", "--workspace", "-w", "-i", "--image"):
            if arg.startswith("-"):
                result.extend(arguments[index : index + size])
        index += size
    return result
