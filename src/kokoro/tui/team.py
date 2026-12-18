"""Read-only team view. The screen owns its timer and all detail requests."""

import asyncio
from collections import Counter, defaultdict

from rich.text import Text
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from kokoro.tui.dashboard import STATES, agent_tree, line

TASK = {key: value[0] for key, value in STATES.items()}
TASK.update(completed="已完成", cancelled="已取消", unknown="未知", unconfirmed="未确认")


def delivery(row):
    state = row.get("state")
    if state in ("running", "completed", "interrupted") or state == "failed" and row.get("started"):
        return "已接收"
    return {"queued": "排队", "sending": "发送中", "cancelled": "已取消"}.get(state, "未知")


def receipt(row, replies):
    if row.get("reply_to"):
        return delivery(row)
    if replies:
        states = {delivery(r) for r in replies}
        return states.pop() if len(states) == 1 else "多条回信"
    if row.get("return_result") == 0:
        return "无需回传"
    if (
        row.get("return_result") != 1
        or row.get("state") not in TASK
        or row.get("state") in ("unknown", "unconfirmed")
    ):
        return "未知"
    return "已取消" if row["state"] == "cancelled" else "未回"


class Team(ModalScreen):
    BINDINGS = [
        ("escape", "back", "返回"),
        ("left", "jump('parent')", "原委托"),
        ("right", "jump('reply')", "回信"),
        ("s", "locate('sender_sid')", "发送方"),
        ("g", "locate('target_sid')", "接收方"),
        ("enter", "open", "详情"),
        ("tab", "members", "成员"),
    ]

    def __init__(self, sid):
        super().__init__()
        self.root = sid
        self.members = {}
        self.messages = {}
        self.replies = defaultdict(list)
        self.show_members = False
        self.positions = {False: None, True: None}
        self.detail_id = None
        self.busy = False
        self.snapshot = None

    def compose(self):
        yield Static("团队观察台 · 正在读取…", id="team-title", markup=False)
        yield Static(id="team-summary", markup=False)
        yield Static(id="team-columns")
        yield OptionList(id="team-list")
        yield Static(id="team-empty", markup=False)
        with VerticalScroll(id="team-body"):
            yield Static(id="team-text", markup=False)
        yield Static(id="team-status", markup=False)
        yield Static(id="team-keys", markup=False)

    def on_mount(self):
        self.rows = self.query_one(OptionList)
        self.body = self.query_one(VerticalScroll)
        self.body.display = False
        self.query_one("#team-empty").display = False
        self.rows.focus()
        self.set_interval(1.5, self.poll)
        self.poll()

    @property
    def selected(self):
        option = self.rows.highlighted_option
        return option.id if option else None

    def poll(self):
        if not self.busy and self.is_current:
            self.busy = True
            self.run_worker(self.refresh_team())

    async def refresh_team(self):
        detail = self.detail_id
        try:
            data = await asyncio.to_thread(
                self.app.api,
                "team",
                sid=self.root,
                selected=self.positions[False] if self.show_members else self.selected,
                detail=bool(detail),
            )
            if not self.is_current:
                return
            self.query_one("#team-status", Static).update(
                "组内最近 40 条及未结束、选中和关联消息 · 仅含有 SID 的投递"
            )
            if not data.get("members"):
                self.app.notify("负责人已关闭或移除", severity="warning")
                self.dismiss()
                return
            if data != self.snapshot:
                self.snapshot = data
                self.members = {a["sid"]: a for a in data["members"]}
                self.messages = {m["id"]: m for m in data["messages"]}
                self.replies.clear()
                for m in self.messages.values():
                    if m.get("reply_to"):
                        self.replies[m["reply_to"]].append(m)
                self.draw()
        except (OSError, ValueError) as exc:
            if self.is_current:
                self.query_one("#team-status", Static).update(f"刷新失败 · {exc} · 当前内容可能过期，Esc 返回")
        finally:
            self.busy = False
            if detail != self.detail_id and self.is_current:
                self.poll()

    def on_resize(self):
        if self.snapshot:
            self.draw()

    def member_name(self, sid):
        return self.members[sid]["name"]

    def route(self, m):
        return self.member_name(m["sender_sid"]) + " → " + self.member_name(m["target_sid"])

    def draw(self, *, switching=False):
        width = max(35, self.size.width - 5)
        waiting = []
        for m in self.messages.values():
            if m.get("reply_to"):
                if m.get("state") in ("queued", "sending"):
                    waiting.append(
                        self.member_name(m["target_sid"]) + " 等 " + self.member_name(m["sender_sid"])
                    )
            elif (
                m.get("return_result")
                and m.get("state") in ("queued", "sending", "running")
                and not self.replies[m["id"]]
            ):
                waiting.append(self.member_name(m["sender_sid"]) + " 等 " + self.member_name(m["target_sid"]))
        self.query_one("#team-title", Static).update(
            f"团队观察台  /  {self.member_name(self.root)}    {len(self.members)} 人   {len(self.messages)} 条消息"
        )
        counts = Counter(waiting)
        summary = "  ·  ".join(pair if n == 1 else f"{pair} × {n}" for pair, n in counts.items())
        self.query_one("#team-summary", Static).update(
            f"待回信 {len(waiting)}   {summary}" if waiting else "当前没有待回信的任务"
        )
        options = []
        if self.show_members:
            header = "成员层级"
            agents = [dict(a, pinned=False, closed_at=None) for a in self.members.values()]
            for a, path, _ in agent_tree(agents, set(), self.root):
                options.append(Option(Text(path + ("巡检 · " if a.get("patrol_sid") else "") + a["name"]), id=a["sid"]))
        else:
            route = min(34, width // 3)

            short = 8 if width >= 70 else 0

            def cells(kind, key, pair, state, status, text, color=""):
                return line(
                    (kind, 6, "#c2b8ff"),
                    (key[:6], short, "#a7adbf"),
                    (pair, route, "bold"),
                    (state, 9, ""),
                    (status, 11, color),
                    (text, width - route - 26 - short, ""),
                )

            header = cells("类型", "ID", "发送方 → 接收方", "执行", "回信", "内容")
            for key, m in self.messages.items():
                status = receipt(m, self.replies[key])
                color = "#83debc" if status == "已接收" else "#eacd87" if status != "无需回传" else "#a7adbf"
                content = cells(
                    "回信" if m.get("reply_to") else "委托",
                    key,
                    self.route(m),
                    TASK.get(m.get("state"), "未知"),
                    status,
                    m.get("preview") or "（空）",
                    color,
                )
                options.append(Option(content, id=key))
        self.query_one("#team-columns", Static).update(header)
        key = self.positions[self.show_members] if switching else self.selected
        ids = [o.id for o in options]
        self.rows.set_options(options)
        if ids:
            self.rows.highlighted = ids.index(key) if key in ids else 0
        if self.detail_id and self.detail_id not in self.messages:
            self.detail_id = None
            self.app.notify("该消息已离开团队", severity="warning")
        empty = self.query_one("#team-empty", Static)
        empty.display = not options
        empty.update("暂无组内委托或回信")
        self.rows.display = bool(options) and not self.detail_id
        self.body.display = bool(self.detail_id)
        self.query_one("#team-columns").display = not self.detail_id
        if self.detail_id:
            self.draw_detail()
            self.body.focus()
            keys = "↑↓ 滚动   Enter/Esc 返回列表"
        elif self.show_members:
            keys = "↑↓ 选择   Enter 定位会话   Tab 消息   Esc 返回原树"
        else:
            keys = "↑↓ 选择   Enter 详情   Tab 成员   Esc 返回原树"
        if not self.detail_id and options:
            self.rows.focus()
        if not self.show_members:
            keys += "\n← 原委托   → 回信   s 发送方会话   g 接收方会话"
        self.query_one("#team-keys", Static).update(keys)

    def draw_detail(self):
        key = self.detail_id
        m = self.messages[key]
        detail = self.snapshot.get("detail") or {}
        lines = [
            self.route(m),
            f"{'回信' if m.get('reply_to') else '委托'} ID  {key}",
            "执行  " + TASK.get(m.get("state"), "未知") + "    回信  " + receipt(m, self.replies[key]),
        ]
        if m.get("reply_to"):
            lines.append("原委托  " + m["reply_to"])
        for r in self.replies[key]:
            lines.append(f"回信  {r['id']}   {delivery(r)}")
        if detail.get("id") == key:
            lines.extend(
                (
                    "\n正文",
                    detail.get("body") or "（空）",
                    "\n执行结果",
                    detail.get("output") or "（暂无结果）",
                )
            )
        else:
            lines.append("正在读取详情…")
        self.query_one("#team-text", Static).update("\n".join(lines))

    def action_back(self):
        if self.detail_id:
            self.detail_id = None
            self.draw()
        else:
            self.dismiss()

    def action_members(self):
        if self.snapshot and not self.detail_id:
            self.positions[self.show_members] = self.selected
            self.show_members = not self.show_members
            self.draw(switching=True)

    def on_option_list_option_selected(self, event):
        event.stop()
        if event.option is self.rows.highlighted_option:
            self.action_open()

    def action_open(self):
        if self.detail_id:
            self.action_back()
        elif self.selected:
            if self.show_members:
                self.locate(self.selected)
            else:
                self.detail_id = self.selected
                self.body.scroll_home(animate=False)
                self.draw()
                self.poll()

    def action_jump(self, direction):
        if self.show_members or not self.selected:
            return
        key = self.selected
        if direction == "parent":
            target = self.messages[key].get("reply_to")
        else:
            replies = self.replies[key]
            target = replies[0]["id"] if replies else None
        if target not in self.messages:
            self.app.notify("没有可跳转的关联消息")
            return
        self.rows.highlighted = list(self.messages).index(target)
        if self.detail_id:
            self.detail_id = target
            self.body.scroll_home(animate=False)
            self.draw()
            self.poll()

    def action_locate(self, field):
        if not self.show_members and self.selected:
            self.locate(self.messages[self.selected][field])

    def locate(self, sid):
        # The tree is paused behind this screen. Check the exact SID again.
        self.run_worker(self.refresh_tree(sid), exclusive=True, group="locate")

    async def refresh_tree(self, sid):
        try:
            data = await asyncio.to_thread(self.app.api, "list")
        except (OSError, ValueError) as exc:
            self.app.notify(f"无法读取会话 · {exc}", markup=False)
            return
        if self.is_current:
            self.app.data = data
            self.dismiss(sid)
