"""Lifetime of one Runner-owned Codex PTY."""

from __future__ import annotations

import errno
import fcntl
import os
import pty
import signal
import struct
import subprocess
import termios
import time
from pathlib import Path

from platform_support import process_tree, same_process


class PTYSession:
    def __init__(self, workspace: Path, command: list[str], number: int = 1, managed=None):
        self.workspace, self.command = workspace, command
        self.managed = managed
        self.number = number
        self.started = time.monotonic()
        self.master = self.pid = -1
        self.rows, self.width = 24, 80
        self.to_child = bytearray()
        self.loop = None
        self.exiting = False
        self.exit_started = None
        self.exit_reason = "child-exit"
        self.status = 0
        self.reaped = False
        self.closed = False
        self.bytes_received = 0
        self.output_batches = 0
        self.change = lambda: None
        self.observe_output = lambda data: None
        self.finished = lambda: None

    def start(self, width, rows):
        # No Python after fork in this multithreaded process. native_launch
        # takes control of the slave after exec and before it spawns Codex.
        self.width, self.rows = width, rows
        master, slave = pty.openpty()
        env = dict(
            os.environ,
            KOKORO_CTTY=str(os.getpid()),
            TERM="xterm-256color",
            KOKORO_MANAGED_SESSION=self.managed.sid,
        )
        for key in ("COLUMNS", "LINES", "NO_COLOR"):
            env.pop(key, None)
        try:
            termios.tcsetwinsize(slave, (rows, width))
            self.process = subprocess.Popen(
                self.command,
                cwd=self.workspace,
                env=env,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                close_fds=True,
                start_new_session=True,
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self.master, self.pid = master, self.process.pid
        os.set_blocking(self.master, False)
        self.resize(width, rows)

    def attach(self, loop):
        self.loop = loop
        loop.add_reader(self.master, self.read_ready)
        if self.to_child:
            loop.add_writer(self.master, self.write_ready)

    def send(self, data):
        if self.closed or self.exiting or not data:
            return
        self.to_child.extend(data)
        if self.loop:
            self.loop.add_writer(self.master, self.write_ready)

    def write_ready(self):
        if not self.to_child:
            self.loop.remove_writer(self.master)
            return
        try:
            count = os.write(self.master, self.to_child)
        except BlockingIOError:
            return
        except OSError as exc:
            if exc.errno != errno.EIO:
                raise
            self.loop.remove_writer(self.master)
            return
        del self.to_child[:count]
        if not self.to_child:
            self.loop.remove_writer(self.master)

    def read_ready(self):
        # Drain a bounded batch: output cannot monopolize keyboard/shutdown work.
        received = False
        for _ in range(4):
            try:
                data = os.read(self.master, 65536)
            except BlockingIOError:
                break
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                data = b""
            if not data:
                self.loop.remove_reader(self.master)
                break
            self.observe_output(data)
            self.bytes_received += len(data)
            self.output_batches += 1
            received = True
        if received:
            self.change()

    def poll(self):
        if self.exiting or self.reaped:
            return
        status = self.process.poll()
        if status is not None:
            self.reaped = True
            self.status = status
            self.request_exit("child-exit")

    def resize(self, width, rows):
        width, rows = max(1, width), max(1, rows)
        self.width, self.rows = width, rows
        if self.master >= 0:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, width, 0, 0))

    def request_exit(self, reason):
        if self.exiting:
            return
        self.exiting = True
        self.exit_started = time.monotonic()
        self.exit_reason = reason
        if reason in ("ctrl-c", "SIGINT"):
            self.status = 130
        elif reason.startswith("SIG"):
            self.status = 128 + int(getattr(signal, reason))
        self.finished()

    def stop_child(self):
        if self.pid <= 0 or self.reaped:
            return
        # Scope cleanup to this PTY's process tree; the wrapper owns other
        # Codex PTYs too, and closing one session must not kill its siblings.
        identities = process_tree(self.pid)
        # Give the managed supervisor time to finish its launch record and
        # release locks before falling back to terminating remaining tools.
        if self.pid in identities and same_process(self.pid, identities[self.pid]):
            try:
                os.kill(self.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            until = time.monotonic() + (2.5 if self.managed else 0.25)
            while time.monotonic() < until and same_process(self.pid, identities[self.pid]):
                time.sleep(0.01)
            if same_process(self.pid, identities[self.pid]):
                identities.update(process_tree(self.pid))
        # Signal only verified descendants, never a process group containing others.
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for pid, start in identities.items():
                if same_process(pid, start):
                    try:
                        os.kill(pid, sig)
                    except ProcessLookupError:
                        pass
            if sig == signal.SIGTERM:
                until = time.monotonic() + 0.25
                while time.monotonic() < until and any(
                    same_process(pid, start) for pid, start in identities.items()
                ):
                    time.sleep(0.01)
        try:
            self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=2)
        self.reaped = True

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.loop and not self.loop.is_closed() and self.master >= 0:
            self.loop.remove_reader(self.master)
            self.loop.remove_writer(self.master)
        if self.master >= 0:
            os.close(self.master)
            self.master = -1
        self.stop_child()
