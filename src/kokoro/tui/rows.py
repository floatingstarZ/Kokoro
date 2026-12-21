"""Session tree and terminal-width presentation shared with the team view."""

from collections import defaultdict
from urllib.parse import urlsplit

from rich.cells import cell_len
from rich.text import Text
from textual.widgets.option_list import Option

from kokoro.tui.goals import goal_progress, goal_status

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


TASK = {key: value[0] for key, value in STATES.items()}
TASK.update(completed="已完成", cancelled="已取消", unknown="未知", unconfirmed="未确认")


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


def parent_sid(agent):
    return agent.get("decision_sid") or agent.get("patrol_sid") or agent.get("owner_sid") or agent.get("parent_sid")


def agent_tree(agents, folded, selected, matches=None):
    """Yield visible rows in Web order, keeping open and closed branches separate."""
    by_id = {a["sid"]: a for a in agents}
    parents, children = {}, defaultdict(list)
    for sid, agent in by_id.items():
        parent = parent_sid(agent)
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


def status_line(data, width, online, address):
    agents = data["agents"]
    if "running_count" in data:
        running = f"{data['running_count']}/{data['agent_limit']}"
    else:
        running = sum(a.get("state") == "running" for a in agents)
    live = sum(not a["closed_at"] and a["terminal"] in ("attached", "background") for a in agents)
    stats = f"运行任务 {running} · 终端 {live}"
    room = width - cell_len(stats) - 1
    brand = 9 if room >= 10 else 0
    room -= brand
    badge = "● 已连接" if online else "○ 连接中"
    if room >= 15 and online:
        badge += f" :{urlsplit(address).port}"
    if room < 8:
        badge = badge[0]
    connection = cell_len(badge)
    return line(
        ("KoKoRo", brand, "bold #c2b8ff"),
        (stats, width - brand - connection, "#a7adbf"),
        (badge, connection, "#83debc" if online else "#eacd87"),
    )


def agent_label(row, forks, path, searching, room):
    label = row["name"]
    if forks:
        label += f"  ({forks})"
    if row.get("decision_sid"):
        label = f"KoKoRo{goal_progress(row.get('goal'))} · {label}"
    if row.get("patrol_sid"):
        label = "巡检 · " + label
    if row.get("owner_sid"):
        label = "Worker · " + label if searching else label + " · Worker"
    if not path:
        for relation, missing in (("decision", "主 Agent"), ("patrol", "KoKoRo"), ("owner", "负责人"), ("parent", "来源")):
            if row.get(relation + "_sid"):
                label += " ← " + (row.get(relation + "_name") or missing + "已移除")
    if searching and row.get("parent_sid"):
        label = "Fork · " + label
    # A role prefix can leave identical search results on narrow terminals.
    if searching and cell_len(label) > room:
        label = row["name"]
        if room >= 5 and cell_len(label) > room:
            tail = label[-4:]
            while cell_len(tail) > room - 3:
                tail = tail[1:]
            head = Text(label)
            head.truncate(room - cell_len(tail), overflow="ellipsis")
            label = head.plain + tail
    return label


def agent_rows(tree, width, folded, matches):
    options, branches = [], set()
    title = "  会话" if matches is None else f"  会话 · 命中 {len(matches)}"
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
    for row, path, forks in tree:
        sid = row["sid"]
        status, color = STATES.get(row.get("state"), STATES["unknown"])
        marker = "  " if not path else ""
        if forks:
            branches.add(sid)
            marker = "▸ " if matches is None and sid in folded else "▾ "
        if row["pinned"]:
            marker += "◆ "
        # Leave room for at least two Chinese characters and an ellipsis.
        budget = min(6, name - len(marker) - 6)
        if len(path) > budget:
            path = "…" + path[-2:] if budget >= 3 else path[-2:]
        content = Text(no_wrap=True)
        content.append(path + marker, style="#ff9eba" if row.get("decision_sid") else "#baacff")
        room = name - content.cell_len - 1
        label = agent_label(row, forks, path, matches is not None, room)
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
    return header, options, branches


def agent_detail(item, agents):
    info = ["终端" + TERMINALS[item["terminal"]]]
    if item["terminal"] == "attached":
        info.append("Enter 将接管输入")
    if not item["closed_at"]:
        info.append("Ctrl+Q 返回列表")
    if item.get("decision_sid"):
        role = "KoKoRo"
        if goal := item.get("goal"):
            role = f"{item['name']} · {goal_status(item)}{goal_progress(goal)}"
        info.insert(0, role + " · 主 Agent " + (item.get("decision_name") or "已移除"))
    if item.get("patrol_sid"):
        info.insert(0, "巡检对象 · " + (item.get("patrol_name") or "已移除"))
    if item.get("owner_sid"):
        info.insert(0, "Worker · 负责人 " + (item.get("owner_name") or "已移除"))
    if item.get("parent_sid"):
        parent = item.get("parent_name")
        info.append(f"分叉自 {parent}" if parent else "来源已移除")
    for relation, title in (("decision_sid", "KoKoRo"), ("parent_sid", "子会话"), ("owner_sid", "Worker")):
        names = [a["name"] for a in agents if a.get(relation) == item["sid"]]
        if names:
            info.append(title + " " + "、".join(names))
    return " · ".join(info)
