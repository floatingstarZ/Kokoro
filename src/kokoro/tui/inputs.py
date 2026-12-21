"""Textual inputs shared by dashboard dialogs, timers and history search."""

from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static


class Dialog(ModalScreen):
    BINDINGS = [("escape", "dismiss", "返回")]

    submit_on_enter = True
    sending = False

    def on_mount(self):
        self.query_one(Input if self.query(Input) else Button).focus()

    def on_input_submitted(self, event):
        if self.submit_on_enter and event.input is list(self.query(Input))[-1]:
            self.on_button_pressed()
        else:
            self.focus_next()

    def action_dismiss(self):
        if not self.sending:
            self.dismiss(None)


class Prompt(Dialog):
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

    def on_button_pressed(self):
        values = [field.value.strip() for field in self.query(Input)]
        if not all(values):
            return self.notify("请填写所有字段", severity="warning")
        if self.points:
            values.append(self.query_one(Select).value)
        self.dismiss(values)


class TaskForm(Dialog):
    """Keep form values and focus the field that needs correction."""

    def __init__(self, hint, note_id):
        super().__init__()
        self.hint = hint
        self.note = Static(hint, id=note_id, markup=False)
        self.invalid_field = None

    def invalid(self, field, message):
        self.invalid_field = field
        self.note.update(message)
        field.focus()

    def on_input_changed(self, event):
        if event.input is self.invalid_field:
            self.invalid_field = None
            self.note.update(self.hint)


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
