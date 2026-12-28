"""Experiment profiles are immutable snapshots. A NULL profile is the original daily path."""

import json
import re
import tomllib

from kokoro.errors import Conflict, RequestError

CLEAN = {
    "name": "Clean",
    "prompt": "",
    "model": "gpt-6-luna",
    "effort": "high",
    "skills": [],
    "mcp": [],
    "preferences": False,
    "project_docs": False,
    "chat": False,
    "web_search": False,
}
RESEARCH = dict(CLEAN, name="Researcher", web_search=True)
BUILTINS = (CLEAN, RESEARCH)
SKILLS = {"kokoro", "kokoro-space"}


def catalog(space):
    return [*BUILTINS, *(json.loads(r["body"]) for r in space.rows("SELECT body FROM profiles ORDER BY name"))]


def servers(space, names):
    """Only named, locally configured servers. Never expose connection details to the UI."""
    if not names:
        return {}
    try:
        with (space.home / "config.toml").open("rb") as f:
            configured = tomllib.load(f)["mcp_servers"]
        entries = {n: configured[n] for n in names if configured[n].get("enabled", True)}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        raise RequestError("请核对 Space 配置中的 MCP 白名单") from None
    if len(entries) != len(names):
        raise RequestError("白名单中的 MCP 未启用")
    return entries


def resolve(space, data, sender, memory=None):
    raw, save = data.get("profile"), data.get("save_profile", False)
    if raw is None and save is False:
        return None
    if space.scope or type(save) is not bool:
        raise RequestError("此实验配置不可用")
    presets = {p["name"]: p for p in catalog(space)}
    if isinstance(raw, str):
        raw = presets.get(raw)
    elif sender != "user":
        raise RequestError("请使用已保存的 Profile 名称")
    if (
        not isinstance(raw, dict)
        or set(raw) != set(CLEAN)
        or any(type(raw[k]) is not type(v) for k, v in CLEAN.items())
    ):
        raise RequestError("Profile 字段不完整或类型有误")
    p = dict(raw)
    space.validate_name(p["name"])
    if p["name"].casefold() == "daily" or len(p["prompt"]) > 8000:
        raise RequestError("Daily 为默认配置，实验提示词最多 8000 字")
    if not re.fullmatch(r"[a-zA-Z0-9][\w./-]{0,99}", p["model"]) or p["effort"] not in (
        "none",
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultra",
        "persistent",
    ):
        raise RequestError("请检查实验模型和推理档位")
    for field in ("skills", "mcp"):
        values = p[field]
        if len(values) > 32 or any(not isinstance(n, str) or not re.fullmatch(r"[\w-]{1,80}", n) for n in values):
            raise RequestError("白名单仅接受名称")
        p[field] = sorted(set(values))
    if set(p["skills"]) - SKILLS or "kokoro_memory" in p["mcp"]:
        raise RequestError("请使用内置协作技能，偏好与记忆需单独配置")
    servers(space, p["mcp"])
    if memory and memory["source"]:
        raise RequestError("实验记忆从空白开始")
    if memory and (memory["worker"] or memory["heartbeat"]):
        raise RequestError("实验记忆不自动创建 Worker 或心跳，请取消勾选")
    if memory and p["name"].casefold() == "clean":
        raise RequestError("Clean 不启用长期记忆")
    reserved = p["name"].casefold() in {"clean", "researcher"}
    if save and (sender != "user" or reserved):
        raise RequestError("请为自定义 Profile 另取名称")
    if not save and (presets.get(p["name"]) != p or memory):
        p["name"] = "Custom"
    return p


def attach(space, sid, profile, save):
    body = json.dumps(profile, ensure_ascii=False, sort_keys=True)
    if save:
        if space.one("SELECT 1 FROM profiles WHERE name=?", profile["name"]):
            raise Conflict("此 Profile 已保存，请另取名称")
        space.db.execute("INSERT INTO profiles VALUES(?,?)", (profile["name"], body))
    space.db.execute("UPDATE agents SET profile=? WHERE sid=?", (body, sid))


def enabled(agent, key):
    return not agent["profile"] or json.loads(agent["profile"])[key]


def sessions(space, agent):
    if agent["profile"]:
        return space.database.parent / "experiment-sessions" / agent["sid"]
    return space.home / "sessions"


def stateless(agent):
    """A text-only trial has no environment. Web history is never passed to the next trial."""
    if not agent["profile"] or agent["memory"]:
        return False
    p = json.loads(agent["profile"]) if isinstance(agent["profile"], str) else agent["profile"]
    return not any(p[k] for k in ("preferences", "skills", "mcp", "web_search", "chat"))
