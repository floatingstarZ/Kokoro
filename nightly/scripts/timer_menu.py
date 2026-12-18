"""Local timer editor. Both the CLI and the menu share RuleStore."""

import re
import time
import uuid

from runner_rules import RuleStore


def periodic(spec, message, count, identifier=None):
    match = re.fullmatch(r"([0-9]+)([smh])", spec)
    if not match or not count.isdecimal():
        raise ValueError("格式示例：20m 3 检查测试进度")
    seconds = int(match[1]) * {"s": 1, "m": 60, "h": 3600}[match[2]]
    return {
        "id": identifier or "timer-" + uuid.uuid4().hex[:8],
        "trigger": {"type": "interval", "seconds": seconds},
        "delivery": "auto_when_ready",
        "message": message,
        "max_events": int(count),
        "cooldown_seconds": 0,
        "coalesce": True,
        "while_attached": True,
        "target": "parent",
        "observe": "parent",
    }


def describe_trigger(trigger):
    kind = trigger["type"]
    if kind == "process_exited":
        return "异常退出"
    if kind not in ("interval", "idle_for"):
        return kind
    seconds = trigger["seconds"]
    for unit, value in (("h", 3600), ("m", 60), ("s", 1)):
        if unit == "s" or seconds % value == 0:
            label = "每" if kind == "interval" else "空闲"
            return f"{label}{seconds / value:g}{unit}"


def timers(session, text=""):
    store = RuleStore(session.store.root)
    sid = session.manifest.get("upper_parent_sid") or session.sid
    fields = text.strip().split(maxsplit=2)
    queued = {
        r["rule_id"] for r in store.receipts(pending=True) if r["owner"] == sid and r["status"] == "queued"
    }
    notice = ""
    if fields:
        if fields == ["cancel"]:
            ids = [
                r["id"]
                for r in store.rules(sid)
                if r["rule"]["trigger"]["type"] == "interval"
                and r["rule"]["enabled"]
                and (r["count"] < r["rule"]["max_events"] or r["id"] in queued)
            ]
            if len(ids) != 1:
                raise ValueError("请指定要取消的定时器 ID")
            fields.append(ids[0])
        if len(fields) == 2 and fields[0] == "restart":
            store.recovery(sid, fields[1])
            notice = "已更新异常恢复设置"
        elif len(fields) == 2 and fields[0] in ("pause", "resume", "delete", "cancel"):
            op, identifier = fields
            store.change(sid, identifier, "delete" if op == "cancel" else op)
            notice = f"{identifier} · {op}"
        elif len(fields) == 3:
            spec, count, msg = fields
            result = store.apply(sid, periodic(spec, msg, count))
            notice = f"已保存 {result['rule']['id']} · 工作会话空闲时发送，无需断开"
        else:
            raise ValueError("请填写间隔、次数和消息，或输入 pause / resume / cancel 加规则 ID")
    owner = store.sessions.get(sid)
    rows = [f"工作会话  {owner.manifest['name']}  ·  {sid[:8]}"]
    # Keep active rules near the prompt, even with a long history.
    rules = store.rules(sid)
    for row in sorted(
        rules,
        key=lambda r: r["rule"]["enabled"] and (r["count"] < r["rule"]["max_events"] or r["id"] in queued),
    ):
        rule = row["rule"]
        due = time.strftime("%H:%M:%S", time.localtime(row["next_due"])) if row["next_due"] else "监听中"
        status = (
            "已暂停" if not rule["enabled"] else "已达上限" if row["count"] >= rule["max_events"] else due
        )
        if row["id"] in queued:
            status = "排队中"
        target = "工作会话" if rule["target"] == sid else rule["target"][:8]
        action = "仅记录" if rule["delivery"] == "notify" else target
        rows.append(
            f"{row['id']}  {describe_trigger(rule['trigger'])}  {action}  {status}  {row['count']}/{rule['max_events']}  {rule['message'][:48]}"
        )
    if len(rows) == 1:
        rows.append("暂无规则")
    last = store.latest_receipt(sid)
    if last:
        label = last["rule_id"] or "手动"
        rows.append(f"最近回执  {label}  {last['status']}  {last['reason'] or last['native_turn'] or ''}")
    return [
        *rows,
        notice,
        "新建  20m 3 检查测试进度   ·   单位 s / m / h",
        "管理  pause ID  /  resume ID  /  cancel [ID]  ·  restart 1 / off",
    ]
