#!/usr/bin/env python3
"""Experiment 001: native Codex TUI inside a Textual status shell.

Codex remains the interactive center. Textual only owns the surrounding
status panels and forwards terminal keystrokes to the Codex PTY.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import pty
import select
import shutil
import signal
import struct
import subprocess
import termios
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from rich.text import Text
from pyte import Screen as PyteScreenModel
from pyte import Stream as PyteStream
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Static


class CodexTerminal(Static):
    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.vt = PyteTerminalScreen()
        self.bytes_seen = 0

    def on_resize(self, _event: object) -> None:
        self.vt.resize(max(1, self.size.width - 2), max(1, self.size.height - 2))

    def feed(self, data: str, byte_count: int) -> None:
        self.bytes_seen += byte_count
        self.vt.feed(data)
        self.update(self.vt.rich_text())


class PyteTerminalScreen:
    """Thin adapter around pyte's complete VT100/ANSI screen model."""

    def __init__(self, width: int = 80, height: int = 24) -> None:
        self.screen = PyteScreenModel(width, height)
        self.stream = PyteStream(self.screen)

    def resize(self, width: int, height: int) -> None:
        self.screen.resize(lines=max(1, height), columns=max(1, width))

    def feed(self, data: str) -> None:
        self.stream.feed(data)

    @staticmethod
    def _style(cell: object) -> str:
        parts: list[str] = []
        if getattr(cell, "bold", False): parts.append("bold")
        if getattr(cell, "italics", False): parts.append("italic")
        if getattr(cell, "underscore", False): parts.append("underline")
        fg, bg = getattr(cell, "fg", "default"), getattr(cell, "bg", "default")
        if fg != "default": parts.append("#" + fg.lstrip("#") if len(str(fg).lstrip("#")) == 6 else str(fg))
        if bg != "default": parts.extend(["on", "#" + bg.lstrip("#") if len(str(bg).lstrip("#")) == 6 else str(bg)])
        return " ".join(parts)

    def rich_text(self) -> Text:
        text = Text()
        for y in range(self.screen.lines):
            row = self.screen.buffer.get(y, {})
            for x in range(self.screen.columns):
                cell = row.get(x)
                if cell is None:
                    text.append(" ")
                else:
                    text.append(cell.data, style=self._style(cell))
            text.append("\n")
        return text


@dataclass(frozen=True)
class SessionChoice:
    session_id: str
    path: Path
    cwd: str
    originator: str
    model: str
    updated_at: float


def discover_sessions(workspace: Path) -> list[SessionChoice]:
    """Read only Codex session metadata for this workspace."""
    codex_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser()
    sessions: dict[str, SessionChoice] = {}
    root = codex_home / "sessions"
    if not root.is_dir():
        return []
    workspace = workspace.resolve()
    for path in root.rglob("*.jsonl"):
        try:
            with path.open("r", encoding="utf-8") as stream:
                first = json.loads(stream.readline())
            payload = first.get("payload") if isinstance(first, dict) else {}
            if first.get("type") != "session_meta" or not isinstance(payload, dict):
                continue
            cwd = str(payload.get("cwd") or "")
            if not cwd or Path(cwd).expanduser().resolve() != workspace:
                continue
            session_id = str(payload.get("session_id") or payload.get("id") or "")
            if not session_id:
                continue
            mtime = path.stat().st_mtime
            sessions[session_id] = SessionChoice(session_id, path, cwd, str(payload.get("originator") or "codex"), str(payload.get("model") or "native"), mtime)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
    return sorted(sessions.values(), key=lambda item: item.updated_at, reverse=True)


class SessionPicker(App):
    CSS = """
    Screen { align: center middle; background: #0c110d; color: #dce8d5; }
    #panel { width: 82; height: 80%; border: round #5c7854; background: #111811; padding: 1 2; }
    #title { color: #d9ff72; text-style: bold; height: 2; }
    #list { height: 1fr; color: #cbd8c4; }
    #help { height: 2; color: #8fa28a; }
    """

    def __init__(self, workspace: Path, sessions: list[SessionChoice]) -> None:
        super().__init__()
        self.workspace, self.sessions = workspace, sessions
        self.index = 0
        self.choice: str | None = None

    def compose(self) -> ComposeResult:
        from textual.containers import Vertical
        with Vertical(id="panel"):
            yield Static("KOKORO  /  SELECT CODEX SESSION", id="title")
            yield Static("", id="list")
            yield Static("↑↓ select · Enter resume · n new thread · q quit", id="help")

    def on_mount(self) -> None:
        self.render_choices()

    def render_choices(self) -> None:
        lines = ["  NEW THREAD  · start a fresh native Codex session"]
        for item in self.sessions:
            stamp = dt.datetime.fromtimestamp(item.updated_at).astimezone().strftime("%Y-%m-%d %H:%M")
            lines.append(f"  {item.session_id[:8]}  {stamp}  {item.model}  ({item.originator})")
        output = Text()
        for index, line in enumerate(lines):
            output.append(("> " if index == self.index else "  ") + line + "\n", style="bold #d9ff72" if index == self.index else "#cbd8c4")
        self.query_one("#list", Static).update(output)

    def on_key(self, event) -> None:
        if event.key in {"q", "escape", "ctrl+c"}:
            self.exit(); return
        count = len(self.sessions) + 1
        if event.key in {"down", "j"}: self.index = (self.index + 1) % count
        elif event.key in {"up", "k"}: self.index = (self.index - 1) % count
        elif event.key in {"n"}: self.index = 0
        elif event.key in {"enter", "return"}:
            self.choice = self.sessions[self.index - 1].session_id if self.index > 0 else "__new__"
            self.exit()
            return
        else:
            return
        self.render_choices()


def choose_session(workspace: Path) -> str | None:
    picker = SessionPicker(workspace, discover_sessions(workspace))
    picker.run()
    return picker.choice


class CodexProcess:
    def __init__(self, app: "CodexWrapper", command: list[str]) -> None:
        self.app, self.command = app, command
        self.master: int | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self.started_at = time.monotonic()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        master, slave = pty.openpty()
        self.master = master
        self.process = subprocess.Popen(self.command, stdin=slave, stdout=slave, stderr=slave, close_fds=True, start_new_session=True)
        os.close(slave)
        os.set_blocking(master, False)
        self.thread = threading.Thread(target=self._read, name="codex-pty-reader", daemon=True)
        self.thread.start()

    def _read(self) -> None:
        assert self.master is not None
        while self.process is not None and self.process.poll() is None:
            ready, _, _ = select.select([self.master], [], [], 0.2)
            if not ready: continue
            try: data = os.read(self.master, 65536)
            except OSError: break
            if not data: break
            self.app.call_from_thread(self.app.terminal.feed, data.decode("utf-8", errors="replace"), len(data))
        self.app.call_from_thread(self.app.set_process_status, self.process.returncode if self.process else None)

    def write(self, data: bytes) -> None:
        if self.master is not None:
            try: os.write(self.master, data)
            except OSError: pass

    def resize(self, width: int, height: int) -> None:
        if self.master is not None:
            try: fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", max(1, height), max(1, width), 0, 0))
            except OSError: pass

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            try: os.killpg(self.process.pid, signal.SIGTERM)
            except OSError: pass
        if self.master is not None:
            try: os.close(self.master)
            except OSError: pass


class CodexWrapper(App):
    CSS = """
    Screen { background: #0c110d; color: #dce8d5; }
    #top { height: 2; background: #1b2a1c; color: #d9ff72; padding: 0 2; }
    #body { height: 1fr; }
    #terminal { width: 1fr; height: 1fr; border: round #5c7854; padding: 1; background: #0b0f0c; color: #dce8d5; }
    #stats { width: 22; height: 1fr; border-left: solid #304931; padding: 1 1; background: #131c14; color: #a9bca5; }
    #bottom { height: 2; background: #18231a; color: #9faf9a; padding: 0 2; }
    """
    BINDINGS = [("ctrl+q", "quit", "Quit wrapper")]

    def __init__(self, command: list[str]) -> None:
        super().__init__()
        self.command = command
        self.terminal = CodexTerminal(id="terminal")
        self.proc: CodexProcess | None = None
        self.process_status = "starting"

    def compose(self) -> ComposeResult:
        yield Static("KOKORO  /  CODEX NATIVE TUI WRAPPER", id="top")
        with Horizontal(id="body"):
            yield self.terminal
            yield Static("", id="stats")
        yield Static("Starting Codex…  Ctrl-Q quits wrapper; all other keys go to native Codex.", id="bottom")

    def on_mount(self) -> None:
        self.proc = CodexProcess(self, self.command)
        self.proc.start()
        self.set_interval(1, self.refresh_stats)
        self.set_interval(0.5, self.sync_size)
        self.set_timer(0.5, self.sync_size)
        self.refresh_stats()

    def on_resize(self, _event: object) -> None:
        self.sync_size()

    def sync_size(self) -> None:
        try:
            stats = self.query_one("#stats", Static)
        except Exception:
            return
        narrow = self.size.width < 112
        stats.styles.display = "none" if narrow else "block"
        if self.proc is not None and self.terminal.size.width > 2 and self.terminal.size.height > 2:
            self.terminal.vt.resize(self.terminal.size.width - 2, self.terminal.size.height - 2)
            self.proc.resize(self.terminal.size.width - 2, self.terminal.size.height - 2)
            self.terminal.update(self.terminal.vt.rich_text())

    def set_process_status(self, code: int | None) -> None:
        self.process_status = f"exited ({code})" if code is not None else "exited"
        self.refresh_stats()

    def refresh_stats(self) -> None:
        if not self.is_mounted: return
        proc = self.proc.process if self.proc else None
        load = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
        disk = shutil.disk_usage(os.getcwd())
        elapsed = int(time.monotonic() - self.proc.started_at) if self.proc else 0
        stats = f"CODEX\n\nstatus   {self.process_status}\npid      {proc.pid if proc else '-'}\nelapsed  {elapsed}s\nload     {load:.2f}\ndisk     {disk.free // (1024**3)} GiB free\npty      {self.terminal.size.width}×{self.terminal.size.height}\nbytes    {self.terminal.bytes_seen:,}\n\nWORKSPACE\n{os.getcwd()}"
        self.query_one("#stats", Static).update(stats)
        self.query_one("#bottom", Static).update(f"native codex · {self.command[0]}  |  status: {self.process_status}  |  load {load:.2f}  |  free {disk.free // (1024**3)} GiB  |  Ctrl-Q quits wrapper")

    def on_key(self, event) -> None:
        if event.key == "ctrl+q" or event.character == "\x11":
            self.exit(); return
        if self.proc is None: return
        mapping = {"enter": b"\r", "backspace": b"\x7f", "delete": b"\x1b[3~", "up": b"\x1b[A", "down": b"\x1b[B", "left": b"\x1b[D", "right": b"\x1b[C", "home": b"\x1b[H", "end": b"\x1b[F", "tab": b"\t", "escape": b"\x1b"}
        if event.key in mapping: self.proc.write(mapping[event.key])
        elif event.key.startswith("ctrl+") and len(event.key) == 6: self.proc.write(bytes([ord(event.key[-1]) - 96]))
        elif event.character: self.proc.write(event.character.encode("utf-8"))
        event.stop()

    def on_unmount(self) -> None:
        if self.proc is not None: self.proc.stop()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Experiment 001: native Codex TUI wrapped in Textual status panels")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--model")
    parser.add_argument("--resume")
    parser.add_argument("--fork")
    parser.add_argument("--no-picker", action="store_true", help="start a new native session without showing the session picker")
    parser.add_argument("--codex", default="codex", help="native Codex executable")
    parser.add_argument("codex_args", nargs=argparse.REMAINDER)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    workspace = args.workspace.resolve()
    if not args.resume and not args.fork and not args.no_picker:
        selected = choose_session(workspace)
        if selected is None:
            return 0
        if selected != "__new__":
            args.resume = selected
    command = [args.codex]
    if args.resume: command += ["resume", args.resume]
    elif args.fork: command += ["fork", args.fork]
    if args.model: command += ["--model", args.model]
    # The native Codex command understands --cd. Custom commands are used for
    # parser smoke tests and must receive only their own passthrough args.
    if Path(args.codex).name == "codex":
        command += ["--cd", str(workspace)]
    command += args.codex_args
    CodexWrapper(command).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
