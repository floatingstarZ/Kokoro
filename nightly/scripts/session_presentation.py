"""Readable session timestamps and summaries shared by startup, menu and CLI."""

from datetime import datetime, timezone


def display_time(value, relative=False, now=None):
    try:
        if not isinstance(value, str):
            return "—"
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            return value
        local = moment.astimezone()
        offset = local.strftime("%z")
        result = local.strftime("%Y-%m-%d %H:%M:%S") + f" UTC{offset[:3]}:{offset[3:]}"
        if relative:
            seconds = int(((now or datetime.now(timezone.utc)) - moment).total_seconds())
            if seconds < 0:
                age = "未来时间"
            elif seconds < 60:
                age = "刚刚"
            elif seconds < 3600:
                age = f"{seconds // 60} 分钟前"
            elif seconds < 86400:
                age = f"{seconds // 3600} 小时前"
            else:
                age = f"{seconds // 86400} 天前"
            result += f"（{age}）"
        return result
    except (ValueError, OverflowError, OSError):
        return "—"


def session_summary(row):
    status = "busy" if row.get("busy") else row.get("state", "unknown")
    return (
        f"{row['name']} · {status} · SID {row['session_id'][:8]}\n"
        f"    最近更新: {display_time(row.get('updated_at'), relative=True)}\n"
        f"    创建时间: {display_time(row.get('created_at'))}\n"
        f"    启动模型: {row.get('model') or '—'} · 对话状态: {row.get('turn_status', 'unknown')}"
        f" · 启动次数: {row.get('launch_count', 0)}\n"
        f"    工作目录: {row['workspace']}"
    )


def session_tree(rows):
    """Group by stored parent SID; preserve order and show every session once."""
    indexed = {row["session_id"]: row for row in rows}
    children, roots = {}, []
    for row in rows:
        parent = row.get("upper_parent_sid")
        if isinstance(parent, str) and parent in indexed and parent != row["session_id"]:
            children.setdefault(parent, []).append(row)
        else:
            roots.append(row)
    result, seen = [], set()
    # The fallback includes orphaned/cyclic associations instead of hiding them.
    for root in [*roots, *rows]:
        stack = [(root, "", "", True)]
        while stack:
            row, heading, continuation, top = stack.pop()
            sid = row["session_id"]
            if sid in seen:
                continue
            seen.add(sid)
            result.append((row, heading, continuation))
            family = [child for child in children.get(sid, []) if child["session_id"] not in seen]
            prefix = "    " if top else continuation
            for index in range(len(family) - 1, -1, -1):
                last = index == len(family) - 1
                stack.append(
                    (
                        family[index],
                        prefix + ("└── " if last else "├── "),
                        prefix + ("    " if last else "│   "),
                        False,
                    )
                )
    return result


def tree_summary(row, heading="", continuation="", number=None):
    lines = session_summary(row).splitlines()
    label = f"[{number}] " if number is not None else ""
    return "\n".join([heading + label + lines[0], *(continuation + line for line in lines[1:])])


def session_details(row):
    return (
        session_summary(row) + f"\n    SID: {row['session_id']}"
        f"\n    原生 ID: {row.get('native_id') or '尚未绑定'}"
        f"\n    保存目录: {row['native_home']}"
    )
