#!/usr/bin/env python3
"""Edit this file to refine operations shared by KoKoRo agents."""

import argparse
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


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


def main():
    parser = argparse.ArgumentParser(description="操作当前目录的 KoKoRo Agent")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="查看自己、所有会话和定时器")
    commands.add_parser("create", help="创建或查找会话").add_argument("name")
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
    commands.add_parser("worker", help="创建或找回自己的 Worker").add_argument("name")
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
    post = commands.add_parser("chat-send", help="在房间发言，@名字 唤醒成员")
    post.add_argument("room")
    post.add_argument("text")
    post.add_argument("--urgent", dest="kind", action="store_const", const="urgent", default="normal")
    post.add_argument("--key", dest="request_id")
    answer = commands.add_parser("chat-reply", help="按收件箱编号单独回复")
    answer.add_argument("post", type=int)
    answer.add_argument("text")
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
            print(f'#{post["id"]} {author}{reply} · {post["body"]}')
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
    space = call("list") if worker or args.get("return_result") else {}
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
