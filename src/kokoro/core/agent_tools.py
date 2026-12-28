"""Operations available to the authenticated, running peer only."""

import json

from kokoro.core import chat, long_memory, profiles, subscriptions
from kokoro.errors import RequestError
from kokoro.runtime import uid

TEAM = {"fork-worker", "pause", "resume", "models", "set-model", "set-effort", "context", "compact"}
ACTIONS = TEAM | {"fork-self", "rename", "group-manage", "subscribe", "subscriptions", "unsubscribe"}


def models(s):
    s.connect()
    result = {}
    cursor = None
    while True:
        page = s.client.request("model/list", {"cursor": cursor})
        for model in page["data"]:
            result[model["model"]] = {
                "default": model["defaultReasoningEffort"],
                "efforts": [item["reasoningEffort"] for item in model["supportedReasoningEfforts"]],
            }
        cursor = page.get("nextCursor")
        if not cursor:
            return result


def group(s, actor, data):
    room = chat.room_for(s, data.get("room"), actor["sid"])
    if not room["title"] or room["creator_sid"] != actor["sid"]:
        raise RequestError("只能管理自己创建且仍在其中的群聊")
    op = data.get("operation")
    if op == "notice":
        return chat.send(s, room, actor["sid"], actor["name"], dict(data, kind="notice"))
    if op == "rename":
        return chat.manage(s, room, dict(action="chat-rename", title=data.get("title")))
    if op not in ("add", "remove"):
        raise RequestError("请选择 add、remove、rename 或 notice")
    ids = [s.agent(name)["sid"] for name in chat.selected(data)]
    if actor["sid"] in ids:
        raise RequestError("不能修改自己的群成员资格")
    return chat.manage(s, room, dict(action="chat-" + op, members=ids), actor=actor)


def handle(s, actor, data):
    op = data["action"]
    if op == "models":
        return models(s)
    if op == "group-manage":
        return group(s, actor, data)
    if op in ("subscribe", "subscriptions", "unsubscribe"):
        return subscriptions.manage(s, actor, data)
    if op == "fork-self":
        owner = actor["owner_sid"]
        if data.get("as_worker") is True:
            if owner or not actor["memory"]:
                raise RequestError("仅独立 KoKoRo 本体可将自己的分叉设为直属 Worker")
            owner = actor["sid"]
        return s.sessions.fork(actor, data.get("new_name"), data.get("turn"), owner_sid=owner)
    name = data.get("name", "@me")
    target = actor if name == "@me" else s.agent(name)
    sid, name = target["sid"], target["name"]
    if target["closed_at"]:
        raise RequestError("请先重新打开目标会话")
    own = sid == actor["sid"]
    if target["owner_sid"] != actor["sid"] and not (
        own and (op in ("rename", "context", "compact") or (op == "set-effort" and actor["memory"]))
    ):
        raise RequestError("只能管理自己的直属 Worker")
    if op == "fork-worker":
        return s.sessions.fork(target, data.get("new_name"), data.get("turn"), owner_sid=actor["sid"])
    if op == "rename":
        return s.sessions.rename(sid, data.get("new_name"))
    if op == "context":
        state = s.archive.last.get(name, {})
        model, effort = target["worker_model"], target["worker_effort"]
        if target["profile"]:
            profile = json.loads(target["profile"])
            model, effort = profile["model"], profile["effort"]
        elif target["memory"]:
            model, effort = long_memory.MODEL, json.loads(target["memory"])["effort"]
        return dict(
            name=name,
            model=state.get("model"),
            effort=state.get("reasoning_effort"),
            context=state.get("context"),
            usage=state.get("usage"),
            next_model=model,
            next_effort=effort,
            paused=bool(target["worker_paused"]),
        )
    if op in ("set-model", "set-effort"):
        if target["profile"]:
            raise RequestError("实验模型与推理档位已固定，请新建实验")
        if op == "set-effort":
            model = long_memory.MODEL if own else target["worker_model"]
            if not model:
                raise RequestError("该 Worker 尚未指定派工模型，请先用 set-model 指定模型")
            effort = chat.text(data.get("effort"), 40)
        else:
            model = chat.text(data.get("model"), 200)
            effort = data.get("effort")
        spec = models(s).get(model)
        if not spec:
            raise RequestError("未找到模型，请用 models 查看可选项")
        effort = effort or spec["default"]
        if effort not in spec["efforts"] and effort != spec["default"]:
            raise RequestError("模型不支持该推理强度，请用 models 核对")
        with s.db:
            if own:
                profile = json.loads(target["memory"])
                profile["effort"] = effort
                s.db.execute("UPDATE agents SET memory=? WHERE sid=?", (json.dumps(profile), sid))
            else:
                s.db.execute("UPDATE agents SET worker_model=?,worker_effort=? WHERE sid=?", (model, effort, sid))
        return dict(name=name, model=model, effort=effort)
    if op == "compact":
        if profiles.stateless(target):
            raise RequestError("单轮实验没有可压缩的上下文")
        pending = s.one(
            """SELECT id,state FROM messages WHERE target_sid=? AND timer_id='native-compact'
                         AND state IN ('queued','sending','running','unknown')""",
            sid,
        )
        if pending:
            return dict(pending)
        key = uid()
        with s.db:
            s.enqueue(key, name, actor["name"], "【原生上下文压缩】", "native-compact", 1)
        return dict(id=key, state="queued")
    if op in ("pause", "resume"):
        paused = op == "pause"
        with s.db:
            s.db.execute("UPDATE agents SET worker_paused=? WHERE sid=?", (paused, sid))
        return dict(name=name, paused=paused)
    raise RequestError("未知操作")
