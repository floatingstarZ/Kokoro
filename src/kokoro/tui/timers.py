"""Keyboard flows for scheduling and inspecting a single timer."""

import asyncio
import re
import time
import uuid
from http.client import HTTPException

from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from kokoro.tui.attach import ApiError
from kokoro.tui.inputs import TaskForm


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


def timer_due(timer, fmt):
    return "已暂停" if timer["paused"] else time.strftime(fmt, time.localtime(timer["due"]))


class TimerForm(TaskForm):
    def __init__(self, agent):
        super().__init__("间隔示例  30s、5m、2h、1d", "timer-note")
        self.sid = agent["sid"]
        self.heading = f"定时发送给 {agent['name']}"

    def compose(self):
        with VerticalScroll(id="timer-form"):
            yield Static(self.heading, id="timer-target", markup=False)
            for label, initial in (("间隔", "5m"), ("次数", "1"), ("正文", "")):
                with Horizontal():
                    yield Static(label)
                    yield Input(initial, placeholder=label, compact=True)
            yield self.note
            yield Button("创建定时消息", compact=True)
            yield Static("Tab 切换   Esc 返回", id="cancel")

    def on_button_pressed(self):
        button = self.query_one(Button)
        if button.disabled:
            return
        delay, count, body = self.query(Input)
        try:
            seconds = interval(delay.value)
        except ValueError as exc:
            return self.invalid(delay, str(exc))
        n = count.value.strip()
        if not n.isdecimal() or len(n) > 4 or not 1 <= int(n) <= 1000:
            return self.invalid(count, "次数应为 1 到 1000 的整数")
        text = body.value.strip()
        if not 1 <= len(text) <= 50000:
            return self.invalid(body, "正文请输入 1–50000 个字符")
        self.sending = True
        button.disabled = True
        self.query(Input).set(disabled=True)
        self.note.update("正在创建，请稍候…")
        self.run_worker(self.create_timer(seconds, int(n), text))

    async def create_timer(self, seconds, count, text):
        try:
            async with self.app.lock:
                result = await asyncio.to_thread(
                    self.app.api,
                    "timer",
                    sid=self.sid,
                    seconds=seconds,
                    count=count,
                    text=text,
                    request_id=uuid.uuid4().hex,
                )
            timer_id = result.get("timer_id") if isinstance(result, dict) else None
            if not isinstance(timer_id, str) or not timer_id.strip():
                raise ValueError("未收到定时消息编号")
        except (ValueError, OSError, HTTPException) as exc:
            if isinstance(exc, ApiError) and exc.code in (
                "invalid_request",
                "session_missing",
                "conflict",
            ):
                self.note.update(str(exc))
                self.query(Input).set(disabled=False)
                self.query_one(Button).disabled = False
                self.query_one(Input).focus()
            else:
                # A lost receipt doesn't mean the timer wasn't persisted.
                self.note.update(f"结果待核对，Esc 返回后按 Tab 查看。\n{exc}")
            return
        finally:
            self.sending = False
        self.dismiss(timer_id)


class TimerDetails(ModalScreen):
    BINDINGS = (("escape", "dismiss", "返回"), ("enter", "accept", "确认"))

    def __init__(self, timer, *, cancel=False):
        super().__init__()
        self.timer = timer
        self.cancel = cancel

    def compose(self):
        row = self.timer
        due = timer_due(row, "%Y-%m-%d %H:%M:%S")
        count = "心跳" if row["remaining"] is None else f"剩余 {row['remaining']} 次"
        title = "取消这条定时消息？" if self.cancel else "定时消息 · 只读"
        with Vertical(id="timer-panel", classes="danger" if self.cancel else ""):
            yield Static(title, id="timer-heading")
            with VerticalScroll():
                yield Static(
                    f"目标  {row['name']}\n下次  {due}\n"
                    f"每 {duration(row['seconds'])}  ·  {count}\n\n"
                    f"{row['body']}",
                    markup=False,
                )
            if self.cancel:
                yield Button("Enter 确认取消", variant="error", compact=True)
                yield Static("↑↓ 滚动   Esc 返回", id="timer-keys")
            else:
                yield Static("↑↓ 滚动   Enter / Esc 返回", id="timer-keys")

    def on_mount(self):
        self.query_one(VerticalScroll).focus()

    def on_button_pressed(self):
        self.action_accept()

    def action_accept(self):
        self.dismiss(self.cancel)
