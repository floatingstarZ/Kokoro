"""Experiment profiles are immutable snapshots. A NULL profile is the original daily path."""

import json
import re
import tomllib
from functools import lru_cache

from kokoro.core import profile_options as options
from kokoro.errors import Conflict, RequestError

CLEAN = {
    **options.DEFAULTS,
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
REQUIRED = CLEAN.keys() - options.DEFAULTS.keys()


def config(agent):
    raw = agent["profile"]
    p = options.DEFAULTS | (json.loads(raw) if isinstance(raw, str) else raw)
    if agent["memory"]:  # Pre-schema agents stored memory separately.
        p["memory"] = True
    return p


@lru_cache(maxsize=16)
def _skills(root, modified):
    return {
        path.parent.name: path.parent
        for path in root.glob("*/SKILL.md")
        if re.fullmatch(r"[\w-]{1,80}", path.parent.name)
    }


def skill_paths(space):
    """Only explicit selections are linked. Built-ins win on name collisions."""
    paths = {}
    for root in (space.home / "skills", space.skills):
        if root.is_dir():
            paths.update(_skills(root, root.stat().st_mtime_ns))
    paths.pop("kokoro-preferences", None)
    return paths


@lru_cache(maxsize=16)
def _server_names(path, modified):
    with path.open("rb") as f:
        configured = tomllib.load(f).get("mcp_servers", {})
    return sorted(
        name for name, entry in configured.items() if name != "kokoro_memory" and entry.get("enabled", True)
    )


def schema(space):
    path = space.home / "config.toml"
    try:
        names = _server_names(path, path.stat().st_mtime_ns)
    except (OSError, ValueError, AttributeError):
        names = []
    return dict(fields=options.FIELDS, skills=sorted(skill_paths(space)), mcp=names, fixed=options.FIXED)


def catalog(space):
    return [
        *BUILTINS,
        *(options.DEFAULTS | json.loads(r["body"]) for r in space.rows("SELECT body FROM profiles ORDER BY name")),
    ]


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
        or set(raw) - CLEAN.keys()
        or not REQUIRED.issubset(raw)
        or any(type(v) is not type(CLEAN[k]) for k, v in raw.items())
    ):
        raise RequestError("Profile 字段不完整或类型有误")
    p = options.DEFAULTS | raw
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
    if set(p["skills"]) - skill_paths(space).keys() or "kokoro_memory" in p["mcp"]:
        raise RequestError("请使用已有技能，偏好与记忆需单独配置")
    servers(space, p["mcp"])
    if memory and memory["source"]:
        raise RequestError("实验记忆从空白开始")
    if memory and (memory["worker"] or memory["heartbeat"]):
        raise RequestError("实验记忆不自动创建 Worker 或心跳，请取消勾选")
    if memory and p["name"].casefold() == "clean":
        raise RequestError("Clean 不启用长期记忆")
    if memory:
        if isinstance(data["profile"], dict) and data["profile"].get("memory") is False:
            raise RequestError("独立记忆选项与 Profile 冲突")
        p["memory"] = True
    options.validate(p)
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


def transient(agent):
    """A retained zero-tool dialogue is replayed into a new isolated thread."""
    if not agent["profile"]:
        return False
    p = config(agent)
    return p["history"] == "fresh" or options.isolated(p)


def peer_envelope(agent):
    if not agent["profile"]:
        return True
    p = config(agent)
    return p["peer_envelope"] == "on" or (p["peer_envelope"] == "auto" and not options.isolated(p))
