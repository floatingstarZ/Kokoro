"""Frame terminal replies without confusing them with native draft editing."""

import re

STRING_STARTS = (b"\x1b]", b"\x1bP", b"\x1b_", b"\x1b^")
TERMINAL_REPLY = re.compile(
    rb"\x1b\[(?:\??\d+;\d+R|[>?=]?[\d;]*c|\d+n|[IO]|\?[\d;]*u|\?[\d;]+\$y|[\d;]+t|>[\d;]+m)"
    rb"|\x1b[\]P_^].*(?:\x07|\x1b\\)",
    re.DOTALL,
)
ENTER_KEYS = (b"\x1bOM", b"\x1b[13u", b"\x1b[13;1u", b"\x1b[13;1:1u")
KITTY_KEY = re.compile(rb"\x1b\[(\d+)(?::(\d*)(?::\d*)?)?(?:;(\d+)(?::(\d+))?)?(?:;([\d:]+))?u")
MODIFY_KEY = re.compile(rb"\x1b\[27;(\d+);(\d+)~")
LEGACY_RELEASE = re.compile(rb"\x1b\[\d*;(\d+):3[ABCDHFPQRS~]")


EDIT_KEYS = {
    b"\x1b[A": "up",
    b"\x1bOA": "up",
    b"\x1b[B": "down",
    b"\x1bOB": "down",
    b"\x1b[C": "right",
    b"\x1bOC": "right",
    b"\x1b[1;1C": "right",
    b"\x1b[1;1:1C": "right",
    b"\x1b[D": "left",
    b"\x1bOD": "left",
    b"\x1b[H": "home",
    b"\x1bOH": "home",
    b"\x1b[1~": "home",
    b"\x01": "home",
    b"\x1b[F": "end",
    b"\x1bOF": "end",
    b"\x1b[4~": "end",
    b"\x05": "end",
    b"\x1b[3~": "delete",
    b"\x7f": "backspace",
    b"\x08": "backspace",
    b"\x15": "clear",
    b"\x0b": "kill",
    b"\x17": "word",
    b"\x1b[13;2u": "newline",
    b"\x1b\r": "newline",
    b"\x1b\n": "newline",
}


def decode_key(data):
    """Return logical key bytes plus modifiers/event, preserving raw elsewhere."""
    kitty, modified = KITTY_KEY.fullmatch(data), MODIFY_KEY.fullmatch(data)
    released = LEGACY_RELEASE.fullmatch(data)
    if released:
        return b"", int(released[1]) - 1, 3
    if kitty:
        code, modifiers, event = int(kitty[1]), int(kitty[3] or b"1") - 1, int(kitty[4] or b"1")
        if modifiers & 1 and kitty[2]:
            code = int(kitty[2])
        associated = kitty[5]
    elif modified:
        code, modifiers, event = int(modified[2]), int(modified[1]) - 1, 1
        associated = None
    else:
        return None
    if event == 3:
        return b"", modifiers, event
    if 57441 <= code <= 57454:
        # Kitty modifier-only events do not insert a character into the draft.
        return b"", modifiers, event
    keys = {
        57352: b"\x1b[A",
        57353: b"\x1b[B",
        57350: b"\x1b[D",
        57351: b"\x1b[C",
        57356: b"\x1b[H",
        57357: b"\x1b[F",
        57349: b"\x1b[3~",
        127: b"\x7f",
    }
    if code in keys:
        logical = keys[code]
    elif code == 13 and modifiers & 1:
        logical = b"\x1b\r"
    elif associated and not modifiers & 6:
        try:
            logical = "".join(chr(int(value)) for value in associated.split(b":")).encode("utf-8")
        except (ValueError, OverflowError):
            return None
    elif 0 <= code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF:
        if modifiers & 4 and 64 <= code <= 127:
            logical = bytes([code & 31])
        else:
            logical = chr(code).encode("utf-8")
    else:
        return None
    if modifiers & 2 and logical != b"\x1b\r":
        logical = b"\x1b" + logical
    return logical, modifiers, event


def string_frame_size(data):
    """Return None for keys, 0 for incomplete strings, or the complete size."""
    if not data.startswith(STRING_STARTS):
        return None
    ends = [index + len(marker) for marker in (b"\x07", b"\x1b\\") if (index := data.find(marker, 2)) >= 0]
    return min(ends) if ends else 0


class InputDraft:
    """Count characters on each side of the cursor, never store the prompt."""

    def __init__(self):
        self.left = self.right = 0
        self.awaiting = False

    @property
    def empty(self):
        return self.left == self.right == 0

    def unknown(self):
        # History, paste, attachments and multiline edits belong to Codex.
        self.left = None

    def observe(self, data):
        """Apply one input frame and report an unmodified navigation key."""
        if not data.startswith(b"\x1b"):
            for match in re.finditer(rb"[ -~\x80-\xff]+|.", data, re.S):
                self.edit(match[0])
            return
        if TERMINAL_REPLY.fullmatch(data):
            return
        decoded = decode_key(data)
        key, modifiers, event = decoded or (data, 0, 1)
        self.edit(b"\r" if data in ENTER_KEYS else key)
        if not modifiers and event == 1:
            return EDIT_KEYS.get(key)

    def edit(self, data):
        if data in (b"\x03", b"\r"):
            self.awaiting = data == b"\r" and (self.awaiting or self.left != 0 or self.right != 0)
            self.left = self.right = 0
            return
        if self.left is None or data in (b"", b"\x0c", b"\x1b"):
            return
        key = EDIT_KEYS.get(data)
        if key in ("left", "right"):
            delta = min(self.right, 1) if key == "right" else -min(self.left, 1)
            self.left += delta
            self.right -= delta
        elif key == "home":
            self.left, self.right = 0, self.left + self.right
        elif key == "end":
            self.left, self.right = self.left + self.right, 0
        elif key in ("clear", "backspace"):
            self.left = 0 if key == "clear" else max(0, self.left - 1)
        elif key in ("kill", "delete"):
            self.right = 0 if key == "kill" else max(0, self.right - 1)
        elif re.fullmatch(rb"[ -~\x80-\xff]+", data):
            # Count UTF-8 leading bytes even when reads split a character.
            self.left += len(data) if data.isascii() else len(re.sub(rb"[\x80-\xbf]", b"", data))
        else:
            self.unknown()
