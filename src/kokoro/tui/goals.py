"""Create and manage a decision twin's Goal through the existing Space API."""

import asyncio
import json
import time
import uuid
from http.client import HTTPException

from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Static

from kokoro.tui.attach import ApiError


def goal_progress(goal):
    if not goal:
        return ""
    return " 待核实" if goal.get("incomplete") else f" {goal['done']}/{goal['count']}"


def goal_status(agent):
    goal = agent["goal"]
    if agent["closed_at"]:
        return "已关闭"
    if goal.get("incomplete"):
        return "验收数据"
    if goal["done"] >= goal["count"]:
        return "已达成"
    return "已暂停" if goal["paused"] else "推进中"


class GoalFeedback(VerticalScroll):
    """Long server messages must leave the controls visible on small terminals."""

    DEFAULT_CSS = """
    GoalFeedback { height: auto; max-height: 4; color: #eacd87; }
    GoalFeedback:focus { background: #41385e; }
    """

    def allow_focus(self):
        return self.allow_vertical_scroll


class GoalForm(ModalScreen):
    BINDINGS = (("escape", "back", "返回"),)
    DEFAULT_CSS = """
    GoalForm { align: center middle; background: #080a10 75%; }
    #goal-form {
        width: 60; max-width: 96%; height: 17; max-height: 100%;
        border: round #9987ee; padding: 0 1; background: #1d1f29;
    }
    #goal-form VerticalScroll { scrollbar-size-vertical: 1; }
    #goal-source { color: #d5ccff; text-style: bold; margin-bottom: 1; }
    #goal-form Horizontal { height: 1; }
    #goal-form Horizontal Static { width: 10; color: #afb5c9; }
    #goal-form Input { width: 1fr; background: #292c39; }
    #goal-form Input:focus, #goal-form Checkbox:focus { background: #41385e; }
    #goal-form Checkbox { background: #1d1f29; }
    #goal-form Checkbox:focus > .toggle--label { background: #41385e; }
    #goal-watch { margin-top: 1; }
    #goal-form GoalFeedback { margin-bottom: 1; }
    #goal-form Button { width: 100%; background: #6957cb; }
    #goal-help { text-align: center; color: #b1aec9; }
    """

    def __init__(self, agent, patrol):
        super().__init__()
        self.source = agent
        self.patrol = patrol
        self.sending = False
        self.request_ids = {}
        self.invalid = None
        self.hint = "创建即启动，达标后停止派工。"
        if not patrol:
            self.hint = "创建即启动。当前后台不支持巡检。"

    def compose(self):
        with Vertical(id="goal-form"):
            yield Static(f"新建 KoKoRo Goal · {self.source['name']}", id="goal-source", markup=False)
            with VerticalScroll(id="goal-fields", can_focus=False):
                for key, label, value, example in (
                    ("objective", "目标", "", "必填，最多 1000 字"),
                    ("focus", "重点", "", "选填，最多 500 字"),
                    ("count", "成果数量", "1", "1–100"),
                    ("name", "分身名称", "", "留空将请主 Agent 取名"),
                ):
                    with Horizontal():
                        yield Static(label)
                        yield Input(value, placeholder=example, id=f"goal-{key}", compact=True)
                if self.patrol:
                    yield Checkbox("独立巡检 · 开", True, compact=True, id="goal-watch")
                    with Horizontal(id="goal-interval"):
                        yield Static("间隔(分)")
                        yield Input("30", placeholder="1–525600 分钟", id="goal-minutes", compact=True)
                    yield Checkbox("按需联网调研 · 开", True, compact=True, id="goal-search")
            with GoalFeedback():
                yield Static(self.hint, id="goal-note", markup=False)
            yield Button("创建并启动 Goal", compact=True)
            keys = "Tab 换项   空格 开关   Esc 返回" if self.patrol else "Tab 换项   Esc 返回"
            yield Static(keys, id="goal-help")

    def on_mount(self):
        self.query_one(Input).focus()

    def action_back(self):
        if not self.sending:
            self.dismiss(None)

    def on_input_submitted(self):
        self.focus_next()

    def on_input_changed(self, event):
        if self.invalid is event.input:
            self.invalid = None
            self.query_one("#goal-note", Static).update(self.hint)

    def on_checkbox_changed(self, event):
        watch = event.checkbox.id == "goal-watch"
        label = "独立巡检" if watch else "按需联网调研"
        event.checkbox.label = label + (" · 开" if event.value else " · 关")
        if watch:
            self.query_one("#goal-interval").display = event.value
            self.query_one("#goal-search").display = event.value
            self.query_one("#goal-note", Static).update(self.hint)

    def on_button_pressed(self):
        if self.sending or self.query_one(Button).disabled:
            return
        note = self.query_one("#goal-note", Static)
        objective, focus, count, name, *minutes = self.query(Input)

        def invalid(field, message):
            self.invalid = field
            note.update(message)
            field.focus()

        target = objective.value.strip()
        if not 1 <= len(target) <= 1000:
            return invalid(objective, "请填写 1–1000 字的目标")
        if len(focus.value.strip()) > 500:
            return invalid(focus, "重点最多 500 字")
        n = count.value.strip()
        if not n.isdecimal() or len(n) > 3 or not 1 <= int(n) <= 100:
            return invalid(count, "成果数量应为 1–100 的整数")
        goal = {"objective": target, "focus": focus.value.strip(), "count": int(n)}
        if self.patrol and self.query_one("#goal-watch", Checkbox).value:
            delay = minutes[0].value.strip()
            if not delay.isdecimal() or len(delay) > 6 or not 1 <= int(delay) <= 525600:
                return invalid(minutes[0], "巡检间隔应为 1–525600 的整数分钟")
            goal["patrol"] = {
                "minutes": int(delay), "search": self.query_one("#goal-search", Checkbox).value,
            }
        self.sending = True
        self.query_one("#goal-fields").disabled = self.query_one(Button).disabled = True
        note.update("正在创建…")
        self.run_worker(self.create_goal(name.value.strip(), goal))

    async def create_goal(self, name, goal):
        # Space identifies a replay by the first message ID, without comparing
        # Goal settings. Reuse it only for this form's exact normalized payload.
        fields = {"sid": self.source["sid"], "name": name, "goal": goal}
        key = json.dumps(fields, ensure_ascii=False, sort_keys=True)
        request_id = self.request_ids.setdefault(key, uuid.uuid4().hex)
        try:
            async with self.app.lock:
                result = await asyncio.to_thread(self.app.api, "decision", **fields, request_id=request_id)
            sid = result.get("sid") if isinstance(result, dict) else None
            if not isinstance(sid, str) or not sid.strip() or result.get("decision_sid") != fields["sid"]:
                raise ValueError("未收到对应的分身编号")
            saved = result.get("goal")
            if isinstance(saved, str):
                saved = json.loads(saved)
            if not isinstance(saved, dict) or any(saved.get(k) != goal[k] for k in ("objective", "focus", "count")):
                raise ValueError("返回的目标与提交内容不符")
            watch = saved.get("patrol")
            if isinstance(watch, dict):
                watch = {k: watch.get(k) for k in ("minutes", "search")}
            if watch != goal.get("patrol"):
                raise ValueError("返回的巡检设置与提交内容不符")
        except (ValueError, OSError, HTTPException) as exc:
            note = self.query_one("#goal-note", Static)
            button = self.query_one(Button)
            self.query_one("#goal-fields").disabled = button.disabled = False
            if isinstance(exc, ApiError) and exc.code in ("invalid_request", "conflict", "session_missing"):
                note.update(str(exc))
                self.invalid = self.query_one("#goal-name", Input)
                self.invalid.focus()
            else:
                self.hint = "结果待核对。原样重试可去重，改动后按新请求提交。"
                note.update(f"{self.hint}\n{exc}")
                button.label = "重试或提交修改"
                button.focus()
            return
        finally:
            self.sending = False
        self.dismiss(sid)


class GoalDetails(ModalScreen):
    BINDINGS = (
        ("escape", "back", "返回"),
        ("p", "change('goal-pause')", "暂停"),
        ("r", "change('goal-resume')", "恢复"),
        ("c", "change('goal-check')", "立即巡检"),
    )
    DEFAULT_CSS = """
    GoalDetails { align: center middle; background: #080a10 75%; }
    #goal-panel {
        width: 72; max-width: 96%; height: 20; max-height: 100%; border: round #9987ee;
        padding: 0 1; background: #1d1f29;
    }
    #goal-panel VerticalScroll { scrollbar-size-vertical: 1; }
    #goal-progress { color: #d5ccff; text-style: bold; margin-bottom: 1; }
    #goal-patrol { color: #83debc; margin: 1 0; }
    #goal-keys { color: #d5ccff; background: #29273c; }
    """

    def __init__(self, agent):
        super().__init__()
        self.origin = agent["sid"]
        self.sid = agent.get("patrol_sid") or self.origin
        self.goal = self.summary = None
        self.actions = {}
        self.busy = self.pending = None

    def compose(self):
        with Vertical(id="goal-panel"):
            yield Static("Goal · 正在读取…", id="goal-progress", markup=False)
            with VerticalScroll():
                yield Static(id="goal-info", markup=False)
                yield Static(id="goal-patrol", markup=False)
                yield Static(id="goal-evidence", markup=False)
            with GoalFeedback():
                yield Static(id="goal-status", markup=False)
            yield Static("Esc 返回", id="goal-keys", markup=False)

    def on_mount(self):
        self.query_one(VerticalScroll).focus()
        self.set_interval(1.5, self.poll)
        self.poll()

    def action_back(self):
        if self.busy in (None, "list"):
            self.dismiss()

    def action_change(self, action):
        if action in self.actions:
            if self.busy == "list":
                # Recheck availability against the incoming snapshot before writing.
                self.pending = self.pending or action
            else:
                self.poll(action)

    def poll(self, action=None):
        if self.is_current and not self.busy and not isinstance(self.focused, GoalFeedback):
            self.busy = action or "list"
            if action:
                self.query_one("#goal-status", Static).update("正在提交…")
            self.run_worker(self.refresh_goal(action))

    def member(self, data):
        lead = next((a for a in data["agents"] if a["sid"] == self.sid), None)
        if not lead or not lead.get("goal"):
            raise ValueError("原 Goal 已移除")
        return lead

    async def refresh_goal(self, action):
        try:
            async with self.app.lock:
                if action:
                    await asyncio.to_thread(self.app.api, action, sid=self.sid)
                # Only the snapshot has objective and evidence. Avoid fetching
                # the conversation again while the list summary is unchanged.
                if self.summary:
                    data = await asyncio.to_thread(self.app.api, "list")
                    lead = self.member(data)
                changed = not self.summary or lead["goal"] != self.summary
                if changed:
                    data = await asyncio.to_thread(self.app.api, "state", sid=self.sid)
                    lead = self.member(data)
                    if data.get("selected") != lead["name"] or not data.get("goal"):
                        raise ValueError("无法核对原 Goal")
                    self.goal, self.summary = data["goal"], lead["goal"]
            if self.is_current:
                self.draw(data, lead, changed)
        except (OSError, ValueError, HTTPException) as exc:
            if self.is_current:
                self.actions.clear()
                self.summary = None
                self.query_one("#goal-keys", Static).update("Esc 返回")
                self.query_one("#goal-status", Static).update(f"状态待核对 · {exc}")
        finally:
            self.busy = None
            if self.pending:
                pending, self.pending = self.pending, None
                self.action_change(pending)

    def patrol_info(self, data, active):
        watch = self.goal.get("patrol")
        watcher = watch and next(
            (a for a in data["agents"] if a["sid"] == watch["sid"] and a.get("patrol_sid") == self.sid),
            None,
        )
        if self.origin != self.sid and (not watcher or watcher["sid"] != self.origin):
            raise ValueError("巡检关系已变化，请重新选择")
        if not watcher:
            return "巡检员已移除" if watch else "巡检  未启用"
        due, state = watcher.get("patrol_due"), watcher["state"]
        if watcher["closed_at"]:
            label = "已关闭"
        elif not due or not active:
            label = "已停止"
        elif state == "unknown":
            label = "待核对"
        elif watcher["queued"] or state == "queued":
            label = "排队中"
        elif watcher.get("active_id") or state in ("sending", "running", "waiting"):
            label = "巡检中"
        else:
            label = "下次 " + time.strftime("%m-%d %H:%M", time.localtime(due))
            if data.get("supports_patrol"):
                self.actions["goal-check"] = "c 立即巡检"
        search = "按需联网调研" if watch["search"] else "不联网调研"
        return f"巡检  {watcher['name']} · {label}\n每 {watch['minutes']} 分钟 · {search}"

    def draw(self, data, lead, changed):
        if lead["goal"].get("incomplete"):
            self.actions.clear()
            for field in ("info", "patrol", "evidence"):
                self.query_one("#goal-" + field, Static).update("")
            self.query_one("#goal-progress", Static).update("Goal · 验收数据待核实")
            self.query_one("#goal-status", Static).update("记录缺失、无效或重复，暂不能操作。")
            self.query_one("#goal-keys", Static).update("Esc 返回")
            return
        g = self.goal
        done = len(g["accepted"])
        complete = done >= g["count"]
        self.actions.clear()
        if not complete and not lead["closed_at"]:
            if g["paused"]:
                self.actions["goal-resume"] = "r 恢复"
            else:
                self.actions["goal-pause"] = "p 暂停"
        patrol = self.patrol_info(data, "goal-pause" in self.actions)
        self.query_one("#goal-progress", Static).update(f"Goal · {goal_status(lead)}   已验收 {done}/{g['count']}")
        self.query_one("#goal-info", Static).update(
            f"分身  {lead['name']}   主 Agent  {lead.get('decision_name') or '已移除'}\n"
            f"目标  {g['objective']}\n重点  {g['focus'] or '按目标判断'}"
        )
        self.query_one("#goal-patrol", Static).update(patrol)
        if changed:
            records = [f"{i}. {a['title']}\n   {a['evidence']}" for i, a in enumerate(g["accepted"], 1)]
            self.query_one("#goal-evidence", Static).update(
                "已验收成果与依据\n" + "\n".join(records) if records else "暂无验收记录"
            )
        note = "暂停后停止新派工，已派任务继续。" if self.actions else ""
        self.query_one("#goal-status", Static).update(note)
        keys = [*self.actions.values(), "↑↓ 滚动", "Esc 返回"]
        self.query_one("#goal-keys", Static).update("   ".join(keys))
