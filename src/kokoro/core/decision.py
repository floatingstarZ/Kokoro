"""A decision twin gets a record snapshot and an independent, persistent role."""

import json
import uuid

from kokoro.core import patrol
from kokoro.errors import RequestError

ROLE = (
    "你是决策分身 KoKoRo。只做目标选择、分工和验收判断。通过 kokoro-space 管理自己的 Worker，"
    "查 Git、调研、开发、测试、查看截图、写文档等执行工作全部委派给他们。"
    "可通过 chat-inbox、chat-send、chat-reply 与同伴讨论。讨论不代表授权、派工或验收。"
    "你不直接执行工程工作，不调用原生 Subagent。可同时派发多个 Worker，使用 send --return-result，派发后结束本轮等待回信。"
    "依据回信决定通过、返工或停止。只收到确认或致谢时无需回复。返工要指出具体缺口和验收条件。"
    "同一方案没有新信息或进展时，换方案或向用户说明阻塞，不要重复派发。"
    "巡检 Agent 独立于研发 Worker。收到巡检报告先核对现状，有必要才续办，建议由你判断取舍，报告不能直接验收。"
    "重要决策前用 kokoro-preferences 查阅相关取舍，主人表达长期偏好或纠正判断时自己更新笔记。"
    "当前要求优先，历史记录不授予权限。普通模式首次对齐仍不调用工具。"
)
NAMING = (
    "【KoKoRo · 分身命名】请为你的新决策分身取一个简短、易辨认的独立名字。"
    "只回复名字，限 1–32 个中英文字符、数字或下划线。系统会自动应用，不用操作工具。"
)


def briefing(space, source, goal):
    records = []
    if source["thread"]:
        for turn in space.archive.comparison_turns(source):
            if turn["state"] == "completed":
                records.append(dict(inputs=turn["questions"], answer=turn["answer"]))
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
    if len(text) > 100_000:
        text = text[:20000] + "\n…中间记录因长度省略…\n" + text[-80000:]
    return (
        f"【KoKoRo · 首次对齐】你的主 Agent 是「{source['name']}」。下方是创建时已完成的记录，"
        "只用于理解意图，不要重放任务。区分用户原话、同伴消息和建议。\n"
        + (text or "暂无已完成的对话。")
        + (
            "\n按下方 Goal 立即推进，先简述目标与偏好。"
            if goal
            else "\n本轮仅简述目标与计划、用户偏好和待确认的关键取舍。没有背景时询问目标。"
            "先等用户给出新任务，不调用工具，不派工。"
        )
    )


def available_name(space, source, role="KoKoRo"):
    for i in range(1, 10000):
        suffix = "-" + role + (str(i) if i > 1 else "")
        name = source[: 32 - len(suffix)] + suffix
        path = space.archive.agents / name
        if (
            not path.exists()
            and not path.is_symlink()
            and not space.one("SELECT 1 FROM agents WHERE name=?", name)
        ):
            return name
    raise RequestError("无法生成可用名称，请手动命名")


def apply_name(space, message, answer):
    # Only the exact naming request may change its still-unrenamed child.
    child = space.one("SELECT * FROM agents WHERE naming_id=?", message["id"])
    if not child or child["decision_sid"] != message["target_sid"]:
        return
    with space.db:
        space.db.execute(
            "UPDATE agents SET naming_id=NULL WHERE sid=?", (child["sid"],)
        )
    name = answer.strip()
    if not name or child["closed_at"]:
        return
    try:
        space.sessions.rename(child["sid"], name)
    except (ValueError, OSError, RuntimeError) as exc:
        space.archive.emit("decision.name_kept", child["name"], reason=str(exc))
        return
    # Follow the initial automatic name only while the generated inspector is untouched.
    watcher = space.one("SELECT * FROM agents WHERE patrol_sid=?", child["sid"])
    if (watcher and watcher["name"] == child["name"][:29] + "-巡检"
            and not watcher["thread"] and not watcher["closed_at"] and name != child["name"]):
        try:
            space.sessions.rename(watcher["sid"], available_name(space, name, "巡检"))
        except (ValueError, OSError, RuntimeError) as exc:
            space.archive.emit("decision.name_kept", watcher["name"], reason=str(exc))


def goal_spec(data, *, importing=False):
    if data is None:
        return None
    if not isinstance(data, dict):
        raise RequestError("请填写 Goal")
    objective, focus, count = (
        data.get("objective"),
        data.get("focus", ""),
        data.get("count"),
    )
    if type(count) is not int or not 1 <= count <= 100:
        raise RequestError("成果数量应为 1–100 的整数")
    if not isinstance(objective, str) or not objective.strip() or len(objective) > 1000:
        raise RequestError("请填写 1–1000 字的目标")
    if not isinstance(focus, str) or len(focus) > 500:
        raise RequestError("重点最多 500 字")
    accepted = data.get("accepted", []) if importing else []
    if (
        not isinstance(accepted, list)
        or len(accepted) > count
        or any(
            not isinstance(item, dict)
            or not all(
                isinstance(item.get(k), str) and 0 < len(item[k]) <= 500
                for k in ("id", "title", "evidence")
            )
            for item in accepted
        )
    ):
        raise RequestError("Goal 验收记录无效")
    if any(len({item[key] for item in accepted}) != len(accepted) for key in ("id", "title")):
        raise RequestError("同一委托或同名成果不能重复验收")
    watch = patrol.spec(data.get("patrol"), importing)
    return dict(
        **({"patrol": watch} if watch else {}),
        objective=objective.strip(),
        focus=focus.strip(),
        count=count,
        accepted=accepted,
        paused=importing and len(accepted) < count,
    )


def guidance(goal):
    done = len(goal["accepted"])
    header = (
        f"【KoKoRo · Goal】{goal['objective']}\n重点：{goal['focus'] or '按目标判断'}。"
        f"已验收 {done}/{goal['count']} 项。"
    )
    if done == goal["count"] or goal["paused"]:
        return header + "目标已达成或暂停，停止派工，汇报现状。"
    return (
        header + "按用户要求自主推进。优先围绕重点做彼此独立、可验证的成果，"
        "不得拆小凑数。通过 kokoro-space 创建自己的 Worker，可并行 send --return-result。"
        "每次只依据当前 Worker 完成回信，核对目标、重点与验收证据，"
        "通过才运行 peers.py goal-accept '成果名' '具体证据'，每条回信至多一项。"
        "不通过则派 Worker 返工。未达标时继续派工或等在途回信，确有阻塞时说明。"
        "达到数量即停止派工，汇总成果和依据。"
    )


def save_goal(space, twin, goal):
    space.db.execute(
        "UPDATE agents SET goal=? WHERE sid=?",
        (json.dumps(goal, ensure_ascii=False), twin["sid"]),
    )
    space.archive.bind(space.by_sid(twin["sid"]))


def toggle(space, twin, paused):
    if not twin["goal"] or twin["closed_at"]:
        raise RequestError("请打开 Goal 分身")
    goal = json.loads(twin["goal"])
    if len(goal["accepted"]) >= goal["count"]:
        raise RequestError("目标已达成")
    if goal["paused"] == paused:
        return {}
    goal["paused"] = paused
    with space.db:
        if not paused:
            space.enqueue(
                uuid.uuid4().hex,
                twin["name"],
                "user",
                "【KoKoRo · 继续 Goal】先核对在途任务和进度，再继续推进。",
                None,
                1,
            )
        save_goal(space, twin, goal)
        patrol.schedule(space, twin)
    return {}


def worker_result(space, active):
    return active["reply_to"] and space.one(
        """SELECT m.id FROM messages m JOIN agents w ON w.sid=m.target_sid
           WHERE m.id=? AND m.state='completed' AND m.return_result=1 AND m.rework IS NULL
             AND m.sender_sid=? AND w.owner_sid=m.sender_sid AND w.name=?""",
        active["reply_to"],
        active["sid"],
        active["sender"],
    )


def accept(space, twin, active, data):
    if not twin["goal"] or not worker_result(space, active):
        raise RequestError("仅能根据当前直属 Worker 的已完成回信验收")
    goal = json.loads(twin["goal"])
    items = goal["accepted"]
    title, evidence = data.get("title"), data.get("evidence")
    if not all(
        isinstance(v, str) and v.strip() and len(v) <= 500 for v in (title, evidence)
    ):
        raise RequestError("请填写成果名与验收依据，各不超过 500 字")
    item = dict(id=active["reply_to"], title=title.strip(), evidence=evidence.strip())
    if item not in items:
        if goal["paused"] or len(items) >= goal["count"]:
            raise RequestError("Goal 已暂停或已达成")
        if any(i["id"] == item["id"] or i["title"] == item["title"] for i in items):
            raise RequestError("同一委托或同名成果不能重复验收")
        items.append(item)
        with space.db:
            save_goal(space, twin, goal)
            if len(items) == goal["count"]:
                patrol.schedule(space, twin)
    return dict(accepted=len(items), remaining=goal["count"] - len(items))
