# Experiment 001-005r — Grok-inspired Control Plane

## Description

This revision keeps the center pane as a real `codex --yolo` PTY rendered by
xterm.js, and adds a Grok-inspired control plane around the 004r storage shell.
The control button (`◎`) opens a Primary Supervisor and role roster, explicit
Fast/Think/DeepSearch/Background modes, durable role memory, and editable
approval drafts. The action menu also supports Redirect current turn and Stop
current PTY. The storage button (`▣`) keeps the 004r native session location,
ZIP backup/load, SQLite index, and capture behavior.

The selected directory contains Codex's native `sessions/` files, a Kokoro
SQLite index, `kokoro-control.json`, `captures/`, and `backups/`.

The initial location can also be selected without opening the UI:
`KOKORO_STORAGE_ROOT=/path/to/storage exps/archive/001_005r_grok_control_plane/web.sh`.

Each web PTY records raw output in `captures/<web-session-id>/output.bin` and
input/resize/close events in `events.jsonl`. This preserves the interactive
surface without replacing the existing transport-level `capture_proxy`.

The stable baseline remains in `exps/archive/001_native_codex_tui_wrapper`. This directory is the isolated revision for the richer Web workspace shell; changes here must not alter the stable baseline.

The center pane must remain a real Codex process connected through a PTY. Textual owns only the surrounding status panels: process state, workspace, PTY size, host load, free disk, elapsed time, and input/output byte count. `pyte` supplies the VT100/ANSI screen model so cursor movement, scrolling, alternate-screen redraws, and truecolor are preserved.

The wrapper must not implement a second chat protocol, replace Codex with `codex exec`, or copy native conversation history into Kokoro.

## Run

```bash
# From the repository root
python3 -m venv exps/archive/001_native_codex_tui_wrapper/.venv
exps/archive/001_native_codex_tui_wrapper/.venv/bin/pip install \
  -r exps/archive/001_005r_grok_control_plane/requirements.txt
exps/archive/001_005r_grok_control_plane/run.sh
```

`run.sh` exports the local proxy before starting Codex:

```bash
https_proxy=http://127.0.0.1:7890
http_proxy=http://127.0.0.1:7890
all_proxy=socks5://127.0.0.1:7890
```

The wrapper invokes the local `codex` command without pinning a version. Session resume and fork are passed to the native command:

```bash
exps/archive/001_005r_grok_control_plane/run.sh --resume SESSION_ID
exps/archive/001_005r_grok_control_plane/run.sh --fork SESSION_ID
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
exps/archive/001_005r_grok_control_plane/web.sh
```

Open [http://127.0.0.1:8770/](http://127.0.0.1:8770/). The HTTP page uses port `8771` for its WebSocket transport. The server exports the local proxy variables before starting Codex and uses the local `codex` executable without pinning a version.

The control and storage APIs are also available for scripts:

```bash
curl http://127.0.0.1:8770/api/storage
curl -X POST http://127.0.0.1:8770/api/storage/backup \
  -H 'Content-Type: application/json' -d '{"name":"before-refactor"}'
curl -X POST http://127.0.0.1:8770/api/storage/configure \
  -H 'Content-Type: application/json' -d '{"root":"/tmp/kokoro-sessions"}'
curl -X POST http://127.0.0.1:8770/api/storage/load \
  -H 'Content-Type: application/json' -d '{"archive":"/tmp/backup.zip"}'

curl http://127.0.0.1:8770/api/control
curl -X POST http://127.0.0.1:8770/api/control/approvals \
  -H 'Content-Type: application/json' \
  -d '{"title":"Review diff","summary":"Approve the proposed change"}'
```

The New dialog can start a fresh thread or resume a saved Codex session for the current workspace. Resume uses the current native CLI form, `codex --yolo resume SESSION_ID`; it is not a top-level `--resume` option. Active PTYs remain alive when the browser disconnects; a server restart requires starting or resuming the saved native session again.
