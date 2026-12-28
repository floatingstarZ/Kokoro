#!/usr/bin/env python3
"""Edit this file to refine operations shared by KoKoRo agents."""

import argparse
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


def post_stamp(post):
    return datetime.fromtimestamp(post["ts"], timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S 北京时间")


def call(action, **fields):
    """One local request. The runner resolves the caller and owns durable state."""
    port = int(os.environ.get("KOKORO_PORT") or 0)
    thread = os.environ.get("CODEX_THREAD_ID")
    if not port or not thread:
        raise SystemExit("请在 KoKoRo Web 的 Agent 会话中运行")
    request = Request(
        f"http://127.0.0.1:{port}/peer",
        json.dumps(dict(action=action, **fields), ensure_ascii=False).encode(),
        {"X-KoKoRo": "1", "X-Codex-Thread": thread, "Content-Type": "application/json"},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=15) as response:
            return json.load(response)
    except HTTPError as exc:
        raise SystemExit(json.load(exc).get("error", str(exc))) from exc
    except OSError as exc:
        raise SystemExit(f"无法确认操作结果，请先核对 Space 状态。{exc}") from exc


def interval(value):
    match = re.fullmatch(r"([0-9]+)([smh]?)", value)
    if not match:
        raise argparse.ArgumentTypeError("例如 10s、5m、1h")
    return int(match[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[match[2]]


SECTIONS = {"todo": "待我处理", "waiting": "我在等", "updates": "进展", "other": "其他"}


def _focus(mode, room, **filters):
    fields = {k: v for k, v in filters.items() if v is not None}
    if room is not None:
        fields["room"] = room
    return call("chat-focus", mode=mode, **fields)


def inbox(room=None, *, category=None, before=None, limit=20):
    return _focus("inbox", room, category=category, before=before, limit=limit)


def catchup(room="@here", *, since=None, category=None, before=None, limit=20):
    return _focus("catchup", room, since=since, category=category, before=before, limit=limit)


def search(query="", *, room=None, sender=None, mine=False, since=None, before=None, limit=20):
    return _focus("search", room, q=query or None, author="user" if sender == "主人" else sender,
                  mine=mine, since=since, before=before, limit=limit)


def history(room="@here", *, sender=None, mine=False, since=None, before=None, limit=10):
    return search(room=room, sender=sender, mine=mine, since=since, before=before, limit=limit)


def topics(room="@here", *, resolved=None, before=None, limit=20):
    return _focus("topics", room, resolved=resolved, before=before, limit=limit)


def thread(post, *, room="@here", before=None, limit=20):
    return _focus("thread", room, post=post, before=before, limit=limit)


def chat_send(to, text, *, reply_to=None, key=None):
    fields = {} if reply_to is None else {"reply_to": reply_to}
    return call("chat-send", room=to, text=text, request_id=key, **fields)


def reply(post, text, *, key=None):
    return call("chat-reply", post=post, text=text, request_id=key)


def caught(through, *, room="@here"):
    return call("chat-caught", room=room, through=through)


def done(post, *, room="@here"):
    return call("chat-done", room=room, post=post)


def topic(post, resolved, *, room="@here", through=None):
    guard = {} if through is None else {"through": through}
    return call("chat-topic", room=room, post=post, resolved=resolved, **guard)


def print_focus(mode, page):
    summary = mode in ("inbox", "catchup")
    if summary:
        counts = page["counts"]
        print(" · ".join(f"{label} {counts[key]}" for key, label in SECTIONS.items()),
              f'· 未读 {page["unread"]}')
    for task in page.get("work", []):
        print(f'Worker · {task["name"]} · {task["state"]} · status {task["id"]}')
    if mode == "catchup" and (goal := page.get("goal")):
        change = f' · 后续变化 #{goal["change"]}' if goal.get("change") else ""
        print(f'目标 / 公告 #{goal["id"]}{change} · {goal["body"]}')
    items = page["items"]
    rooms = {p["room"]: p["title"] or "私聊" for p in items}
    labels = {room: f"[{i}]" for i, room in enumerate(rooms, 1)}
    for room, title in rooms.items():
        print(f"{labels[room]} {title} · {room}" if len(rooms) > 1 else f"{title} · {room}")
    for post in items:
        author = "主人" if post["sid"] == "user" else post["author"]
        parts = [f'#{post["id"]}', post_stamp(post)]
        if len(rooms) > 1:
            parts.append(labels[post["room"]])
        if summary:
            parts.append(SECTIONS[post["category"]])
        if post["kind"] == "urgent":
            parts.append("加急")
        if post.get("state"):
            parts.append(post["state"])
        if post.get("change"):
            parts.append(f'后续变化#{post["change"]}')
        if post.get("resolved"):
            parts.append("已解决")
        if post.get("root") and post["root"] != post["id"]:
            parts.append(f'话题#{post["root"]}')
        if (post.get("count") or 1) > 1:
            parts.append(f'共{post["count"]}条')
        if post.get("reply"):
            parts.append(f'↩#{post["reply"]}')
        if mode == "topics" and post["root"] != post["id"] and post.get("subject"):
            parts.append(post["subject"])
        print(*parts, author, "·", post["body"])
    if not items and not summary:
        print("没有匹配的消息")
    if page["more"] and items:
        print(f'下一页  --before {items[-1]["id"]}')
    if mode == "catchup" and page.get("through"):
        print(f'本次补看范围至 #{page["through"]}')


def chat_tools(commands):
    for tool, help_text in (
        (inbox, "个人收件箱，默认跨聊天"),
        (catchup, "从上次确认处补看聊天"),
        (history, "按发言人和编号筛选聊天"),
        (search, "跨聊天搜索消息"),
        (topics, "列出话题"),
        (thread, "按消息编号展开话题原文"),
        (caught, "确认补看到指定编号"),
        (done, "略过一条自己的聊天待办"),
        (topic, "解决或重开话题"),
    ):
        command = commands.add_parser(tool.__name__, help=help_text)
        command.set_defaults(tool=tool)
        default = None if tool in (inbox, search) else "@here"
        if tool in (inbox, catchup, history, topics):
            command.add_argument("room", nargs="?", default=default)
        else:
            command.add_argument("--room", default=default)
        if tool in (thread, topic, done):
            command.add_argument("post", type=int)
        if tool == caught:
            command.add_argument("through", type=int)
        if tool == topic:
            command.add_argument("--through", type=int, help="仅在话题的最新编号仍为此值时修改")
        if tool in (topic, topics):
            state = command.add_mutually_exclusive_group(required=tool == topic)
            state.add_argument("--resolved", dest="resolved", action="store_const", const=True)
            state.add_argument("--open", dest="resolved", action="store_const", const=False)
        if tool in (caught, done, topic):
            continue
        command.add_argument("--json", action="store_true", help="输出完整结构")
        command.add_argument("--limit", type=int, default=argparse.SUPPRESS, metavar="1-50")
        command.add_argument("--before", type=int, help="查看比此编号更早的消息")
        if tool in (inbox, catchup):
            command.add_argument("--category", choices=SECTIONS)
        if tool in (catchup, search, history):
            command.add_argument("--since", type=int, help="只看此编号之后的消息")
        if tool == search:
            command.add_argument("query")
        if tool in (search, history):
            command.add_argument("--sender", help="发言时的名字，主人可用 user")
            command.add_argument("--mine", action="store_true", help="仅看投递给我的消息")


def team_tools(commands):
    for op, help_text in (("fork-self", "分叉自己"), ("fork-worker", "分叉直属 Worker")):
        command = commands.add_parser(op, help=help_text + "，默认取最新已完成轮次")
        if op == "fork-worker":
            command.add_argument("name")
        else:
            command.add_argument("--as-worker", action="store_true", help="KoKoRo 本体把分叉设为直属 Worker")
        command.add_argument("new_name")
        command.add_argument("--turn", help="已完成的原生轮次 ID")
    rename = commands.add_parser("rename", help="重命名自己或直属 Worker")
    rename.add_argument("name", help="@me 或直属 Worker 名")
    rename.add_argument("new_name")
    for op, help_text in (("pause", "暂停 Worker 排队投递"), ("resume", "恢复 Worker 排队投递")):
        commands.add_parser(op, help=help_text).add_argument("name")
    for op, help_text in (("context", "查看上下文用量"), ("compact", "排队执行原生上下文压缩")):
        commands.add_parser(op, help=help_text).add_argument("name", nargs="?", default="@me",
                                                            help="默认自己，也可指定直属 Worker")
    commands.add_parser("models", help="列出原生模型与推理强度")
    model = commands.add_parser("set-model", help="为直属 Worker 之后的队列任务选择模型")
    model.add_argument("name")
    model.add_argument("model")
    model.add_argument("--effort", help="省略时采用模型默认值")
    effort = commands.add_parser("set-effort", help="调整本体或直属 Worker 的推理强度，下一次队列任务生效")
    effort.add_argument("name", help="KoKoRo 本体用 @me，或指定已有派工模型的直属 Worker 名")
    effort.add_argument("effort", help="用 models 查看当前模型可用档位")
    handoff = commands.add_parser("handoff", help="向同伴交接项目摘要与下一步")
    handoff.add_argument("name")
    handoff.add_argument("summary")
    handoff.add_argument("--key", dest="request_id")
    group = commands.add_parser("group-manage", help="管理自己创建的群")
    group.add_argument("room", help="群 ID 或 @here")
    ops = group.add_subparsers(dest="operation", required=True)
    for op in ("add", "remove"):
        ops.add_parser(op).add_argument("members", nargs="+")
    ops.add_parser("rename").add_argument("title")
    notice = ops.add_parser("notice", help="更新群公告，不全员点名")
    notice.add_argument("text")
    notice.add_argument("--key", dest="request_id")
    sub = commands.add_parser("subscribe", help="下次事件发生时提醒自己一次")
    sub.add_argument("kind", choices=("agent", "group", "file"))
    sub.add_argument("target", help="Agent 名、群 ID 或 workspace 相对文件路径")
    sub.add_argument("--event", choices=("turn.completed", "turn.failed", "agent.crashed"))
    commands.add_parser("subscriptions", help="查看自己的待触发订阅")
    commands.add_parser("unsubscribe", help="取消自己的订阅").add_argument("id")


def main():
    parser = argparse.ArgumentParser(description="操作当前目录的 KoKoRo Agent")
    commands = parser.add_subparsers(dest="action", required=True)
    chat_tools(commands)
    team_tools(commands)
    commands.add_parser("list", help="查看自己、所有会话和定时器")
    for op, help_text in (("create", "创建或查找会话"), ("worker", "创建或找回自己的 Worker")):
        command = commands.add_parser(op, help=help_text)
        command.add_argument("name")
        command.add_argument("--profile", help="新建隔离会话，使用 Clean、Researcher 或已保存的实验预设")
    twin = commands.add_parser("kokoro", help="为自己创建并命名 KoKoRo 决策分身")
    twin.add_argument("name")
    twin.add_argument("--goal", help="创建后直接推进此目标")
    twin.add_argument("--count", type=int, help="需验收的独立成果数")
    twin.add_argument("--focus", help="优先方向与具体约束")
    twin.add_argument("--patrol", type=int, help="Goal 巡检间隔（分钟），默认 30，0 关闭")
    twin.add_argument("--no-search", action="store_true", help="关闭巡检联网调研")
    accept = commands.add_parser("goal-accept", help="KoKoRo 根据当前 Worker 的回信验收一项成果")
    accept.add_argument("title")
    accept.add_argument("evidence")
    commands.add_parser("workers", help="列出自己的 Worker")
    commands.add_parser("release", help="解除自己的 Worker 关联，保留会话").add_argument("name")
    grant = commands.add_parser("observe", help="实验负责人授权观察自己的 Worker")
    grant.add_argument("name")
    grant.add_argument("observer")
    grant.add_argument("--off", action="store_true")
    watch = commands.add_parser("watch", help="只读查看已获授权的实验委托与回传")
    watch.add_argument("name")
    watch.add_argument("--limit", type=int, default=10)
    read = commands.add_parser("read", help="查看近期消息")
    read.add_argument("name")
    read.add_argument("--limit", type=int, default=5, help="最近 1–100 条")
    group = commands.add_parser("chat-create", help="和其他 Agent 建群")
    group.add_argument("title")
    group.add_argument("members", nargs="+")
    history = commands.add_parser("chat-history", help="简读当前聊天，按最早编号向前翻页")
    history.add_argument("room", nargs="?", default="@here")
    history.add_argument("--limit", type=int, default=10, metavar="1-50")
    history.add_argument("--before", type=int, default=argparse.SUPPRESS)
    inbox = commands.add_parser("chat-inbox", help="列出聊天，指定房间则读取消息和公告")
    inbox.add_argument("room", nargs="?")
    inbox.add_argument("--before", type=int, default=argparse.SUPPRESS)
    inbox.set_defaults(mark=True)
    commands.add_parser("chat-dm", help="打开同伴私聊").add_argument("name")
    post = commands.add_parser("chat-send", help="在群或私聊发言，@名字 表示希望谁回应")
    post.add_argument("room")
    post.add_argument("text")
    reference = post.add_mutually_exclusive_group()
    reference.add_argument("--reply-to", type=int, default=argparse.SUPPRESS, help="回复本聊天中的消息编号")
    reference.add_argument("--quote", type=int, default=argparse.SUPPRESS, help="引用消息编号，不额外点名")
    post.add_argument("--urgent", dest="kind", action="store_const", const="urgent", default="normal")
    post.add_argument("--key", dest="request_id")
    answer = commands.add_parser("chat-reply", help="按原帖编号回复原聊天")
    answer.add_argument("post", type=int)
    answer.add_argument("text")
    answer.add_argument("--key", dest="request_id")
    send = commands.add_parser("send", help="异步发送消息")
    send.add_argument("name")
    send.add_argument("text")
    send.add_argument("--worker", action="store_true", help="仅投递给自己的 Worker")
    send.add_argument("--return-result", action="store_true", help="完成后由 runner 回传最终答复一次")
    start = commands.add_parser("rework-start", help="在用户直接轮次授权负责人有限派工一次")
    start.add_argument("name", help="负责人")
    start.add_argument("text")
    start.add_argument("--team", nargs="+", required=True, help="负责人的直属 Worker 名单")
    start.add_argument("--limit", required=True, type=int, help="派工总次数（含初审，1–8）")
    start.add_argument("--key", dest="request_id", required=True, help="本次授权唯一重试标识")
    step = commands.add_parser("rework-send", help="依据当前委托或回信派工一次，自动回传")
    step.add_argument("decision", help="当前返工提示中的 decision 消息 ID")
    step.add_argument("name", help="本次授权的 Worker")
    step.add_argument("text")
    state = commands.add_parser("rework-status", help="查看授权、额度及消息链，默认当前返工")
    state.add_argument("id", nargs="?", help="返工 ID")
    commands.add_parser("rework-stop", help="永久停止并撤销排队中的返工消息").add_argument("id")
    reply = commands.add_parser("reply", help="回复本轮直接消息的发送方")
    reply.add_argument("text")
    commands.add_parser("status", help="查看消息进度、结果和回信 ID").add_argument("id")
    pulse = commands.add_parser("heartbeat", help="查询、设置或停止自己的空闲心跳")
    change = pulse.add_mutually_exclusive_group()
    change.add_argument("--every", type=interval, dest="seconds", help="例如 15m")
    change.add_argument("--off", action="store_true")
    pulse.add_argument("--until", help="带时区的 ISO 8601 截止时间，配合 --every")
    pulse.add_argument("text", nargs="?", help="每次唤醒的提醒，省略时保留原文")
    commands.add_parser("retire", help="本轮成功后停止自己的心跳并关闭会话，保留历史")
    timer = commands.add_parser("timer", help="定时发送消息")
    timer.add_argument("name", help="目标名称或 @me")
    timer.add_argument("--every", required=True, type=interval, dest="seconds")
    timer.add_argument("--count", type=int, default=1)
    timer.add_argument("text")
    commands.add_parser("cancel", help="取消定时器").add_argument("timer_id")
    for command in (send, reply, timer):
        command.add_argument("--key", dest="request_id", help="同一请求重试时复用此标识")
    args = vars(parser.parse_args())
    if "tool" in args:
        tool, mode = args.pop("tool"), args.pop("action")
        raw = args.pop("json", True)
        result = tool(**args)
        if raw:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print_focus(mode, result)
        return
    if args["action"] == "subscribe" and args["kind"] != "agent" and args["event"]:
        parser.error("只有 Agent 订阅支持 --event")
    if args["action"] == "handoff":
        summary = args.pop("summary").strip()
        if not summary:
            parser.error("请提供交接摘要")
        args.update(action="send", text="【项目交接】\n" + summary)
    if args["action"] == "chat-history":
        limit = args.pop("limit")
        if not 1 <= limit <= 50:
            parser.error("每页可看 1–50 条")
        args["action"] = "chat-inbox"
        page = call(**args)
        posts = page["posts"][-limit:]
        for post in posts:
            author = "主人" if post["sid"] == "user" else post["author"]
            reply = f' ↩#{post["reply"]}' if post["reply"] else ""
            print(f'#{post["id"]} {post_stamp(post)} {author}{reply} · {post["body"]}')
        if posts and (page["more"] or len(page["posts"]) > limit):
            print(f'更早消息  --before {posts[0]["id"]}')
        return
    if args["action"] == "kokoro":
        args["action"] = "decision"
        objective, count, focus = args.pop("goal"), args.pop("count"), args.pop("focus")
        minutes, offline = args.pop("patrol"), args.pop("no_search")
        if objective is not None:
            args["goal"] = dict(objective=objective, count=1 if count is None else count, focus=focus or "")
            if minutes != 0:
                args["goal"]["patrol"] = dict(minutes=30 if minutes is None else minutes, search=not offline)
        elif count is not None or focus is not None or minutes is not None or offline:
            parser.error("--count、--focus、--patrol 和 --no-search 需要 --goal")
    worker = args["action"] in ("worker", "workers", "release") or args.get("worker")
    space = call("list") if worker or args.get("return_result") or args.get("profile") else {}
    if args.get("profile") and not space.get("supports_profiles"):
        raise SystemExit("当前 runner 不支持实验 Profile，未创建会话。")
    if worker and not space.get("supports_workers"):
        raise SystemExit("当前 runner 不支持 Worker，请待空闲后重启 KoKoRo Web。")
    if args.get("return_result") and not space.get("supports_return_result"):
        raise SystemExit("当前 runner 不支持自动回传，未发送。请待空闲后重启 KoKoRo Web。")
    if args["action"] == "workers":
        mine = [a for a in space["agents"] if a["owner_name"] == space["self"]]
        print(json.dumps(mine, ensure_ascii=False, indent=2))
        return
    result = call(**args)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
