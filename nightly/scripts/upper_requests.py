"""Keep KoKoRo commands separate from native input."""

import codecs
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from input_protocol import EDIT_KEYS, ENTER_KEYS, TERMINAL_REPLY, InputDraft, decode_key

PASTE_START, PASTE_END = b"\x1b[200~", b"\x1b[201~"
CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")


def save_request(session, text):
    """Publish one complete, private Markdown file under the managed SID."""
    if session is None:
        raise ValueError("Upper requests require a managed session")
    body = text[1:] if text.startswith(" ") else text
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    if not body.strip():
        raise ValueError("Upper request is empty")
    folder = Path(session.root) / "upper"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    target = folder / f"{stamp}-{uuid.uuid4().hex[:8]}.md"
    descriptor, temporary = tempfile.mkstemp(prefix=".request-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(body + ("" if body.endswith("\n") else "\n"))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, target)
        try:
            directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            target.unlink()
            raise
    finally:
        os.unlink(temporary)
    return target


# One registry drives rendering, keyboard navigation and typed actions.
ACTIONS = {
    "agent": "打开 Upper Agent / 返回工作会话",
    "saved": "切换或恢复会话",
    "new": "新建工作会话",
    "rename": "重命名",
    "timer": "定时消息与回执",
    "note": "保存 Markdown 备忘",
    "detach": "断开前端，后台继续",
    "close": "关闭当前会话…",
}


class UpperEditor:
    """Edit local commands, notes and timer rules without sending them to the PTY."""

    def __init__(self, update):
        self.update = update
        self.text, self.cursor, self.error = "", 0, ""
        self.pending = b""
        self.submitted_cr = False
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.stage = "command"
        self.selected = 0
        self.extra = []

    @property
    def instructions(self):
        if self.stage == "choose":
            return "↑ ↓ 选择，或输入命令  ·  Enter 打开  ·  Esc 取消"
        if self.stage == "timer":
            return "Enter 保存或刷新  ·  Esc 返回终端"
        if self.stage == "confirm":
            return "确认关闭当前会话？输入 yes 并按 Enter，Esc 取消"
        return "Enter / Ctrl+S 保存  ·  Esc 取消  ·  支持粘贴多行文本"

    def insert(self, value):
        value = "".join(c for c in value if c.isprintable() or c in "\n\r\t")
        self.text = self.text[: self.cursor] + value + self.text[self.cursor :]
        self.cursor += len(value)

    def feed(self, data, pasted=False):
        if pasted:
            self.insert(self.decoder.decode(data))
            self.error = ""
            self.update(self)
            return None
        decoded = decode_key(data)
        if decoded:
            data = decoded[0]
        self.pending += data
        while self.pending:
            extended_enter = next((key for key in ENTER_KEYS if self.pending.startswith(key)), None)
            if extended_enter:
                self.submitted_cr = False
                self.pending = self.pending[len(extended_enter) :]
                action = self.submit()
                if action:
                    return action
                continue
            if self.pending[:1] in (b"\r", b"\n", b"\x13"):
                submit_key = self.pending[:1]
                self.submitted_cr = submit_key == b"\r"
                self.pending = self.pending[1:]
                action = self.submit(markdown=submit_key == b"\x13")
                if action:
                    return action
                continue
            if self.pending[:1] == b"\x03" or self.pending == b"\x1b":
                self.pending = self.pending[1:]
                return "cancel"
            token = next((key for key in EDIT_KEYS if self.pending.startswith(key)), None)
            if token:
                self.pending = self.pending[len(token) :]
                key = EDIT_KEYS[token]
                if self.stage == "choose" and key in ("up", "down"):
                    self.selected = (self.selected + (1 if key == "down" else -1)) % len(ACTIONS)
                else:
                    self.key(key)
                continue
            if self.pending.startswith(b"\x1b["):
                match = CSI.match(self.pending)
                if not match:
                    break
                self.pending = self.pending[match.end() :]
                continue
            if self.pending.startswith(b"\x1bO"):
                if len(self.pending) < 3:
                    break
                self.pending = self.pending[3:]
                continue
            byte, self.pending = self.pending[:1], self.pending[1:]
            if byte != b"\x1b":
                self.insert(self.decoder.decode(byte))
        self.error = ""
        self.update(self)
        return None

    def submit(self, markdown=False):
        if self.stage == "command":
            command = self.text.strip().lower()
            self.text, self.cursor = "", 0
            self.error = ""
            if not command:
                return "cancel"
            if command == "menu":
                self.stage = "choose"
                self.update(self)
                return None
            if command == "upper":
                return "upper"
            if command not in ACTIONS:
                self.error = "未知命令，输入 menu 查看全部命令"
                self.update(self)
                return None
            self.stage = "choose"
            self.text = command
        if self.stage == "choose":
            if markdown:
                self.stage = "edit"
                return "save"
            command = self.text.strip() or list(ACTIONS)[self.selected]
            if command not in ACTIONS:
                self.text, self.cursor = "", 0
                self.error = "命令不存在，请从列表选择"
                self.update(self)
                return None
            self.text, self.cursor = "", 0
            if command == "close":
                self.stage = "confirm"
            elif command == "note":
                self.stage = "edit"
            else:
                return command
            self.update(self)
            return None
        if self.stage == "confirm":
            return "close" if self.text.strip() == "yes" else "cancel"
        if self.stage == "timer":
            return "timer"
        return "save"

    def key(self, key):
        start = self.text.rfind("\n", 0, self.cursor) + 1
        end = self.text.find("\n", self.cursor)
        end = len(self.text) if end < 0 else end
        if key == "left":
            self.cursor = max(0, self.cursor - 1)
        elif key == "right":
            self.cursor = min(len(self.text), self.cursor + 1)
        elif key in ("home", "end"):
            self.cursor = start if key == "home" else end
        elif key == "backspace" and self.cursor:
            self.text = self.text[: self.cursor - 1] + self.text[self.cursor :]
            self.cursor -= 1
        elif key == "delete":
            self.text = self.text[: self.cursor] + self.text[self.cursor + 1 :]
        elif key == "clear":
            self.text, self.cursor = "", 0
            self.decoder.reset()
        elif key == "kill":
            self.text = self.text[: self.cursor] + self.text[end:]
        elif key == "word":
            before = self.text[: self.cursor]
            cut = len(before.rstrip())
            while cut and not before[cut - 1].isspace():
                cut -= 1
            self.text = self.text[:cut] + self.text[self.cursor :]
            self.cursor = cut
        elif key == "newline":
            self.insert("\n")
        elif key == "up" and start:
            previous_start = self.text.rfind("\n", 0, start - 1) + 1
            self.cursor = min(previous_start + self.cursor - start, start - 1)
        elif key == "down" and end < len(self.text):
            next_end = self.text.find("\n", end + 1)
            next_end = len(self.text) if next_end < 0 else next_end
            self.cursor = min(end + 1 + self.cursor - start, next_end)

    def display(self):
        value = self.text[: self.cursor] + "▏" + self.text[self.cursor :]
        rows = value.replace("\r", "").split("\n")
        content = ["> " + rows[0], *["  " + row for row in rows[1:]]]
        if self.stage == "choose":
            choices = [f"{action:<9}  {label}" for action, label in ACTIONS.items()]
            content = (
                [("▶ " if index == self.selected else "  ") + value for index, value in enumerate(choices)]
                + [""]
                + content
            )
        if self.stage == "timer":
            content = self.extra + [""] + content
        return content, self.error


class RequestInterceptor:
    """Only an unmodified right arrow at an empty prompt starts a local command."""

    def __init__(self, forward, on_update, on_finish, *, after_agent):
        self.forward = forward
        self.on_update, self.on_finish = on_update, on_finish
        self.after_agent = after_agent
        self.editor = None
        self.pasting = self.paste_markers = self.skip_lf = False
        self.awaiting_finish = False
        self.after_finish = bytearray()
        self.draft = InputDraft()

    @property
    def empty(self):
        return self.draft.empty and not self.pasting and self.editor is None

    def begin_paste(self, markers=True):
        self.pasting, self.paste_markers = True, markers
        if not self.editor:
            self.draft.unknown()
            if markers:
                self.forward(PASTE_START)

    def end_paste(self):
        if self.paste_markers and not self.editor:
            self.forward(PASTE_END)
        self.pasting = False

    def feed(self, data):
        if self.pasting:
            if self.editor:
                self.feed_capture(data, pasted=True)
            else:
                self.forward(data)
            return
        if self.editor and TERMINAL_REPLY.fullmatch(data):
            self.forward(data)
            return
        if self.skip_lf and data:
            self.skip_lf = False
            data = data.removeprefix(b"\n")
        if self.editor:
            self.feed_capture(data)
            return
        if not data:
            return
        if self.draft.observe(data) == "right" and self.empty:
            self.editor = UpperEditor(self.on_update)
            self.on_update(self.editor)
            return
        self.forward(data)

    def feed_capture(self, data=b"", pasted=False):
        if self.editor is None:
            return
        if self.awaiting_finish:
            self.after_finish.extend(data)
            return
        editor = self.editor
        action = editor.feed(data, pasted=pasted)
        if action:
            self.skip_lf = editor.submitted_cr
            remainder, editor.pending = editor.pending, b""
            succeeded = self.finish(action)
            if remainder:
                if succeeded and action in ("agent", "upper") and self.after_agent:
                    self.handoff_input(remainder)
                else:
                    self.feed(remainder)

    def handoff_input(self, data):
        if self.skip_lf and data:
            if data.startswith(b"\n"):
                data = data[1:]
            self.skip_lf = False
        if data:
            self.after_agent(data)

    def finish(self, action):
        if self.editor is None:
            return False
        try:
            succeeded = self.on_finish(action, self.editor.text)
        except (OSError, ValueError) as error:
            self.awaiting_finish = False
            self.editor.error = str(error)
            self.on_update(self.editor)
            return False
        if succeeded:
            self.editor = None
            self.awaiting_finish = False
            pending = bytes(self.after_finish)
            self.after_finish.clear()
            if pending:
                if action in ("agent", "upper") and self.after_agent:
                    self.handoff_input(pending)
                else:
                    self.feed(pending)
            return True
        if succeeded is None:
            return False
        self.awaiting_finish = True
        return False
