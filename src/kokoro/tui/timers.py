"""Keyboard flows for scheduling and inspecting a single timer."""

import asyncio
import time
import uuid
from http.client import HTTPException

from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from kokoro.tui.attach import ApiError
from kokoro.tui.dashboard import Dialog, duration, interval


class TimerForm(Dialog):
    EXAMPLE = "间隔示例  30s、5m、2h、1d"
    DEFAULT_CSS = """
    #timer-form {
        width: 56; max-width: 96%; height: auto; max-height: 100%;
        border: round #9987ee; padding: 0 1; background: #1d1f29;
    }
    #timer-target { color: #d5ccff; text-style: bold; }
    #timer-form Horizontal { height: 1; margin-top: 1; }
    #timer-form Horizontal Static { width: 6; color: #afb5c9; }
    #timer-form Input { width: 1fr; background: #292c39; }
    #timer-form Input:focus { background: #41385e; }
    #timer-note { color: #eacd87; margin: 1 0; }
    #timer-form Button { width: 100%; background: #6957cb; }
    """

    def __init__(self, agent):
        super().__init__(
            f"定时发送给 {agent['name']}", [("间隔", "5m"), ("次数", "1"), ("正文", "")]
        )
        self.sid = agent["sid"]
        self.invalid_field = None
        self.sending = False

    def compose(self):
        with VerticalScroll(id="timer-form"):
            yield Static(self.heading, id="timer-target", markup=False)
            for label, initial in self.fields:
                with Horizontal():
                    yield Static(label)
                    yield Input(initial, placeholder=label, compact=True)
            yield Static(self.EXAMPLE, id="timer-note", markup=False)
            yield Button("创建定时消息", compact=True)
            yield Static("Tab 切换   Esc 返回", id="cancel")

    def on_input_changed(self, event):
        if event.input is self.invalid_field:
            self.invalid_field = None
            self.query_one("#timer-note", Static).update(self.EXAMPLE)

    def action_dismiss(self):
        if not self.sending:
            self.dismiss(None)

    def on_button_pressed(self, event=None):
        # Dialog also calls this directly on Enter in the final input.
        if event:
            event.prevent_default()
        button = self.query_one(Button)
        if button.disabled:
            return
        delay, count, body = self.query(Input)
        note = self.query_one("#timer-note", Static)

        def invalid(field, message):
            self.invalid_field = field
            note.update(message)
            field.focus()

        try:
            seconds = interval(delay.value)
        except ValueError as exc:
            return invalid(delay, str(exc))
        n = count.value.strip()
        if not n.isdecimal() or len(n) > 4 or not 1 <= int(n) <= 1000:
            return invalid(count, "次数应为 1 到 1000 的整数")
        text = body.value.strip()
        if not 1 <= len(text) <= 50000:
            return invalid(body, "正文请输入 1–50000 个字符")
        self.sending = True
        button.disabled = True
        self.query(Input).set(disabled=True)
        note.update("正在创建，请稍候…")
        self.run_worker(self.create_timer(seconds, int(n), text))

    async def create_timer(self, seconds, count, text):
        note = self.query_one("#timer-note", Static)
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
                note.update(str(exc))
                self.query(Input).set(disabled=False)
                self.query_one(Button).disabled = False
                self.query_one(Input).focus()
            else:
                # A lost receipt doesn't mean the timer wasn't persisted.
                note.update(f"结果待核对，Esc 返回后按 Tab 查看。\n{exc}")
            return
        finally:
            self.sending = False
        self.dismiss(timer_id)


class TimerDetails(ModalScreen):
    BINDINGS = (("escape", "dismiss", "返回"), ("enter", "accept", "确认"))
    DEFAULT_CSS = """
    TimerDetails { align: center middle; background: #080a10 75%; }
    #timer-panel {
        width: 68; max-width: 96%; height: 85%; border: round #9987ee;
        padding: 0 1; background: #1d1f29;
    }
    #timer-panel VerticalScroll { scrollbar-size-vertical: 1; }
    #timer-heading { color: #d5ccff; text-style: bold; margin-bottom: 1; }
    #timer-keys { color: #d5ccff; background: #29273c; }
    #timer-panel Button { width: 100%; background: #a73549; }
    #timer-panel.danger { border: round #ff928d; }
    #timer-panel.danger #timer-heading { color: #ff928d; }
    """

    def __init__(self, timer, *, cancel=False):
        super().__init__()
        self.timer = timer
        self.cancel = cancel

    def compose(self):
        row = self.timer
        due = (
            "已暂停"
            if row["paused"]
            else time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row["due"]))
        )
        title = "取消这条定时消息？" if self.cancel else "定时消息 · 只读"
        with Vertical(id="timer-panel", classes="danger" if self.cancel else ""):
            yield Static(title, id="timer-heading")
            with VerticalScroll():
                yield Static(
                    f"目标  {row['name']}\n下次  {due}\n"
                    f"每 {duration(row['seconds'])}  ·  剩余 {row['remaining']} 次\n\n"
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
