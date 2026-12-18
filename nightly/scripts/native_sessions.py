"""Own native session frontends, isolate input, and switch via native redraws."""

import fcntl
import json
import os
import re
import signal
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path
from types import SimpleNamespace

from codex_adapter import NativeObserver
from native_controls import SessionMenu, TerminalInput
from input_protocol import decode_key
from native_terminal import NativeTerminal, cell_text
from session_arguments import followup_arguments
from session_store import LaunchRecord
from upper_requests import RequestInterceptor, save_request


class NativeSessions:
    def __init__(self, config, store, first, arguments, endpoint=None):
        self.config, self.store = config, store
        self.first, self.arguments = first, arguments
        self.endpoint = endpoint
        self.detaching = False
        self.runner_state = {}
        self.runner_scan = 0
        self.closing = None
        if endpoint:
            endpoint.ensure()
        self.panes = {}
        self.selected = self.base = None
        self.menu = self.requested = None
        self.upper_owner = None
        self.upper_shown = False
        self.upper_finish = None
        self.upper_after = bytearray()
        self.menu_result = None
        self.after_menu = bytearray()
        self.after_action = bytearray()
        self.redraw = None
        self.stopping = None
        self.previous = {}
        self.parser = TerminalInput(self.send, self.paste_changed)

    def paste_changed(self, active):
        if self.menu:
            self.menu.pasting = active
            return
        if not self.selected:
            return
        gate = self.selected.request_capture
        if active:
            gate.begin_paste(self.selected.terminal.boundary.bracketed_paste)
        else:
            gate.end_paste()

    def open(self, session, arguments=None):
        from native_frontend import native_tui_arguments

        workspace = Path(session.manifest["workspace"])
        terminal = NativeTerminal(workspace)
        terminal.visible = terminal.display_output = False
        terminal.resize()
        terminal.input_handler = self.parser.feed
        # A native TUI may flush its canonical input queue while entering raw
        # mode. Keep early user input in our buffer until that transition ends.
        terminal.input_ready = lambda: not (termios.tcgetattr(terminal.master)[3] & termios.ICANON)
        before = session.manifest.get("last_launch")
        command = [
            str(Path(__file__).resolve().parents[1] / "cli_start.sh"),
            "--kokoro-config",
            str(self.config.path),
            "--session-root",
            str(self.store.root),
            "--resume-session",
            session.sid,
            *native_tui_arguments(arguments if arguments is not None else followup_arguments(self.arguments)),
        ]
        if self.endpoint:
            command = [
                sys.executable,
                str(Path(__file__).with_name("native_runner_relay.py")),
                "--kokoro-config",
                str(self.config.path),
                "--session-root",
                str(self.store.root),
                "--sid",
                session.sid,
                "--runner-config",
                str(self.endpoint.settings.path),
                "--",
                *native_tui_arguments(
                    arguments if arguments is not None else followup_arguments(self.arguments)
                ),
            ]
        try:
            process = subprocess.Popen(
                command,
                cwd=workspace,
                env=dict(os.environ, KOKORO_CTTY=str(os.getpid())),
                stdin=terminal.slave,
                stdout=terminal.slave,
                stderr=terminal.slave,
                close_fds=True,
                start_new_session=True,
            )
        except BaseException:
            os.close(terminal.master)
            os.close(terminal.slave)
            raise
        terminal.attach(process)
        pane = SimpleNamespace(
            session=session,
            terminal=terminal,
            process=process,
            observer=NativeObserver(session, lambda *_args, **_kwargs: None),
            last_scan=0,
            before=before,
            finalized=False,
            menu_output=bytearray(),
            needs_transcript_redraw=False,
            notice="",
            notice_until=0,
        )
        pane.request_capture = RequestInterceptor(
            forward=terminal.pending_input.extend,
            on_update=lambda editor, current=pane: self.paint_upper(current, editor),
            on_finish=lambda action, body, current=pane: self.finish_upper(current, action, body),
            after_agent=self.send,
        )
        if self.endpoint and any(
            r["sid"] == session.sid and not r["closed"] and r.get("has_draft")
            for r in self.endpoint.status().get("sessions", [])
        ):
            pane.request_capture.draft.unknown()
        terminal.output_handler = lambda output: self.output(pane, output)
        old = self.panes.get(session.sid)
        if old and old.terminal is not self.base:
            os.close(old.terminal.master)
        self.panes[session.sid] = pane
        return pane

    def send(self, data):
        if self.requested:
            self.after_action.extend(data)
            return
        if self.upper_finish:
            self.upper_after.extend(data)
            return
        if self.menu:
            if self.menu_result:
                self.after_menu.extend(data)
                return
            result = self.menu.feed(data)
            if result:
                self.menu_result = result
                self.after_menu.extend(self.menu.pending.lstrip(b"\n"))
                self.menu.pending = b""
            else:
                self.paint_menu()
        elif self.selected and self.selected.process.poll() is None:
            pane = self.selected
            gate = pane.request_capture
            # Leave cancellation of an active turn and of menu edits to their owners.
            if (
                data == b"\x03" or (data.startswith(b"\x1b") and (decode_key(data) or (None,))[0] == b"\x03")
            ) and gate.empty:
                if pane.session.manifest.get("upper_parent_sid"):
                    pane.observer.scan()
                    if pane.observer.status == "active":
                        gate.feed(data)
                        return
                    self.finish_upper(pane, "agent", "")
                    return
            gate.feed(data)

    def update_panel(self, pane):
        terminal = pane.terminal
        if self.endpoint:
            from runner_panel import panel_lines

            sid = pane.session.manifest.get("upper_parent_sid") or pane.session.sid
            lines = panel_lines(self.store.root, sid)
        else:
            lines = ["直连模式 · 未连接 Runner"]
        if lines != terminal.panel:
            if terminal.command_line is not None and len(lines) != len(terminal.panel):
                terminal.dirty_size = True
            terminal.panel = lines
            terminal.last_draw = 0
        pane.panel_refresh = time.monotonic() + 1

    def show_upper(self):
        if self.upper_owner and not self.upper_shown and self.upper_owner.terminal.boundary.safe:
            self.upper_owner.terminal.write(b"\x1b[?1049h")
            self.upper_shown = True
            self.paint_upper(self.upper_owner, self.upper_owner.request_capture.editor)

    def paint_upper(self, pane, editor):
        terminal = pane.terminal
        if editor.stage == "command":
            if terminal.command_line is None:
                self.update_panel(pane)
            text = editor.text[: editor.cursor] + "▏" + editor.text[editor.cursor :]
            switch = "agent" if terminal.session_info.get("upper") else "upper"
            guide = editor.error or f"{switch} · timer · menu · Esc 返回"
            terminal.command(text + "   " + guide)
            terminal.draw()
            return
        terminal.command(None)
        if self.upper_owner is None:
            self.upper_owner = pane
            self.show_upper()
            return
        if self.upper_owner is not pane or not self.upper_shown or not pane.terminal.boundary.safe:
            return
        terminal = pane.terminal
        rows, error = editor.display()
        header = ["KoKoRo  /  " + pane.session.manifest["name"], editor.instructions, ""]
        if error:
            header.append(error)
        wrapped = []
        for line in rows:
            if not line:
                wrapped.append("")
            while line:
                part = cell_text(line, max(1, terminal.columns - 1))
                if not part:
                    part = "?"
                wrapped.append(part)
                line = line[len(part) :]
        capacity = max(1, terminal.height - len(header))
        cursor_row = next(
            (i for i, line in enumerate(wrapped) if ("▶" if editor.stage == "choose" else "▏") in line), 0
        )
        start = max(0, cursor_row - capacity + 1)
        content = (header + wrapped[start : start + capacity])[: terminal.height]
        parts = [f"\x1b[1;{terminal.height}r\x1b[H\x1b[0m\x1b[J"]
        for row, line in enumerate(content, 1):
            parts.append(f"\x1b[{row};1H{cell_text(line, terminal.columns - 1)}")
        terminal.write("".join(parts).encode("utf-8"))
        terminal.last_draw = 0
        terminal.draw()

    def finish_upper(self, pane, action, body):
        if not pane.terminal.boundary.safe and not self.stopping and pane.process.poll() is None:
            self.upper_finish = (pane, action)
            return False
        target, redraw = None, False
        if action in ("upper", "agent"):
            parent = pane.session.manifest.get("upper_parent_sid")
            if action == "upper" and parent:
                raise ValueError("已在 Upper，Ctrl+C 返回工作会话")
            managed = self.store.get(parent) if parent else self.store.upper_agent(pane.session.sid)
            target = self.panes.get(managed.sid)
            if target is not None and target.process.poll() is None:
                redraw = True
            else:
                if managed.info()["busy"] and not self.endpoint:
                    raise ValueError("Upper Agent is in use by another frontend")
                target = self.open(managed)
        if action in ("detach", "timer") and not self.endpoint:
            raise ValueError("当前为直连模式，请通过 Runner 启动后使用")
        if action == "timer":
            import sqlite3

            from timer_menu import timers

            editor = pane.request_capture.editor
            try:
                editor.extra = timers(pane.session, body)
            except sqlite3.Error as error:
                raise ValueError("规则存储不可用") from error
            editor.stage, editor.text, editor.cursor, editor.error = "timer", "", 0, ""
            self.paint_upper(pane, editor)
            return None
        if action in ("rename", "saved", "detach", "new", "close"):
            self.requested = action
        if action == "save":
            path = save_request(pane.session, body)
            pane.notice = f"备忘已保存 · {path.relative_to(pane.session.root)}"
            pane.notice_until = time.monotonic() + 5
        pane.terminal.command(None)
        self.upper_owner = None
        if self.upper_shown:
            pane.terminal.write(b"\x1b[?1049l" + bytes(pane.menu_output))
            pane.menu_output.clear()
        self.upper_shown = False
        self.refresh(pane, force=True)
        pane.terminal.last_draw = 0
        pane.terminal.draw()
        if target:
            self.focus(target, redraw=redraw)
        return True

    def output(self, pane, output):
        terminal = pane.terminal
        if (self.menu and pane is self.selected) or (self.upper_owner is pane and self.upper_shown):
            # A temporary alternate screen preserves the native main screen.
            # Forward new output into that main screen only at a full frame.
            pane.menu_output.extend(output)
            if terminal.boundary.safe:
                terminal.write(b"\x1b[?1049l" + bytes(pane.menu_output) + b"\x1b[?1049h")
                pane.menu_output.clear()
                if self.menu:
                    self.paint_menu()
                elif self.upper_owner is pane:
                    self.paint_upper(pane, pane.request_capture.editor)
        elif terminal.display_output:
            terminal.write(output)

    def focus(self, pane, redraw=True):
        self.redraw = None
        if self.selected:
            self.selected.terminal.visible = self.selected.terminal.display_output = False
        self.selected = pane
        terminal = pane.terminal
        terminal.visible = True
        terminal.display_output = not redraw
        terminal.resize()
        terminal.last_draw = 0
        terminal.write(f"\x1b[1;{terminal.height}r\x1b[H\x1b[0m\x1b[J".encode())
        if redraw:
            # Change native geometry in two phases so its own renderer
            # invalidates the old viewport; no reconstructed screen is replayed.
            fcntl.ioctl(
                terminal.master,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", terminal.height, max(1, terminal.columns - 1), 0, 0),
            )
            self.redraw = (pane, time.monotonic() + 0.1)
        self.refresh(pane, force=True)

    def refresh(self, pane, force=False):
        now = time.monotonic()
        if force or now - pane.last_scan >= 0.2:
            try:
                pane.observer.scan()
                manifest = pane.session.manifest
                info = {
                    "name": manifest["name"],
                    "upper": bool(manifest.get("upper_parent_sid")),
                    "sid": pane.session.sid,
                    "turns": pane.observer.turns.count,
                    "state": pane.notice if now < pane.notice_until else pane.observer.status,
                    "open": sum(p.process.poll() is None for p in self.panes.values()),
                    "pid": (manifest.get("native_identity") or {}).get("pid"),
                }
                if self.endpoint:
                    if now - self.runner_scan > 0.5:
                        self.runner_state = self.endpoint.status()
                        self.runner_scan = now
                    remote = next(
                        (r for r in self.runner_state.get("sessions", []) if r["sid"] == pane.session.sid), {}
                    )
                    info.update(
                        runner=True,
                        reachable=self.runner_state.get("reachable"),
                        pending=remote.get("pending_events", 0),
                        timer=remote.get("timer"),
                        restarts=remote.get("restarts"),
                    )
                    if remote.get("next_due"):
                        info["next"] = time.strftime("%H:%M:%S", time.localtime(remote["next_due"]))
                if (
                    pane is self.selected
                    and pane.terminal.command_line is not None
                    and now >= pane.panel_refresh
                ):
                    self.update_panel(pane)
                if info != pane.terminal.session_info:
                    pane.terminal.session_info = info
                    pane.terminal.last_draw = 0
                if (
                    pane.needs_transcript_redraw
                    and pane is self.selected
                    and not self.menu
                    and not self.upper_owner
                    and pane.observer.status != "active"
                    and self.redraw is None
                ):
                    pane.terminal.pending_input.extend(b"\x0c")
                    pane.needs_transcript_redraw = False
            except (OSError, ValueError):
                pane.terminal.session_info["state"] = "unknown"
            pane.last_scan = now

    def paint_menu(self):
        terminal = self.selected.terminal
        terminal.display_output = False
        parts = [f"\x1b[1;{terminal.height}r\x1b[H\x1b[0m\x1b[J"]
        for row, line in enumerate(self.menu.lines(terminal.height), 1):
            parts.append(f"\x1b[{row};1H{cell_text(line, terminal.columns - 1)}")
        terminal.write("".join(parts).encode())
        terminal.last_draw = 0
        terminal.draw()

    def close_menu(self):
        self.menu = None
        self.menu_result = None
        terminal = self.selected.terminal
        terminal.write(b"\x1b[?1049l")
        terminal.display_output = True
        self.refresh(self.selected, force=True)
        terminal.last_draw = 0
        terminal.draw()

    def submit_menu(self):
        try:
            if self.menu.kind == "rename":
                if self.menu.value:
                    self.store.rename(self.selected.session.sid, self.menu.value)
                self.close_menu()
            else:
                choice = self.menu.value.strip()
                if choice.isdigit() and 1 <= int(choice) <= len(self.menu.rows):
                    choice = self.menu.rows[int(choice) - 1]["session_id"]
                elif not choice and self.menu.rows:
                    choice = self.menu.rows[self.menu.selected]["session_id"]
                if not choice:
                    self.close_menu()
                    return
                session = self.store.get(choice)
                pane = self.panes.get(session.sid)
                if pane is None or pane.process.poll() is not None:
                    if session.info()["busy"] and not self.endpoint:
                        raise ValueError("Session is in use by another frontend")
                    pane = self.open(session)
                    redraw = False
                else:
                    redraw = True
                self.close_menu()
                self.focus(pane, redraw=redraw)
        except (OSError, ValueError) as error:
            if self.menu:
                self.menu.error = str(error)
                self.paint_menu()
            else:
                raise

    def action(self):
        action, self.requested = self.requested, None
        if self.upper_owner:
            return
        if self.endpoint and action == "detach":
            self.detaching = True
            self.stopping = signal.SIGTERM
            return
        if action == "close" and not self.endpoint:
            self.selected.process.terminate()
            return
        if self.endpoint and action == "close":
            self.endpoint.call("close_session", sid=self.selected.session.sid)
            self.closing = self.selected
            return
        if action == "new":
            if self.menu:
                self.close_menu()
            workspace = Path(self.selected.session.manifest["workspace"])
            pane = self.open(self.store.create(workspace))
            self.menu = None
            self.focus(pane, redraw=False)
        elif action in ("rename", "saved"):
            if not self.menu:
                self.selected.terminal.write(b"\x1b[?1049h")
            self.menu = SessionMenu(
                action, self.selected.session, self.store.list() if action == "saved" else None
            )
            self.paint_menu()

    def finish(self, pane):
        if pane.finalized:
            return
        if self.endpoint:
            pane.terminal.read_output()
            pane.finalized = True
            return
        pane.terminal.read_output()
        self.refresh(pane, force=True)
        manifest = pane.session.manifest
        identifier = manifest.get("last_launch")
        if (
            identifier != pane.before
            and isinstance(identifier, str)
            and re.fullmatch("[a-f0-9]{32}", identifier)
        ):
            record = LaunchRecord(pane.session, pane.session.root / "launches" / identifier)
            path = record.root / "events.jsonl"
            if path.exists():
                for line in path.read_text().splitlines():
                    try:
                        sequence = json.loads(line).get("seq", 0)
                        if isinstance(sequence, int):
                            record.sequence = max(record.sequence, sequence)
                    except (ValueError, AttributeError):
                        continue
            terminal = pane.terminal
            record.event(
                "terminal-stats",
                bytes_received=terminal.received,
                columns=terminal.columns,
                rows=terminal.rows,
                native_rows=terminal.height,
                tty=terminal.tty_name,
                connected=terminal.connected,
                elapsed_seconds=round(time.monotonic() - terminal.started, 3),
                turn_count=pane.observer.turns.count,
                session_name=manifest["name"],
            )
        pane.finalized = True

    def stop(self):
        for pane in self.panes.values():
            if pane.process.poll() is None:
                try:
                    pane.process.send_signal(self.stopping or signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for pane in self.panes.values():
            try:
                pane.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                pane.process.kill()
                pane.process.wait(timeout=2)
            try:
                self.finish(pane)
            except (OSError, ValueError):
                # One unavailable stats log must not interrupt process cleanup.
                pane.finalized = True

    def run(self):
        first = self.open(self.first, self.arguments)
        self.selected, self.base = first, first.terminal
        self.base.visible = self.base.display_output = True
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.previous[sig] = signal.signal(sig, lambda signum, _: setattr(self, "stopping", signum))
        code = 0
        try:
            with self.base:
                while self.panes and not self.stopping:
                    if self.base.dirty_size:
                        self.base.dirty_size = False
                        for pane in self.panes.values():
                            if pane.process.poll() is None:
                                pane.terminal.dirty_size = True
                    for pane in list(self.panes.values()):
                        if pane.process.poll() is None:
                            self.refresh(pane)
                            pane.terminal.pump(
                                0.03 if pane is self.selected else 0,
                                read_input=(
                                    pane is self.selected
                                    and pane is not self.closing
                                    and self.requested is None
                                    and self.redraw is None
                                ),
                            )
                        else:
                            self.finish(pane)
                    if not self.selected.terminal.connected:
                        self.stopping = signal.SIGHUP
                        break
                    if self.redraw and time.monotonic() >= self.redraw[1]:
                        pane, _ = self.redraw
                        pane.terminal.read_output()  # Discard the temporary-width redraw.
                        fcntl.ioctl(
                            pane.terminal.master,
                            termios.TIOCSWINSZ,
                            struct.pack("HHHH", pane.terminal.height, pane.terminal.columns, 0, 0),
                        )
                        pane.terminal.display_output = self.menu is None and self.upper_owner is None
                        if (
                            self.menu is None
                            and self.upper_owner is None
                            and pane.observer.status != "active"
                        ):
                            pane.terminal.pending_input.extend(b"\x0c")
                            pane.needs_transcript_redraw = False
                        elif self.menu is None and self.upper_owner is None:
                            pane.needs_transcript_redraw = True
                        self.redraw = None
                    if self.menu_result and self.selected.terminal.boundary.safe:
                        result, self.menu_result = self.menu_result, None
                        if result == "cancel":
                            self.close_menu()
                        else:
                            self.submit_menu()
                        if self.after_menu:
                            data = bytes(self.after_menu)
                            self.after_menu.clear()
                            self.send(data)
                    if self.requested and self.selected.terminal.boundary.safe:
                        self.action()
                        if self.after_action:
                            pending = bytes(self.after_action)
                            self.after_action.clear()
                            if self.menu:
                                self.send(pending)
                    elif self.parser.pending and self.requested is None:
                        self.parser.feed(flush=time.monotonic() - self.parser.since > 0.08)
                    self.show_upper()
                    if self.upper_finish and self.upper_finish[0].terminal.boundary.safe:
                        pane, action = self.upper_finish
                        self.upper_finish = None
                        if pane.request_capture.editor:
                            pane.request_capture.finish(action)
                        else:
                            self.finish_upper(pane, action, "")
                        pending = bytes(self.upper_after)
                        self.upper_after.clear()
                        if pending:
                            self.send(pending)
                    if self.selected.process.poll() is not None:
                        remaining = [pane for pane in self.panes.values() if pane.process.poll() is None]
                        if not remaining:
                            code = self.selected.process.returncode
                            break
                        if self.menu:
                            self.close_menu()
                        if self.upper_owner:
                            self.upper_owner.request_capture.finish("cancel")
                        self.focus(remaining[0])
                if self.stopping:
                    code = 128 + self.stopping
                if self.menu:
                    self.close_menu()
                if self.upper_owner:
                    self.upper_owner.request_capture.finish("cancel")
                self.stop()
                self.base.rows, self.base.height = self.selected.terminal.rows, self.selected.terminal.height
        finally:
            if any(p.process.poll() is None for p in self.panes.values()):
                self.stop()
            for pane in self.panes.values():
                if pane.terminal is not self.base:
                    os.close(pane.terminal.master)
            for sig, handler in self.previous.items():
                signal.signal(sig, handler)
        return 0 if self.detaching else code
