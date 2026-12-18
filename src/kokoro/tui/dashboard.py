"""Terminal management for the same Space and native PTYs used by Web."""

import asyncio
import re
import time
from collections import defaultdict
from urllib.parse import urlsplit

from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList, Select, Static, Tab, Tabs
from textual.widgets.option_list import Option
from websockets.exceptions import WebSocketException

from kokoro.tui.attach import api_client, join
from kokoro.tui.goals import GoalDetails, GoalForm, goal_status

STATES = {
    "idle": ("空闲", "#83debc"),
    "closed": ("已关闭", "#9298ab"),
    "sending": ("发送中", "#8cbcff"),
    "running": ("运行中", "#8cbcff"),
    "queued": ("排队中", "#eacd87"),
    "waiting": ("待审批", "#eacd87"),
    "unknown": ("待核对", "#eacd87"),
    "interrupted": ("已中断", "#ffa39e"),
    "failed": ("失败", "#ffa39e"),
}
TERMINALS = {"none": "未启动", "attached": "已接入", "background": "后台", "exited": "已退出"}


def interval(value):
    match = re.fullmatch(r"([0-9]{1,8})([smhd]?)", value.strip().lower())
    if not match:
        raise ValueError("间隔示例：30s、5m、2h、1d")
    seconds = int(match[1]) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[match[2]]
    if not 1 <= seconds <= 31536000:
        raise ValueError("间隔范围为 1 秒到 365 天")
    return seconds


def duration(seconds):
    for unit, suffix in ((86400, "天"), (3600, "时"), (60, "分"), (1, "秒")):
        if seconds % unit == 0:
            return f"{seconds // unit}{suffix}"


def line(*cells):
    """Clip in terminal columns, including mixed Chinese and ASCII names."""
    result = Text(no_wrap=True, overflow="ellipsis")
    for value, width, style in cells:
        if width <= 0:
            continue
        part = Text(" ".join(str(value).split()), style=style)
        part.truncate(width, overflow="ellipsis", pad=True)
        result.append_text(part)
    return result


def shortcut_lines(keys, width):
    """Keep each key with its label within the three-line help area."""
    groups = re.split("  +", keys)
    for gap, compact in (("   ", False), (" ", False), (" ", True)):
        lines = [""]
        used = 0
        for group in groups:
            label = group.replace(" ", "") if compact else group
            columns = cell_len(label.replace("[b]", "").replace("[/]", ""))
            if used and used + len(gap) + columns > width - 4:
                lines.append("")
                used = 0
            lines[-1] += (gap if used else "") + label
            used += (len(gap) if used else 0) + columns
        if len(lines) <= 3:
            break
    return "\n".join(lines)


def agent_tree(agents, folded, selected, matches=None):
    """Yield visible rows in Web order, keeping open and closed branches separate."""
    by_id = {a["sid"]: a for a in agents}
    parents, children = {}, defaultdict(list)
    for sid, agent in by_id.items():
        parent = agent.get("decision_sid") or agent.get("patrol_sid") or agent.get("owner_sid") or agent.get("parent_sid")
        if parent in by_id and bool(by_id[parent]["closed_at"]) == bool(agent["closed_at"]):
            # A malformed imported ancestry must not hide the entire group.
            root = parent
            while root in parents:
                root = parents[root]
            if root != sid:
                parents[sid] = parent
        children[parents.get(sid)].append(sid)

    def with_ancestors(sids):
        result = set()
        for sid in sids:
            while sid and sid not in result:
                result.add(sid)
                sid = parents.get(sid)
        return result

    pinned = with_ancestors(sid for sid, agent in by_id.items() if agent["pinned"])
    if matches is None:
        folded.intersection_update(by_id)
        while selected in parents:
            selected = parents[selected]
            folded.discard(selected)
    else:
        # Search opens only the paths to hits, leaving the ordinary tree untouched.
        folded = set()
        visible = with_ancestors(matches)
        for group in children.values():
            group[:] = [sid for sid in group if sid in visible]

    for group in children.values():
        group.sort(key=lambda sid: (bool(by_id[sid]["closed_at"]), sid not in pinned))
    stack = [(sid, "", "") for sid in reversed(children[None])]
    while stack:
        sid, indent, joint = stack.pop()
        forks = children.get(sid, [])
        yield by_id[sid], indent + joint, len(forks)
        if forks and sid not in folded:
            if joint:
                indent += "│ " if joint == "├─" else "  "
            for child in reversed(forks):
                stack.append((child, indent, "└─" if child == forks[-1] else "├─"))


class Dialog(ModalScreen):
    BINDINGS = [("escape", "dismiss", "返回")]

    def __init__(self, title, fields=(), submit="确认", *, points=(), danger=False):
        super().__init__()
        self.heading, self.fields, self.submit = title, fields, submit
        self.points, self.danger = points, danger

    def compose(self):
        with VerticalScroll(id="dialog"):
            yield Label(self.heading, markup=False)
            for label, initial in self.fields:
                field = Input(placeholder=label, value=initial)
                field.border_title = label
                yield field
            if self.points:
                yield Label("分叉点 · 已完成轮次（最新在前）")
                yield Select(self.points, allow_blank=False, compact=True)
            yield Button(self.submit, variant="error" if self.danger else "primary")
            yield Static("Esc 返回", id="cancel")

    def on_mount(self):
        self.query_one(Input if self.fields else Button).focus()

    def on_input_submitted(self, event):
        if event.input is list(self.query(Input))[-1]:
            self.on_button_pressed()
        else:
            self.focus_next()

    def on_button_pressed(self):
        values = [field.value.strip() for field in self.query(Input)]
        if not all(values):
            return self.notify("请填写所有字段", severity="warning")
        if self.points:
            values.append(self.query_one(Select).value)
        self.dismiss(values)

    def action_dismiss(self):
        self.dismiss(None)


class QueryInput(Input):
    # Handle edits and result navigation in the same queue as printable keys.
    # Otherwise a later character can overtake a key bubbling up to the app.
    actions = {b.key: b.action for b in Binding.make_bindings(Input.BINDINGS)}
    navigation = {"enter", "escape"}

    async def on_key(self, event):
        if not self.display or not self.screen.is_current:
            # A burst may include n/N after Enter. Only pass it to the
            # reading screen, never to the dashboard's management shortcuts.
            event.prevent_default()
            if not self.screen.is_current or not self.screen.is_modal:
                event.stop()
            return
        key = event.key
        if key not in self.navigation and key not in self.actions:
            return
        event.stop()
        event.prevent_default()
        if key in self.navigation:
            self.navigate(key)
        else:
            await self.run_action(self.actions[key])


class SearchInput(QueryInput):
    navigation = QueryInput.navigation | {"up", "down", "ctrl+r"}

    def navigate(self, key):
        if key == "escape":
            self.app.end_search(cancel=True)
            self.app.draw()
            return
        self.app.sync_search()
        rows = self.app.rows
        if key == "up":
            rows.action_cursor_up()
        elif key == "down":
            rows.action_cursor_down()
        elif key == "ctrl+r":
            self.app.action_reader()
        elif rows.highlighted_option:
            self.app.open_agent(rows.highlighted_option.id)


class DashboardRows(OptionList):
    # Process cursor movement before a following priority shortcut (v or /)
    # even when SSH delivers all three keystrokes in one read.
    BINDINGS = [
        Binding(b.key, b.action, show=False, priority=True)
        for b in Binding.make_bindings(OptionList.BINDINGS) if b.key != "enter"
    ]


class Dashboard(App):
    TITLE = "KoKoRo"
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "tui.tcss"
    BINDINGS = [
        ("q", "quit", "退出"),
        Binding("slash", "search", "搜索会话", priority=True),
        Binding("tab", "switch", "切换", priority=True),
        ("left", "branch('left')", "收起或上级"),
        ("right", "branch('right')", "展开或下级"),
        ("backspace", "branch('parent')", "返回来源"),
        Binding("v", "reader", "查看记录", priority=True),
        Binding("g", "goal", "自主推进", priority=True),
        ("w", "team", "团队观察台"),
        ("escape", "restore_tree", "返回原树"),
        ("n", "create", "新建"),
        ("p", "pin", "置顶"),
        ("r", "rename", "改名"),
        ("f", "fork", "分叉"),
        ("d", "delete", "删除"),
        ("t", "timer", "定时"),
        ("x", "remove", "关闭或取消"),
    ]

    def __init__(self, address, cwd, reconnect=None):
        super().__init__()
        self.address, self.cwd, self.reconnect = address, cwd, reconnect
        self.api = api_client(address, cwd)
        self.data = {"agents": [], "timers": []}
        self.page = "agents"
        self.selected = {"agents": None, "timers": None}
        self.search = SearchInput(placeholder="按会话名称搜索", id="search", compact=True)
        self.search.display = False
        self.folded = set()
        self.branches = set()
        self.saved_tree = None
        self.team_screen = None
        self.reader_screen = None
        self.online = False
        self.lock = asyncio.Lock()

    def compose(self) -> ComposeResult:
        yield Static(id="brand")
        yield Static(str(self.cwd), id="directory", markup=False)
        yield Tabs(Tab("会话", id="agents"), Tab("定时消息", id="timers"))
        yield self.search
        yield Static(id="columns")
        yield DashboardRows(id="rows")
        yield Static(id="empty")
        yield Static(id="detail", markup=False)
        yield Static(id="keys")

    def on_mount(self):
        self.rows = self.query_one(OptionList)
        self.rows.focus()
        # Apply edits before the next key. Input.Changed can arrive after ↓.
        self.watch(self.search, "value", self.sync_search, init=False)
        self.set_interval(1.5, self.poll)
        self.draw()
        self.poll()

    @property
    def current(self):
        key = self.selected[self.page]
        return next((a for a in self.data[self.page] if self.identity(a) == key), None)

    def identity(self, row):
        return row["sid"] if self.page == "agents" else row["id"]

    def on_resize(self, event):
        if hasattr(self, "rows") and not isinstance(self.screen, ModalScreen):
            self.draw(event.size.width)

    def action_switch(self):
        if isinstance(self.screen, ModalScreen):
            self.screen.focus_next()
            return
        self.query_one(Tabs).active = "timers" if self.page == "agents" else "agents"

    def on_tabs_tab_activated(self, event):
        if hasattr(self, "rows"):
            if self.search.display and event.tab.id != "agents":
                self.end_search(cancel=True)
            self.page = event.tab.id
            self.draw()

    def check_action(self, action, parameters):
        # Even if focus moves, query text must never run dashboard commands.
        if self.screen is self.team_screen or self.screen is self.reader_screen:
            return False
        if self.search.display:
            return action == "switch"
        if action == "restore_tree":
            return self.page == "agents" and self.saved_tree is not None and not isinstance(self.screen, ModalScreen)
        if action in ("search", "team", "reader", "goal"):
            return self.page == "agents" and not isinstance(self.screen, ModalScreen)
        return True

    def action_reader(self):
        from kokoro.tui.reader import Reader

        option = self.rows.highlighted_option
        if not option or option.disabled or not self.online or self.page != "agents":
            return
        self.selected["agents"] = option.id

        def done(_):
            self.reader_screen = None
            self.selected["agents"] = option.id
            self.draw()
            self.poll()

        self.reader_screen = Reader(self.current)
        return self.push_screen(self.reader_screen, done)

    def action_goal(self):
        option = self.rows.highlighted_option
        if not option or option.disabled or not self.online or self.page != "agents":
            return
        if not self.data.get("supports_decisions"):
            return self.notify("当前后台不支持 Goal", severity="warning")
        self.selected["agents"] = option.id
        agent = self.current
        if not agent:
            return
        if agent.get("goal") or agent.get("patrol_sid"):
            panel = GoalDetails(agent)
        elif agent["closed_at"]:
            return self.notify("请先重新打开主 Agent")
        else:
            panel = GoalForm(agent, self.data.get("supports_patrol"))

        def done(created):
            self.selected["agents"] = created or option.id
            self.draw()
            self.poll()

        return self.push_screen(panel, done)

    def action_team(self):
        from kokoro.tui.team import Team

        option = self.rows.highlighted_option
        if not option or not self.online:
            return
        if not self.data.get("supports_team"):
            return self.notify("旧后台不支持团队观察台，会话列表仍可使用", severity="warning")
        sid = option.id
        if any(a["sid"] == sid and a["closed_at"] for a in self.data["agents"]):
            return self.notify("请先重新打开该会话")

        def done(target):
            self.team_screen = None
            self.selected["agents"] = sid
            if target and target != sid:
                if not self.saved_tree:
                    self.saved_tree = sid, self.folded.copy()
                self.selected["agents"] = target
            self.draw()
            self.poll()

        self.team_screen = Team(sid)
        self.push_screen(self.team_screen, done)

    def action_restore_tree(self):
        self.selected["agents"], self.folded = self.saved_tree
        self.saved_tree = None
        self.draw()

    def action_search(self):
        self.before_search = self.selected["agents"]
        self.search_lost = False
        self.rendered_query = ""
        self.search.display = True
        self.draw()

    def end_search(self, *, cancel=False):
        if cancel:
            self.selected["agents"] = self.before_search
        self.search.display = False
        self.search.value = ""

    def sync_search(self):
        if self.search.display and self.rendered_query != self.search.value:
            self.draw()

    def action_branch(self, direction):
        if self.page != "agents" or self.focused is not self.rows or not self.current:
            return
        sid = self.current["sid"]
        if direction == "right":
            if sid not in self.branches:
                return
            if sid not in self.folded:
                self.rows.action_cursor_down()
                return
            self.folded.remove(sid)
        elif direction == "left" and sid in self.branches and sid not in self.folded:
            self.folded.add(sid)
        else:
            parent = self.current.get("decision_sid") or self.current.get("patrol_sid") or self.current.get("owner_sid") or self.current.get("parent_sid")
            if not any(a["sid"] == parent for a in self.data["agents"]):
                return
            self.selected["agents"] = parent
        self.draw()

    def draw(self, columns=None):
        width = max(20, (columns or self.size.width) - 5)
        agents, timers = self.data["agents"], self.data["timers"]
        running = sum(a.get("state") == "running" for a in agents)
        live = sum(not a["closed_at"] and a["terminal"] in ("attached", "background") for a in agents)
        if "running_count" in self.data:
            running = f"{self.data['running_count']}/{self.data['agent_limit']}"
        stats = f"运行任务 {running} · 终端 {live}"
        room = width - Text(stats).cell_len - 1
        brand = 9 if room >= 10 else 0
        room -= brand
        badge = "● 已连接" if self.online else "○ 连接中"
        if room >= 15 and self.online:
            badge += f" :{urlsplit(self.address).port}"
        if room < 8:
            badge = badge[0]
        connection = Text(badge).cell_len
        self.query_one("#brand", Static).update(
            line(
                ("KoKoRo", brand, "bold #c2b8ff"),
                (stats, width - brand - connection, "#a7adbf"),
                (badge, connection, "#83debc" if self.online else "#eacd87"),
            )
        )
        self.query_one("#agents", Tab).label = f"会话  {len(agents)}"
        self.query_one("#timers", Tab).label = f"定时消息  {len(timers)}"
        items = self.data[self.page]
        options = []
        if self.page == "agents":
            matches = None
            title = "  会话"
            if self.search.display:
                query = self.search.value.strip().casefold()
                matches = {a["sid"] for a in agents if query in a["name"].casefold()}
                title = f"  会话 · 命中 {len(matches)}"
            terminal = 8 if width >= 30 else 0
            counts = 6 if width >= 50 else 0
            name = width - terminal - 2 * counts - 9
            header = line(
                (title, name, ""),
                ("任务", 9, ""),
                ("终端", terminal, ""),
                ("排队", counts, ""),
                ("定时", counts, ""),
            )
            self.branches.clear()
            for row, path, forks in agent_tree(agents, self.folded, self.selected["agents"], matches):
                sid = row["sid"]
                status, color = STATES.get(row.get("state"), STATES["unknown"])
                marker = "  " if not path else ""
                if forks:
                    self.branches.add(sid)
                    marker = "▸ " if matches is None and sid in self.folded else "▾ "
                if row["pinned"]:
                    marker += "◆ "
                # Leave room for at least two Chinese characters and an ellipsis.
                budget = min(6, name - len(marker) - 6)
                if len(path) > budget:
                    path = "…" + path[-2:] if budget >= 3 else path[-2:]
                content = Text(no_wrap=True)
                content.append(path + marker, style="#ff9eba" if row.get("decision_sid") else "#baacff")
                label = row["name"]
                if forks:
                    label += f"  ({forks})"
                if row.get("decision_sid"):
                    g = row.get("goal")
                    progress = f" {g['done']}/{g['count']}" if g else ""
                    label = f"KoKoRo{progress} · {label}"
                    if not path:
                        label += " ← " + (row.get("decision_name") or "主 Agent 已移除")
                if row.get("patrol_sid"):
                    label = "巡检 · " + label
                    if not path:
                        label += " ← " + (row.get("patrol_name") or "KoKoRo 已移除")
                if row.get("owner_sid"):
                    label = "Worker · " + label if matches is not None else label + " · Worker"
                    if not path:
                        label += " ← " + (row.get("owner_name") or "负责人已移除")
                if not path and row.get("parent_sid"):
                    label += " ← " + (row.get("parent_name") or "来源已移除")
                if matches is not None and row.get("parent_sid"):
                    label = "Fork · " + label
                room = name - content.cell_len - 1
                # A role prefix can leave identical search results on narrow terminals.
                if matches is not None and cell_len(label) > room:
                    label = row["name"]
                    if room >= 5 and cell_len(label) > room:
                        tail = label[-4:]
                        while cell_len(tail) > room - 3:
                            tail = tail[1:]
                        head = Text(label)
                        head.truncate(room - cell_len(tail), overflow="ellipsis")
                        label = head.plain + tail
                content += line(
                    (label, room, "bold"),
                    ("", 1, ""),
                    ("● " + status, 9, color),
                    (TERMINALS[row["terminal"]], terminal, ""),
                    (row["queued"] or "·", counts, ""),
                    (row["timer_count"] or "·", counts, ""),
                )
                context = matches is not None and sid not in matches
                options.append(Option(content, id=sid, disabled=context))
        else:
            name = min(24, width // 2 if width < 55 else width // 3)
            info = 16 if width >= 55 else 0
            body = max(0, width - name - info - 12)
            header = line(("目标", name, ""), ("下次", 10, ""), ("间隔 / 剩余", info, ""), ("消息", body, ""))
            for row in items:
                due = "已暂停" if row["paused"] else time.strftime("%H:%M:%S", time.localtime(row["due"]))
                content = line(
                    (row["name"], name - 1, "bold"),
                    ("", 1, ""),
                    (due, 10, "#eacd87" if row["paused"] else "#83debc"),
                    (f"{duration(row['seconds'])} / {row['remaining']} 次", info, ""),
                    (row["body"], body, ""),
                )
                options.append(Option(content, id=row["id"]))
        self.query_one("#columns", Static).update(header)
        empty = self.query_one("#empty", Static)
        empty.display = not options
        self.rows.display = bool(options)
        if self.search.display and not options:
            empty.update("没有匹配的会话，修改名称或按 Esc 返回")
        elif not items:
            empty.update(
                "按 [b]N[/] 新建第一个会话"
                if self.page == "agents"
                else "在会话列表选中目标，按 [b]T[/] 新建定时消息"
            )
        # If a hit disappears during refresh, don't silently switch Enter to another SID.
        key = self.selected[self.page]
        if self.search.display and self.rows.highlighted_option:
            key = self.rows.highlighted_option.id
        index = next((i for i, opt in enumerate(options) if opt.id == key and not opt.disabled), None)
        reset = self.search.display and self.rendered_query != self.search.value
        if self.search.display:
            self.rendered_query = self.search.value
            if reset or index is not None:
                self.search_lost = False
            elif key is not None:
                self.search_lost = True
        missing = not self.search.display and key is not None and index is None
        if not missing:
            if reset or (index is None and (not self.search.display or not self.search_lost)):
                index = next((i for i, opt in enumerate(options) if not opt.disabled), None)
            self.selected[self.page] = options[index].id if index is not None else None
        self.rows.set_options(options)
        self.rows.highlighted = index
        if self.page == "timers":
            self.call_after_refresh(self.rows.scroll_to_highlight)
        if self.search.display:
            # SSH may deliver "/" and the query in the same read.
            self.screen.set_focus(self.search)
        elif options:
            self.rows.focus()
        self.details()

    def on_option_list_option_highlighted(self, event):
        if event.option is self.rows.highlighted_option:
            if self.search.display:
                self.search_lost = False
            self.selected[self.page] = event.option.id
            self.details()

    def details(self):
        item = self.current
        narrow = self.size.width < 55
        if self.search.display:
            command = "重新打开" if item and item["closed_at"] else "接入"
            hint = f"↑↓ 选择   Ctrl+R 记录   Enter {command}   Esc 取消"
            detail = item["name"] if item else "正在按名称搜索"
            if item and item["terminal"] == "attached":
                detail = "Enter 将接管输入 · " + detail
            elif not item and self.search_lost:
                detail = "原会话已不在结果中，请用 ↑↓ 重新选择或修改搜索词"
                hint = "↑↓ 重新选择   Esc 取消"
        elif self.page == "agents":
            hint = "Enter 接入   t 定时   n 新建   p 置顶   r 改名   f 分叉   x 关闭   d 删除"
            if item and item["closed_at"]:
                hint = "Enter 重新打开   n 新建   p 置顶   r 改名   f 分叉   d 删除"
            detail = "Ctrl+Q 返回列表，后台任务继续运行"
            if not item:
                hint = "n 新建会话"
                if self.selected["agents"] is not None:
                    detail = "原会话已移除，请用 ↑↓ 重新选择"
            elif item["pinned"]:
                hint = hint.replace("p 置顶", "p 取消置顶")
            if item:
                if item["sid"] in self.branches or item.get("parent_name") or item.get("owner_name"):
                    nav = "←→ 收展  ⌫ 来源" if narrow else "← 收起/上级  → 展开/下级  ⌫ 来源"
                    hint = nav + "   " + hint
                info = ["终端" + TERMINALS[item["terminal"]]]
                if item["terminal"] == "attached":
                    info.append("Enter 将接管输入")
                if not item["closed_at"]:
                    info.append("Ctrl+Q 返回列表")
                if item.get("decision_sid"):
                    role = "KoKoRo"
                    if goal := item.get("goal"):
                        role = f"{item['name']} · {goal_status(item)} {goal['done']}/{goal['count']}"
                    info.insert(0, role + " · 主 Agent " + (item.get("decision_name") or "已移除"))
                twins = [a["name"] for a in self.data["agents"] if a.get("decision_sid") == item["sid"]]
                if twins:
                    info.append("KoKoRo " + "、".join(twins))
                if item.get("patrol_sid"):
                    info.insert(0, "巡检对象 · " + (item.get("patrol_name") or "已移除"))
                if item.get("owner_sid"):
                    info.insert(0, "Worker · 负责人 " + (item.get("owner_name") or "已移除"))
                if item.get("parent_sid"):
                    parent = item.get("parent_name")
                    info.append(f"分叉自 {parent}" if parent else "来源已移除")
                children = [a["name"] for a in self.data["agents"] if a.get("parent_sid") == item["sid"]]
                if children:
                    info.append("子会话 " + "、".join(children))
                workers = [a["name"] for a in self.data["agents"] if a.get("owner_sid") == item["sid"]]
                if workers:
                    info.append("Worker " + "、".join(workers))
                detail = " · ".join(info)
        else:
            hint = "Enter 核对   x 取消" if item else "↑↓ 选择"
            detail = "原定时已不在列表，请重新选择" if self.data["timers"] else ""
            if item:
                due = (
                    "已暂停"
                    if item["paused"]
                    else time.strftime("%m-%d %H:%M:%S", time.localtime(item["due"]))
                )
                repeat = f"每{duration(item['seconds'])} · 剩{item['remaining']}次"
                detail = f"{item['name']} · {repeat}" if narrow else f"{due} · {repeat} · {item['body']}"
        if not self.online and not (self.search.display and self.search_lost):
            detail = "正在连接本目录的 Web 服务…"
        keys = hint
        if not self.search.display:
            search = ""
            if self.page == "agents":
                goal_label = ""
                if item and self.online and self.data.get("supports_decisions"):
                    if item.get("goal") or item.get("patrol_sid"):
                        goal_label = "查看 Goal"
                    elif not item["closed_at"]:
                        goal_label = "新建 Goal"
                # Keep the three shortcut rows available even on a pinned branch
                # with a return path from Team.
                if self.saved_tree:
                    if goal_label and narrow:
                        detail = "Esc 返回原树 · " + detail
                    else:
                        search += "[b]Esc[/] 返回原树   "
                team = "团队" if narrow else "团队观察台"
                search += f"[b]/[/] 搜索   [b]v[/] 记录   [b]w[/] {team}   "
                if goal_label:
                    if narrow and item["pinned"]:
                        detail = f"g {goal_label} · {detail}"
                    else:
                        search += f"[b]g[/] {goal_label}   "
            keys = f"{search}[b]Tab[/] 切换   [b]q[/] 退出   {hint}"
        if self.page == "agents":
            keys = shortcut_lines(keys, self.size.width)
        elif self.size.width < 36:
            keys = " ".join(group.replace(" ", "") for group in re.split("  +", keys))
        elif narrow:
            keys = " ".join(keys.split())
        self.query_one("#detail", Static).update(" ".join(detail.split()))
        self.query_one("#keys", Static).update(keys)

    def poll(self):
        if not self.lock.locked() and not isinstance(self.screen, ModalScreen):
            self.request()

    def request(self, action=None, **fields):
        self.run_worker(self.sync(action, fields))

    async def sync(self, action, fields):
        async with self.lock:
            await self.update_space(action, fields)

    async def update_space(self, action, fields):
        try:
            if action:
                result = await asyncio.to_thread(self.api, action, **fields)
                if action == "fork_points":
                    return self.show_fork(fields["sid"], result)
                if action == "delete":
                    self.notify("会话已移入本机回收目录")
            data = await asyncio.to_thread(self.api, "list")
            # Set selection after the await so a late highlight from the old list cannot replace it.
            if action in ("create", "fork"):
                self.selected["agents"] = result["sid"]
            changed = action or not self.online or data != self.data
            self.online = True
            if not isinstance(self.screen, ModalScreen) and changed:
                self.data = data
                self.draw()
        except ValueError as exc:
            self.notify(str(exc), severity="error", markup=False)
        except OSError as exc:
            if self.online or action:
                self.notify(f"暂时无法连接后台 · {exc}，请核对操作结果", severity="error", markup=False)
            self.online = False
            if not isinstance(self.screen, ModalScreen):
                self.draw()
            if self.reconnect:
                try:
                    url = await asyncio.to_thread(self.reconnect)
                except (OSError, RuntimeError, ValueError) as exc:
                    self.notify(str(exc), severity="error", markup=False)
                    return
                if url:
                    self.address, self.api = url, api_client(url, self.cwd)

    def ask(self, dialog, callback):
        def done(values):
            self.draw()
            if values is not None:
                try:
                    callback(*values)
                except ValueError as exc:
                    self.notify(str(exc), severity="error", markup=False)

        self.push_screen(dialog, done)

    def action_create(self):
        if self.page == "agents":
            self.ask(
                Dialog("新建会话", [("Agent 名称", "")], "创建"),
                lambda name: self.request("create", name=name),
            )

    def action_rename(self):
        a = self.current
        if self.page == "agents" and a:
            self.ask(
                Dialog("重命名会话", [("新名称", a["name"])]),
                lambda new: self.request("rename", sid=a["sid"], name=a["name"], new_name=new),
            )

    def action_pin(self):
        a = self.current
        if self.page == "agents" and a:
            self.request("pin", sid=a["sid"], pinned=not a["pinned"])

    def action_fork(self):
        if self.page == "agents" and self.current:
            self.request("fork_points", sid=self.current["sid"])

    def show_fork(self, sid, points):
        a = self.current
        if self.search.display or isinstance(self.screen, ModalScreen):
            return
        if self.page != "agents" or not a or a["sid"] != sid:
            return
        if not points:
            return self.notify("没有可供分叉的已完成轮次", severity="warning")
        choices = []
        for point in points:
            stamp = time.strftime("%m-%d %H:%M:%S", time.localtime(point["ts"]))
            preview = " ".join(point["preview"].split())
            label = Text(f"{stamp}  {preview}")
            label.truncate(max(19, min(40, self.size.width - 15)), overflow="ellipsis")
            choices.append((label, point["turn"]))
        self.ask(
            Dialog(
                f"从「{a['name']}」分叉\n继承到所选轮次，共享工作目录。",
                [("新会话名称", "")],
                "创建分叉",
                points=choices,
            ),
            lambda name, turn: self.request(
                "fork", sid=sid, name=a["name"], new_name=name, last_turn_id=turn
            ),
        )

    def action_delete(self):
        a = self.current
        if self.page != "agents" or not a:
            return
        running = not a["closed_at"] and a["active_id"]
        warning = "将中断当前任务。" if running else ""
        if not a["closed_at"]:
            warning += "终端将关闭，未发送的草稿会丢失。"
        self.ask(
            Dialog(
                f"删除「{a['name']}」？\n{warning}会话移入本机回收目录，移除队列、相关定时消息和触发器。"
                "保留子会话、偏好和工作文件。",
                submit="中断并删除" if running else "确认删除",
                danger=True,
            ),
            lambda: self.request("delete", sid=a["sid"], name=a["name"], direct=not a["closed_at"], id=a["active_id"]),
        )

    def action_timer(self):
        a = self.current
        if self.page != "agents" or not a or a["closed_at"]:
            return

        from kokoro.tui.timers import TimerForm

        def done(timer_id):
            if timer_id:
                self.selected["timers"] = timer_id
                self.notify("定时消息已创建，按 Tab 查看")
            self.draw()
            self.poll()

        self.push_screen(TimerForm(a), done)

    def show_timer(self, *, cancel=False):
        from kokoro.tui.timers import TimerDetails

        timer = self.current
        if not timer or not self.rows.highlighted_option or self.rows.highlighted_option.id != timer["id"]:
            return

        def done(confirmed):
            self.draw()
            if cancel and confirmed:
                self.request("cancel", timer_id=timer["id"])
            else:
                self.poll()

        self.push_screen(TimerDetails(timer, cancel=cancel), done)

    def action_remove(self):
        a = self.current
        if not a:
            return
        if self.page == "timers":
            self.show_timer(cancel=True)
        elif not a["closed_at"]:
            if a.get("state") not in ("idle", "interrupted", "failed"):
                return self.notify("请等待当前任务完成后再关闭")
            self.ask(
                Dialog(
                    f"关闭 {a['name']}？\n未发送的终端草稿将丢失。历史保留，定时任务暂停。", submit="关闭会话"
                ),
                lambda: self.request("close", sid=a["sid"]),
            )

    def on_option_list_option_selected(self, event):
        if event.option is not self.rows.highlighted_option:
            return
        if self.page == "timers":
            self.show_timer()
        else:
            self.open_agent(event.option.id)

    def open_agent(self, sid):
        self.selected["agents"] = sid
        agent = self.current
        if not agent or not self.online:
            return
        if self.search.display:
            self.end_search()
            self.draw()
        if agent["closed_at"]:
            self.request("reopen", sid=agent["sid"])
            return
        error = None
        with self.suspend():
            try:
                join(self.address, self.api, agent["sid"])
            except (OSError, ValueError, WebSocketException) as exc:
                error = str(exc)
        if error:
            self.notify(error, severity="error", markup=False)
        self.poll()
