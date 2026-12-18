"""Read a fixed conversation snapshot without opening or taking over a terminal."""

import asyncio
import re
import time
from bisect import bisect_left, bisect_right
from http.client import HTTPException

from rich.cells import chop_cells
from rich.text import Text
from textual.binding import Binding
from textual.geometry import Size
from textual.screen import ModalScreen
from textual.scroll_view import ScrollView
from textual.strip import Strip
from textual.widgets import Static

from kokoro.tui.dashboard import QueryInput
from kokoro.tui.team import TASK


async def history(api, sid):
    """Read back from a fixed tail, without opening a terminal or a second database."""
    recent = await asyncio.to_thread(api, "read", sid=sid, limit=100)
    if not isinstance(recent, list):
        raise ValueError("后台未返回会话记录")
    if len(recent) < 100:
        return recent, ""
    limited = recent, f"仅最近 {len(recent)} 条"
    # The immutable fork prefix ends immediately before this session's own messages.
    if recent[0].get("inherited"):
        before = f"base:{sid}:" + str(sum(bool(m.get("inherited")) for m in recent))
    elif isinstance(anchor := recent[0].get("id"), str) and anchor:
        before = "msg:" + anchor
    else:
        return limited
    pages = [recent]
    seen = set()
    while isinstance(before, str) and before and before not in seen:
        seen.add(before)
        try:
            page = await asyncio.to_thread(api, "history", sid=sid, before=before)
        except (OSError, ValueError, HTTPException):
            return limited
        rows = page.get("messages") if isinstance(page, dict) else None
        if not isinstance(rows, list) or not isinstance(page.get("has_more"), bool):
            return limited
        for row in rows:
            if not isinstance(row, dict):
                return limited
            if "answer" in row:
                row["output"] = row.pop("answer")
        pages.append(rows)
        if not page["has_more"]:
            return [m for chunk in reversed(pages) for m in chunk], ""
        before = rows[0].get("record") if rows else None
    return limited


def transcript(messages, name):
    """Keep metadata outside the searchable text and preserve explicit line breaks."""

    def body(value):
        text = value.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
        text = re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", "", text)
        for part in text.split("\n"):
            yield part, ""

    for n, m in enumerate(messages, 1):
        if n > 1:
            yield "", ""
        sender = "用户" if m["sender"] == "user" else m["sender"]
        stamp = time.strftime("%m-%d %H:%M", time.localtime(m["ts"])) if m["ts"] else ""
        state = TASK.get(m["state"], "未知")
        if m.get("inherited"):
            state += " · 继承"
        yield f"{n} · {sender}   {stamp}   {state}", "bold #c2b8ff"
        yield from body(m["body"] or "")
        if m["output"] and m["state"] != "running":
            yield name, "bold #83debc"
            yield from body(m["output"])


class Transcript(ScrollView, can_focus=False):
    """Index soft wraps by source position. Render only the visible rows."""

    def __init__(self):
        super().__init__()
        self.lines = []
        self.view_height = 0
        self.rows = []
        self.term = ""
        self.hits = []
        self.index = 0

    def row_at(self, location):
        return bisect_right(self.rows, location, key=lambda row: row[:2]) - 1

    def on_resize(self):
        if self.lines:
            self.wrap_lines()

    def wrap_lines(self):
        width = max(2, self.scrollable_content_region.width)
        y = self.scroll_offset.y
        at_end = y + self.view_height >= len(self.rows)
        # Keep a visible hit in view, but don't jump back after the user
        # has scrolled away from it to read the surrounding conversation.
        follow = self.hits and y <= self.row_at(self.hits[self.index]) < y + self.view_height
        self.view_height = self.size.height
        if not self.rows or self.virtual_size.width != width:
            top = self.rows[y][:2] if not at_end else None
            self.rows = []
            for i, (text, _) in enumerate(self.lines):
                start = 0
                for part in chop_cells(text, width) or [""]:
                    self.rows.append((i, start, part))
                    start += len(part)
            self.virtual_size = Size(width, len(self.rows))
            if top:
                y = self.row_at(top)
            self.refresh()
        if follow:
            self.step(0)
        else:
            self.move(self.max_scroll_y if at_end else y)

    def move(self, y):
        self.scroll_to(y=y, animate=False, immediate=True)

    def find(self, term, offset=0):
        self.term = term
        self.hits = []
        if term:
            pattern = re.compile(re.escape(term), re.IGNORECASE)
            self.hits = [
                (i, match.start())
                for i, (text, style) in enumerate(self.lines) if not style
                for match in pattern.finditer(text)
            ]
        self.index = 0
        if self.hits:
            self.step(offset)
        else:
            self.refresh()

    def step(self, delta):
        if not self.lines and self.term:
            # Enter and n/N can arrive together before the history request finishes.
            self.index += delta
        elif self.hits:
            self.index = (self.index + delta) % len(self.hits)
            self.move(self.row_at(self.hits[self.index]) - self.size.height // 2)
            self.refresh()

    def render_line(self, y):
        y += self.scroll_offset.y
        width = self.scrollable_content_region.width
        if y >= len(self.rows):
            return Strip.blank(width, self.rich_style)
        i, start, part = self.rows[y]
        text = Text(part)
        if style := self.lines[i][1]:
            text.stylize(style)
        # A match may start on the preceding display row.
        k = bisect_left(self.hits, (i, start - len(self.term) + 1))
        while k < len(self.hits) and self.hits[k] < (i, start + len(part)):
            left = self.hits[k][1] - start
            style = "bold #15161b on #eacd87" if k == self.index else "bold #ffffff on #57497e"
            text.stylize(style, max(0, left), min(len(part), left + len(self.term)))
            k += 1
        return Strip(text.render(self.app.console)).adjust_cell_length(width, self.rich_style)


class FindInput(QueryInput):
    def navigate(self, key):
        if key == "enter":
            self.screen.body.find(self.value)
        self.screen.action_back()


class Reader(ModalScreen):
    AUTO_FOCUS = ""  # A hidden Input would capture Home and End.
    BINDINGS = [
        ("escape", "back", "返回"),
        Binding("slash", "find", "搜索正文", priority=True),
        ("n", "step(1)", "下一处"),
        ("N", "step(-1)", "上一处"),
        ("up,k", "move(-1)", "上一行"),
        ("down,j", "move(1)", "下一行"),
        ("pageup", "page(-1)", "上一页"),
        ("pagedown", "page(1)", "下一页"),
        ("home", "edge(False)", "开头"),
        ("end", "edge(True)", "末尾"),
    ]
    DEFAULT_CSS = """
    Reader { background: #15161b; overflow: hidden; }
    Reader Static { height: 1; padding: 0 2; text-wrap: nowrap; text-overflow: ellipsis; }
    Reader #reader-title { color: #c2b8ff; text-style: bold; background: #22252f; }
    Reader Transcript {
        height: 1fr; padding: 0 2; overflow: hidden scroll;
        scrollbar-size-vertical: 1; background: #15161b;
    }
    Reader #reader-position { color: #aeb5ca; }
    Reader FindInput.-textual-compact { padding: 0 2; background: #393254; }
    Reader #reader-keys { background: #29273c; color: #d5ccff; height: auto; }
    """

    def __init__(self, agent):
        super().__init__()
        self.agent = agent
        self.pending = True
        self.body = Transcript()
        self.field = FindInput(placeholder="搜索正文", compact=True)
        self.field.display = False
        self.heading = Static("只读记录 · 正在读取…", id="reader-title", markup=False)
        self.warning = Static("继承记录不可用", markup=False)
        self.warning.display = False
        self.position = Static(id="reader-position", markup=False)
        self.keys = Static("Esc 返回", id="reader-keys", markup=False)

    def compose(self):
        yield self.heading
        yield self.warning
        yield self.body
        yield self.field
        yield self.position
        yield self.keys

    def on_mount(self):
        self.watch(self.body, "scroll_y", self.status, init=False)
        self.run_worker(self.load())

    async def load(self):
        try:
            messages, note = await history(self.app.api, self.agent["sid"])
        except (OSError, ValueError, HTTPException) as exc:
            self.heading.update("读取失败 · " + str(exc))
            return
        finally:
            self.pending = False
        if not self.is_current:
            return
        name = self.agent["name"]
        # Only the linked prefix returned by this space belongs to the fork.
        missing = bool(self.agent.get("parent_sid")) and not any(m.get("inherited") for m in messages)
        self.warning.display = missing
        scope = note or (f"本支 {len(messages)} 条" if missing else f"{len(messages)} 条")
        self.heading.update(f"只读记录 · {scope} / {name}")
        if not messages:
            self.position.update("本支无记录" if missing else "暂无记录")
            return
        self.body.lines = list(transcript(messages, name))
        self.body.wrap_lines()
        if self.body.term:
            self.body.find(self.body.term, self.body.index)
        self.status()

    def on_resize(self):
        self.call_after_refresh(self.status)

    def status(self):
        body = self.body
        if not body.rows:
            return
        label = f"{body.scroll_offset.y + 1}/{len(body.rows)}行"
        if body.term:
            count = f"命中 {body.index + 1}/{len(body.hits)}" if body.hits else "无结果"
            sep = " · " if self.size.width >= 40 else " "
            label = sep.join((count, body.term, label))
        self.position.update(label)
        join = "   " if self.size.width >= 84 else "\n"
        if self.field.display:
            keys = "Enter 定位   Esc 取消" + join + "留空提交可清除高亮"
        elif self.size.width < 40:
            keys = "↑↓行 PgUp/Dn页 Home/End首尾\n/搜 n下一处 N上一处 Esc返回"
        else:
            keys = "↑↓ 滚动  PgUp/PgDn 翻页  Home/End 首尾" + join + "/ 搜正文  n 下一处  N 上一处  Esc 返回"
            if self.size.width < 42:
                keys = keys.replace("  ", " ")
        if self.keys.content != keys:
            self.keys.update(keys)

    def check_action(self, action, parameters):
        if action == "back":
            return True
        return not self.field.display and (bool(self.body.rows) or self.pending and action in ("find", "step"))

    def action_find(self):
        self.field.value = self.body.term
        self.field.display = True
        self.position.display = False
        self.set_focus(self.field)
        self.status()

    def action_back(self):
        if not self.field.display:
            self.dismiss()
            return
        self.field.display = False
        self.position.display = True
        self.set_focus(None)
        self.status()

    def action_step(self, delta):
        self.body.step(delta)
        self.status()

    def action_move(self, delta):
        self.body.move(self.body.scroll_offset.y + delta)

    def action_page(self, delta):
        self.action_move(delta * max(1, self.body.size.height - 1))

    def action_edge(self, end):
        self.body.move(self.body.max_scroll_y if end else 0)
