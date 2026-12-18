# Experiment 001-003r — Web Session Workspace Shell

## Description

This is the second revision of Experiment 001. It keeps the center pane as a
real `codex --yolo` PTY rendered by xterm.js, while adding a multi-agent Agent Fleet workspace shell
for session names, active/saved counts, Resume/Fork actions, workspace context,
and session actions. The shell also includes a compact workspace sidebar,
native scrollback search (`Ctrl/Cmd+F`), session search (`Ctrl/Cmd+K`), fork
lineage, git branch/dirty status, toast notifications, and a mobile-safe
responsive layout. The 003r revision adds an Agent Fleet overview with live and
saved agent cards, fleet metrics, parent/fork context, and direct PTY, Resume,
Fork, Stop, and Copy screen actions.

The stable baseline remains in `exps/archive/001_native_codex_tui_wrapper`. This directory is the isolated revision for the richer Web workspace shell; changes here must not alter the stable baseline.

The center pane must remain a real Codex process connected through a PTY. Textual owns only the surrounding status panels: process state, workspace, PTY size, host load, free disk, elapsed time, and input/output byte count. `pyte` supplies the VT100/ANSI screen model so cursor movement, scrolling, alternate-screen redraws, and truecolor are preserved.

The wrapper must not implement a second chat protocol, replace Codex with `codex exec`, or copy native conversation history into Kokoro.

## Run

```bash
# From the repository root
python3 -m venv exps/archive/001_native_codex_tui_wrapper/.venv
exps/archive/001_native_codex_tui_wrapper/.venv/bin/pip install \
  -r exps/archive/001_003r_agent_fleet/requirements.txt
exps/archive/001_003r_agent_fleet/run.sh
```

`run.sh` exports the local proxy before starting Codex:

```bash
https_proxy=http://127.0.0.1:7890
http_proxy=http://127.0.0.1:7890
all_proxy=socks5://127.0.0.1:7890
```

The wrapper invokes the local `codex` command without pinning a version. Session resume and fork are passed to the native command:

```bash
exps/archive/001_003r_agent_fleet/run.sh --resume SESSION_ID
exps/archive/001_003r_agent_fleet/run.sh --fork SESSION_ID
```

With no explicit `--resume` or `--fork`, startup opens a Textual session picker. It scans only Codex `session_meta` records whose workspace matches the current directory, then offers the saved sessions and `NEW THREAD`. It does not load or duplicate conversation history.

## Acceptance criteria

- The center pane is the native Codex TUI and accepts its normal keyboard interaction.
- The surrounding Textual panels do not intercept ordinary Codex input.
- Workspace, model, resume, approval, tool, and history behavior remain Codex behavior.
- Exiting the wrapper terminates only the wrapper-owned Codex process.

The PTY layout and virtual-screen parser have been smoke-tested with `/bin/sh`; the default child command is the local `codex` executable.

## Web mode

The experiment also has a browser mode that keeps the native Codex TUI intact. The browser loads xterm.js, connects to a WebSocket, and renders the raw ANSI/VT bytes from a real `codex --yolo` PTY. The Web PTY removes an inherited `NO_COLOR` flag so Codex's native 24-bit ANSI colors are preserved. The HTML shell owns only session selection and host status; it does not reimplement Codex's conversation UI.

```bash
exps/archive/001_003r_agent_fleet/web.sh
```

Open [http://127.0.0.1:8770/](http://127.0.0.1:8770/). The HTTP page uses port `8771` for its WebSocket transport. The server exports the local proxy variables before starting Codex and uses the local `codex` executable without pinning a version.

The New dialog can start a fresh thread or resume a saved Codex session for the current workspace. Resume uses the current native CLI form, `codex --yolo resume SESSION_ID`; it is not a top-level `--resume` option. Active PTYs remain alive when the browser disconnects; a server restart requires starting or resuming the saved native session again.
