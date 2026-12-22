"""Terminal management for the same Space and native PTYs used by Web."""

import asyncio
import re
import time

from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static, Tab, Tabs
from textual.widgets.option_list import Option
from websockets.exceptions import WebSocketException

from kokoro.tui.attach import api_client, join
from kokoro.tui.goals import GoalDetails, GoalForm
from kokoro.tui.inputs import Dialog, Prompt, QueryInput
from kokoro.tui.reader import Reader
from kokoro.tui.rows import agent_detail, agent_rows, agent_tree, line, parent_sid, status_line
from kokoro.tui.team import Team
from kokoro.tui.timers import TimerDetails, TimerForm, duration, timer_due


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
        self.search_lost = False
        self.folded = set()
        self.branches = set()
        self.saved_tree = None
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
        field = "sid" if self.page == "agents" else "id"
        return next((a for a in self.data[self.page] if a[field] == key), None)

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
        if isinstance(self.screen, (Team, Reader)):
            return False
        if self.search.display:
            return action == "switch"
        if action == "restore_tree" and not self.saved_tree:
            return False
        if action in ("search", "team", "reader", "goal", "restore_tree"):
            return self.page == "agents" and not isinstance(self.screen, ModalScreen)
        return True

    def action_reader(self):
        self.open_panel("reader")

    def action_goal(self):
        self.open_panel("goal")

    def action_team(self):
        self.open_panel("team")

    def open_panel(self, kind):
        option = self.rows.highlighted_option
        if not option or option.disabled or not self.online or self.page != "agents":
            return
        sid = self.selected["agents"] = option.id
        agent = self.current
        if not agent:
            return
        if kind == "reader":
            panel = Reader(agent)
        elif kind == "team":
            if not self.data.get("supports_team"):
                return self.notify("旧后台不支持团队观察台，会话列表仍可使用", severity="warning")
            if agent["closed_at"]:
                return self.notify("请先重新打开该会话")
            panel = Team(sid)
        elif not self.data.get("supports_decisions"):
            return self.notify("当前后台不支持 Goal", severity="warning")
        elif agent.get("goal") or agent.get("patrol_sid"):
            panel = GoalDetails(agent)
        elif agent["closed_at"]:
            return self.notify("请先重新打开主 Agent")
        else:
            panel = GoalForm(agent, self.data.get("supports_patrol"))

        def done(target):
            if kind == "team" and target and target != sid and not self.saved_tree:
                self.saved_tree = sid, self.folded.copy()
            self.selected["agents"] = target or sid
            self.draw()
            self.poll()

        self.push_screen(panel, done)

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
        agent = self.current
        if self.page != "agents" or self.focused is not self.rows or not agent:
            return
        sid = agent["sid"]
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
            parent = parent_sid(agent)
            if not any(a["sid"] == parent for a in self.data["agents"]):
                return
            self.selected["agents"] = parent
        self.draw()

    def draw(self, columns=None):
        width = max(20, (columns or self.size.width) - 5)
        agents, timers = self.data["agents"], self.data["timers"]
        self.query_one("#brand", Static).update(status_line(self.data, width, self.online, self.address))
        self.query_one("#agents", Tab).label = f"会话  {len(agents)}"
        self.query_one("#timers", Tab).label = f"定时消息  {len(timers)}"
        if self.page == "agents":
            matches = None
            if self.search.display:
                query = self.search.value.strip().casefold()
                matches = {a["sid"] for a in agents if query in a["name"].casefold()}
            tree = agent_tree(agents, self.folded, self.selected["agents"], matches)
            header, options, self.branches = agent_rows(tree, width, self.folded, matches)
        else:
            options = []
            name = min(24, width // 2 if width < 55 else width // 3)
            info = 16 if width >= 55 else 0
            body = max(0, width - name - info - 12)
            header = line(("目标", name, ""), ("下次", 10, ""), ("间隔 / 剩余", info, ""), ("消息", body, ""))
            for row in timers:
                due = timer_due(row, "%H:%M:%S")
                content = line(
                    (row["name"], name - 1, "bold"),
                    ("", 1, ""),
                    (due, 10, "#eacd87" if row["paused"] else "#83debc"),
                    (f"{duration(row['seconds'])} / 心跳" if row["remaining"] is None else
                     f"{duration(row['seconds'])} / {row['remaining']} 次", info, ""),
                    (row["body"], body, ""),
                )
                options.append(Option(content, id=row["id"]))
        self.query_one("#columns", Static).update(header)
        empty = self.query_one("#empty", Static)
        empty.display = not options
        self.rows.display = bool(options)
        if not options:
            if self.search.display:
                empty.update("没有匹配的会话，修改名称或按 Esc 返回")
            elif self.page == "agents":
                empty.update("按 [b]N[/] 新建第一个会话")
            else:
                empty.update("在会话列表选中目标，按 [b]T[/] 新建定时消息")
        index = self.selection_index(options)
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

    def selection_index(self, options):
        # A refresh must never redirect Enter from a vanished hit to another SID.
        key = self.selected[self.page]
        if self.search.display:
            if self.rendered_query != self.search.value:
                self.rendered_query = self.search.value
                self.search_lost = False
                key = None
            elif self.rows.highlighted_option:
                key = self.rows.highlighted_option.id
            elif self.search_lost:
                return None
        for index, option in enumerate(options):
            if not option.disabled and (key is None or option.id == key):
                self.selected[self.page] = option.id
                return index
        if self.search.display:
            self.search_lost = key is not None
            self.selected[self.page] = None
        return None

    def on_option_list_option_highlighted(self, event):
        if event.option is self.rows.highlighted_option:
            self.search_lost = False
            self.selected[self.page] = event.option.id
            self.details()

    def agent_footer(self, item, narrow):
        team = "团队" if narrow else "团队观察台"
        keys = [f"[b]/[/] 搜索   [b]v[/] 记录   [b]w[/] {team}"]
        goal = ""
        if not item:
            detail = "原会话已移除，请用 ↑↓ 重新选择" if self.selected["agents"] else "Ctrl+Q 返回列表，后台任务继续运行"
            hint = "n 新建会话"
        else:
            detail = agent_detail(item, self.data["agents"])
            pin = "取消置顶" if item["pinned"] else "置顶"
            edit = f"n 新建   p {pin}   r 改名   f 分叉"
            if item["closed_at"]:
                hint = f"Enter 重新打开   {edit}   d 删除"
            else:
                hint = f"Enter 接入   t 定时   {edit}   x 关闭   d 删除"
            if item["sid"] in self.branches or item.get("parent_name") or item.get("owner_name"):
                nav = "←→ 收展  ⌫ 来源" if narrow else "← 收起/上级  → 展开/下级  ⌫ 来源"
                hint = nav + "   " + hint
            if self.online and self.data.get("supports_decisions"):
                if item.get("goal") or item.get("patrol_sid"):
                    goal = "查看 Goal"
                elif not item["closed_at"]:
                    goal = "新建 Goal"

        # Move overflow into the detail line on narrow screens.
        if self.saved_tree:
            if goal and narrow:
                detail = "Esc 返回原树 · " + detail
            else:
                keys.insert(0, "[b]Esc[/] 返回原树")
        if goal:
            if narrow and item["pinned"]:
                detail = f"g {goal} · {detail}"
            else:
                keys.append(f"[b]g[/] {goal}")
        keys.extend(("[b]Tab[/] 切换   [b]q[/] 退出", hint))
        return detail, "   ".join(keys)

    def details(self):
        item = self.current
        width = self.size.width
        narrow = width < 55
        if self.search.display:
            command = "重新打开" if item and item["closed_at"] else "接入"
            keys = f"↑↓ 选择   Ctrl+R 记录   Enter {command}   Esc 取消"
            detail = item["name"] if item else "正在按名称搜索"
            if item and item["terminal"] == "attached":
                detail = "Enter 将接管输入 · " + detail
            elif not item and self.search_lost:
                detail = "原会话已不在结果中，请用 ↑↓ 重新选择或修改搜索词"
                keys = "↑↓ 重新选择   Esc 取消"
        elif self.page == "agents":
            detail, keys = self.agent_footer(item, narrow)
        else:
            hint = "Enter 核对   x 取消" if item else "↑↓ 选择"
            keys = f"[b]Tab[/] 切换   [b]q[/] 退出   {hint}"
            detail = "原定时已不在列表，请重新选择" if self.data["timers"] else ""
            if item:
                due = timer_due(item, "%m-%d %H:%M:%S")
                count = "心跳" if item["remaining"] is None else f"剩{item['remaining']}次"
                repeat = f"每{duration(item['seconds'])} · {count}"
                detail = f"{item['name']} · {repeat}" if narrow else f"{due} · {repeat} · {item['body']}"
        if not self.online and not (self.search.display and self.search_lost):
            detail = "正在连接本目录的 Web 服务…"
        if self.page == "agents":
            keys = shortcut_lines(keys, width)
        elif width < 36:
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
                Prompt("新建会话", [("Agent 名称", "")], "创建"),
                lambda name: self.request("create", name=name),
            )

    def action_rename(self):
        a = self.current
        if self.page == "agents" and a:
            self.ask(
                Prompt("重命名会话", [("新名称", a["name"])]),
                lambda new: self.request("rename", sid=a["sid"], name=a["name"], new_name=new),
            )

    def action_pin(self):
        a = self.current
        if self.page == "agents" and a:
            self.request("pin", sid=a["sid"], pinned=not a["pinned"])

    def action_fork(self):
        if self.page == "agents" and (agent := self.current):
            self.request("fork_points", sid=agent["sid"])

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
            Prompt(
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
            Prompt(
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

        def done(timer_id):
            if timer_id:
                self.selected["timers"] = timer_id
                self.notify("定时消息已创建，按 Tab 查看")
            self.draw()
            self.poll()

        self.push_screen(TimerForm(a), done)

    def show_timer(self, *, cancel=False):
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
                Prompt(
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
