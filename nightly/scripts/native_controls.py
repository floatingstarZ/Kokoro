"""Native key and paste framing and keyboard-only session menus."""

import codecs
import re
import time

from input_protocol import string_frame_size

CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")


class TerminalInput:
    def __init__(self, send, paste=None):
        self.send = send
        self.paste = paste
        self.pending = b""
        self.pasting = False
        self.since = time.monotonic()

    def feed(self, data=b"", flush=False):
        self.pending += data
        if data:
            self.since = time.monotonic()
        while self.pending:
            if self.pasting:
                end = self.pending.find(b"\x1b[201~")
                if end < 0:
                    if len(self.pending) > 6:
                        self.send(self.pending[:-6])
                        self.pending = self.pending[-6:]
                    return
                self.send(self.pending[:end])
                if self.paste:
                    self.paste(False)
                else:
                    self.send(b"\x1b[201~")
                self.pending = self.pending[end + 6 :]
                self.pasting = False
                continue
            if self.pending.startswith(b"\x1b[200~"):
                if self.paste:
                    self.paste(True)
                else:
                    self.send(b"\x1b[200~")
                self.pending = self.pending[6:]
                self.pasting = True
                continue
            string_size = string_frame_size(self.pending)
            if string_size is not None:
                if not string_size and not flush:
                    return
                size = string_size or len(self.pending)
                self.send(self.pending[:size])
                self.pending = self.pending[size:]
                continue
            if not flush and b"\x1b[200~".startswith(self.pending):
                return
            if self.pending.startswith(b"\x1b["):
                match = CSI.match(self.pending)
                if not match and not flush:
                    return
                size = match.end() if match else len(self.pending)
            elif self.pending.startswith((b"\x1b\r", b"\x1b\n")):
                size = 2
            elif self.pending.startswith(b"\x1bO"):
                if len(self.pending) < 3 and not flush:
                    return
                size = min(3, len(self.pending))
            elif self.pending.startswith(b"\x1b"):
                size = 1
            else:
                size = self.pending.find(b"\x1b")
                if size < 0:
                    size = len(self.pending)
            self.send(self.pending[:size])
            self.pending = self.pending[size:]


class SessionMenu:
    def __init__(self, kind, session, rows=None):
        self.kind, self.session = kind, session
        from session_presentation import session_tree

        tree = session_tree(rows or [])
        self.rows = [row for row, _, _ in tree]
        self.headings = [heading for _, heading, _ in tree]
        self.selected = 0
        self.value = self.error = ""
        self.pending = b""
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.pasting = False

    def feed(self, data):
        from input_protocol import TERMINAL_REPLY, decode_key

        if not self.pasting:
            if TERMINAL_REPLY.fullmatch(data):
                return None
            decoded = decode_key(data)
            if decoded:
                data = decoded[0]
        self.pending += data
        while self.pending:
            if self.pending.startswith((b"\x1b[200~", b"\x1b[201~")):
                self.pasting = self.pending.startswith(b"\x1b[200~")
                self.pending = self.pending[6:]
                continue
            if self.pending.startswith((b"\x1b[A", b"\x1b[B", b"\x1bOA", b"\x1bOB")) and not self.pasting:
                if self.rows:
                    self.selected = (self.selected + (-1 if self.pending[2:3] == b"A" else 1)) % len(
                        self.rows
                    )
                self.pending = self.pending[3:]
                continue
            if not self.pasting and self.pending.startswith((b"\x1b[", b"\x1bO")):
                match = CSI.match(self.pending)
                size = match.end() if match else 3 if self.pending.startswith(b"\x1bO") else 0
                if not size or len(self.pending) < size:
                    return None
                self.pending = self.pending[size:]
                continue
            char, self.pending = self.pending[:1], self.pending[1:]
            if not self.pasting:
                if char in (b"\x1b", b"\x03"):
                    return "cancel"
                if char in (b"\r", b"\n"):
                    return "submit"
                if char in (b"\x7f", b"\x08"):
                    self.value = self.value[:-1]
                    continue
                if char in (b"\x15", b"\x01"):
                    self.value = ""
                    continue
            self.value += "".join(c for c in self.decoder.decode(char) if c.isprintable())
        return None

    def lines(self, height=1000000):
        if self.kind == "rename":
            title = f"重命名 · {self.session.manifest['name']}"
            lines = [title, "新名称  ·  Enter 保存  ·  Esc 取消", "", "> " + self.value]
        else:
            lines = ["会话列表  ·  ↑ ↓ 或输入序号 / 名称 / SID  ·  Enter 切换  ·  Esc 取消", ""]
            capacity = max(1, height - 6)
            start = max(0, min(self.selected - capacity // 2, len(self.rows) - capacity))
            for index in range(start, min(len(self.rows), start + capacity)):
                row = self.rows[index]
                marker = ">" if index == self.selected else " "
                lines.append(
                    f"{marker} {self.headings[index]}{index + 1}. {row['name']} [{row['session_id'][:8]}] {row.get('turn_status', 'unknown')}"
                )
            lines += ["", "> " + self.value]
        if self.error:
            lines += ["", self.error]
        return lines[:height]
