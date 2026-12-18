"""Native PTY relay with a resizable status area; no screen reconstruction."""

import codecs
import errno
import fcntl
import os
import pty
import select
import signal
import struct
import termios
import time
import tty
import unicodedata

# End a partial control string before restoring the shell's input protocols.
# termios alone does not disable Kitty / modifyOtherKeys reporting.
SHELL_PROTOCOL_RESET = (
    b"\x18\x1b\\\x1b[?2026l\x1b[>4;0m\x1b[<u\x1b[=0u"
    b"\x1b[?2004l\x1b[?1000l\x1b[?1002l\x1b[?1003l"
    b"\x1b[?1006l\x1b[?1004l\x1b[?1l\x1b>"
    b"\x1b[?1049l\x1b[?25h\x1b[0m\x1b[r"
)


def restore_shell_terminal(original, input_fd=0, output_fd=1):
    try:
        data = SHELL_PROTOCOL_RESET
        while data:
            try:
                count = os.write(output_fd, data)
                if count <= 0:
                    break
                data = data[count:]
            except InterruptedError:
                continue
    except OSError:
        pass  # The terminal may already be disconnected.
    finally:
        try:
            # Discard queued application key releases before returning to shell.
            termios.tcsetattr(input_fd, termios.TCSAFLUSH, original)
        except (OSError, termios.error):
            pass


def cell_text(text, width):
    result, cells = [], 0
    for char in str(text):
        char = char if char.isprintable() else " "
        size = (
            0
            if unicodedata.category(char).startswith("M")
            else 2
            if unicodedata.east_asian_width(char) in "WF"
            else 1
        )
        if cells + size > width:
            break
        result.append(char)
        cells += size
    return "".join(result)


class OutputBoundary:
    """Frame controls for safe status updates; only remap the scroll region."""

    def __init__(self, height):
        self.height = height
        self.pending = bytearray()
        self.string = False
        self.string_escape = False
        self.synchronized = False
        self.saved = False
        self.bracketed_paste = False
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")

    @property
    def safe(self):
        return not (
            self.pending or self.string or self.synchronized or self.saved or self.decoder.getstate()[0]
        )

    def feed(self, data):
        self.decoder.decode(data)
        result = bytearray()
        for char in data:
            if self.string:
                result.append(char)
                if char == 7 or (self.string_escape and char == 92):
                    self.string = False
                self.string_escape = char == 27
                continue
            if not self.pending:
                if char == 27:
                    self.pending.append(char)
                else:
                    result.append(char)
                continue
            self.pending.append(char)
            if len(self.pending) == 2:
                if char in (91,):  # CSI
                    continue
                if char in (93, 80, 95, 94):  # OSC, DCS, APC, PM
                    self.string, self.string_escape = True, False
                elif char in (40, 41, 42, 43, 35, 37):  # ESC intermediates
                    continue
                elif char in (55, 56):  # native save / restore cursor
                    self.saved = char == 55
            elif self.pending[1] == 91:
                if not 64 <= char <= 126 and len(self.pending) < 512:
                    continue
                sequence = bytes(self.pending)
                if sequence == b"\x1b[?2026h":
                    self.synchronized = True
                elif sequence == b"\x1b[?2026l":
                    self.synchronized = False
                elif sequence == b"\x1b[?2004h":
                    self.bracketed_paste = True
                elif sequence == b"\x1b[?2004l":
                    self.bracketed_paste = False
                elif sequence in (b"\x1b[s", b"\x1b[u"):
                    self.saved = sequence == b"\x1b[s"
                elif char == 114:  # DECSTBM: confine native scrolling above footer.
                    params = sequence[2:-1].split(b";")
                    if len(params) <= 2 and all(not part or part.isdigit() for part in params):
                        top = int(params[0] or b"1")
                        bottom = (
                            int(params[1] or str(self.height).encode()) if len(params) == 2 else self.height
                        )
                        top, bottom = max(1, top), min(self.height, bottom)
                        if top < bottom:
                            self.pending[:] = f"\x1b[{top};{bottom}r".encode()
            result.extend(self.pending)
            self.pending.clear()
        return bytes(result)


class NativeTerminal:
    def __init__(self, workspace):
        self.workspace = workspace
        self.master, self.slave = pty.openpty()
        os.set_blocking(self.master, False)
        self.original = termios.tcgetattr(0)
        self.started = time.monotonic()
        self.process = None
        self.visible = self.display_output = True
        self.input_handler = None
        self.input_ready = None
        self.output_handler = None
        self.session_info = {"name": "-", "sid": "", "turns": 0, "state": "idle", "open": 1}
        self.received = 0
        self.connected = True
        self.pending_input = bytearray()
        self.dirty_size = True
        self.last_draw = 0
        self.command_line = None
        self.panel = []
        self.rows = self.columns = 0
        self.boundary = OutputBoundary(24)
        self.tty_name = os.ttyname(0).removeprefix("/dev/")

    def write(self, data):
        while data and self.connected:
            try:
                count = os.write(1, data)
                data = data[count:]
            except InterruptedError:
                continue
            except OSError:
                self.connected = False

    def resize(self, initial=False):
        if not self.boundary.safe:
            return
        size = os.get_terminal_size(1)
        self.columns, self.rows = size.columns, size.lines
        previous_height = getattr(self, "height", self.rows)
        self.footer_rows = int(self.rows >= 3)
        if self.command_line is not None:
            self.footer_rows += min(1 + len(self.panel), max(0, self.rows - 7))
        self.height = max(1, self.rows - self.footer_rows)
        self.boundary.height = self.height
        target = self.slave if self.slave >= 0 else self.master
        fcntl.ioctl(target, termios.TIOCSWINSZ, struct.pack("HHHH", self.height, self.columns, 0, 0))
        if self.rows > 2 and self.visible:
            if initial:
                # A shell usually launches us on the last physical row. Move
                # its text into scrollback and start inside the native region.
                self.write(
                    ("\r\n" * (self.footer_rows + 1) + f"\x1b[1;{self.height}r\x1b[{self.height};1H").encode()
                )
            else:
                clear = "".join(
                    f"\x1b[{row};1H\x1b[0m\x1b[K" for row in range(previous_height + 1, self.height + 1)
                )
                self.write(f"\x1b7{clear}\x1b[1;{self.height}r\x1b8".encode())
        self.dirty_size = False
        self.last_draw = 0

    def __enter__(self):
        self.previous_resize = signal.signal(signal.SIGWINCH, lambda *_: setattr(self, "dirty_size", True))
        try:
            tty.setraw(0)
            self.resize(initial=True)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def attach(self, process):
        self.process = process
        os.close(self.slave)
        self.slave = -1

    def status(self):
        info = self.session_info
        mode = (
            "直连 · 无后台投递"
            if not info.get("runner")
            else ("已连接" if info.get("reachable") else "连接中断")
        )
        name = cell_text(info["name"], min(28, max(6, self.columns // 4)))
        pieces = [name, info["state"], mode]
        if info.get("upper"):
            pieces.append("Ctrl+C 返回")
        if info.get("restarts"):
            pieces.append(f"已恢复 {info['restarts']} 次")
        if info.get("timer"):
            pieces.append(info["timer"])
        if info.get("pending"):
            pieces.append(f"待发 {info['pending']}")
        if info.get("next"):
            pieces.append(f"下次 {info['next']}")
        return "  ·  ".join(pieces)

    def command(self, line):
        if self.command_line == line:
            return
        resize = (self.command_line is None) != (line is None)
        self.command_line = line
        self.last_draw = 0
        if resize:
            self.dirty_size = True
            self.resize()

    def draw(self):
        now = time.monotonic()
        if not self.footer_rows or not self.visible or not self.boundary.safe or now - self.last_draw < 1:
            return
        width = max(0, self.columns - 1)
        parts = ["\x1b7"]
        lines = self.panel
        if self.footer_rows > len(lines) + 1:
            lines = [self.status(), *lines]
        elif self.footer_rows > 1 and len(lines) > self.footer_rows - 1:
            lines = [line for line in lines if not line.startswith("  ")] + [
                line for line in lines if line.startswith("  ")
            ]
        for index in range(self.footer_rows - 1):
            line = lines[index] if index < len(lines) else ""
            style = "0;2" if line.startswith("  ") else "0;36"
            parts.append(f"\x1b[{self.height + 1 + index};1H\x1b[{style}m{cell_text(line, width)}\x1b[K")
        if self.command_line is not None:
            hint = "命令 › "
            summary = self.command_line
        else:
            hint = "→ 命令"
            summary = "  " + self.status()
        label = cell_text(hint, width)
        content = cell_text(hint + summary, width)[len(label) :]
        parts.append(f"\x1b[{self.rows};1H\x1b[0;1;36m{label}\x1b[0m{content}\x1b[K\x1b[0m\x1b8")
        self.write("".join(parts).encode())
        self.last_draw = now

    def read_output(self):
        for _ in range(8):
            try:
                data = os.read(self.master, 65536)
            except BlockingIOError:
                break
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
            if not data:
                break
            self.received += len(data)
            output = self.boundary.feed(data)
            if self.visible:
                if self.output_handler:
                    self.output_handler(output)
                elif self.display_output:
                    self.write(output)

    def pump(self, timeout=0.05, read_input=True):
        if not self.connected:
            return
        if self.dirty_size:
            self.resize()
        try:
            input_ready = self.input_ready is None or self.input_ready()
            ready, writable, _ = select.select(
                ([0] if read_input else []) + [self.master],
                [self.master] if self.pending_input and input_ready else [],
                [],
                timeout,
            )
            if 0 in ready:
                data = os.read(0, 65536)
                if not data:
                    self.connected = False
                    return
                if self.input_handler:
                    self.input_handler(data)
                else:
                    self.pending_input.extend(data)
            if self.master in ready:
                self.read_output()
            if input_ready and (writable or self.pending_input):
                try:
                    count = os.write(self.master, self.pending_input)
                    del self.pending_input[:count]
                except BlockingIOError:
                    pass
            self.draw()
        except (OSError, ValueError):
            self.connected = False

    def __exit__(self, *_):
        try:
            if self.connected:
                self.read_output()
                clear = "".join(
                    f"\x1b[{row};1H\x1b[0m\x1b[K" for row in range(self.height + 1, self.rows + 1)
                )
                self.write(("\x1b7\x1b[r" + clear + "\x1b8").encode())
        finally:
            try:
                signal.signal(signal.SIGWINCH, self.previous_resize)
                for descriptor in (self.master, self.slave):
                    if descriptor >= 0:
                        try:
                            os.close(descriptor)
                        except OSError:
                            pass
                self.master = self.slave = -1
            finally:
                restore_shell_terminal(self.original)
