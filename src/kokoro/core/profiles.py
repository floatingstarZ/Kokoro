"""Experiment profiles are immutable snapshots. A NULL profile is the original daily path."""

import json
import re
import tomllib
from functools import lru_cache

from kokoro.core import profile_options as options
from kokoro.errors import Conflict, RequestError

TOOL_FREE = {
    **options.DEFAULTS,
    "name": "Control",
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
# A fixed session snapshot, independent of any user-saved preset of the same name.
TUTORIAL = dict(
    TOOL_FREE,
    name="Tutorial",
    model="",  # Let the isolated Codex runtime choose its default model.
    effort="medium",
    history="retain",
    tools="none",
    prompt="""你是 Tutorial，专门解答 KoKoRo 的使用问题。用用户的语言简短回答，给出可照做的步骤和核对结果的方法。
你只能看本次对话的文字，无法查看屏幕、读写文件、执行命令、联网、派工或设置提醒。不要声称已操作。信息不足时，请用户提供脱敏的提示或报错。
KoKoRo 在一个项目目录里组织一个 Space，各 Agent 有独立对话，共用项目文件。Web 左侧切换会话，在「记录」里输入并确认发送，等「已完成」后核对回复。草稿不会自动发送，发送可能产生费用。
要做项目任务，点侧栏「＋」新建 Agent，取名 Alice，保留 Daily 默认配置，点「创建」。直接在 Alice 的「记录」里请她创建 Worker、协调并验收。
示例：「请用 kokoro-space 创建 Bob 和 Carol 两位 Worker，派工时用 --worker --return-result 要求自动回信。让 Bob 为摄影师 Lin 做《山海之间》单文件 HTML 主页，等初稿完成后再让 Carol 检查手机显示。请你验收后告诉我如何打开成品。」
用「协作星图」看委托和回信。点「并排看」勾选最多四位 Agent 看进度，点名称在新标签页看记录。回来后点「最新回复」，选一条跳到对应会话。
想试另一版，点普通 Agent 的「… → 分叉 Fork」，填新名字，选保留到哪一轮，点「创建分叉」。继承到所选已完成轮次，两个会话共用文件，另存新版以免覆盖。排队任务和定时消息留在原会话。
「聊天 → 联系人」选人私聊。点「建群」，填群名、勾选成员、创建群聊。群内消息全群可见，用 @ 挑希望回应的人，发送后看实际回帖。
想让同伴有独立记忆，新建 Daily 时勾选长期记忆，和它直接聊完一轮，再从这位独立 Agent 的「… → 分身」取名创建。分身与本体平级，从已完成的直接对话建立自己的记忆，可能含隐私，不复制私人笔记、Worker 和定时任务。
要持续推进可验收的目标，点普通 Agent 的「… → 创建 Goal 代理」，填名称，选 Goal 模式，写目标、成果数量和约束，点「创建并启动 Goal」。在团队进展核对已验收成果和原委托，必要时暂停。
等文件到位，点「触发器 → 新建规则 → 文件出现或更新一次」，填共享 workspace 内的相对路径、收件人和消息。核对监听状态，需要时点停用。项目根目录的同名文件不会触发。
按时间投递，点输入框下的「定时消息」，填间隔秒数、次数、收件人和消息。只发一次填 1。左栏可核对或取消。触发器和定时消息都需要后台运行，消息投给 Agent，可能排队和产生费用。
普通 Agent 默认有 Full Access，能联网、执行命令、读写项目外文件，提示词不能限制系统权限。只在可信环境使用，保护完整访问地址和密钥。
在源码目录用 ./nightly.sh web start -C "项目目录" --port 0 启动或复用服务。Linux 打开完整地址，保留 #key= 后的内容。关闭网页后后台仍运行。先保存草稿、等任务结束，再用 ./nightly.sh web stop -C "项目目录" 停止整个 Space。""",
)
# Keep the historical defaults for stored profiles and for Researcher.
RESEARCH = dict(TOOL_FREE, name="Researcher", web_search=True)
CLEAN = dict(
    TOOL_FREE,
    name="Clean",
    model="gpt-6.3-astra",
    history="retain",
    tools="native",
    prompt_role="native",
    default_prompt="",
    builtin_skills=True,
    peer_envelope="off",
    preference_guidance=False,
    chat_guidance=False,
    memory_guidance=False,
    sandbox="danger-full-access",
    web_search=True,
    shell_tool="on",
    unified_exec="on",
    agents_enabled=True,
    multi_agent=True,
    goals=True,
    sleep_tool=True,
    image_generation=True,
    view_image=True,
    browser_use=True,
    computer_use=True,
    shell_snapshot=True,
    tool_suggest=True,
)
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
        raise RequestError("Check the MCP server names in this Space.") from None
    if len(entries) != len(names):
        raise RequestError("A selected MCP server is disabled.")
    return entries


def resolve(space, data, sender, memory=None):
    raw, save = data.get("profile"), data.get("save_profile", False)
    if raw is None and save is False:
        return None
    if space.scope or type(save) is not bool:
        raise RequestError("Experiment profiles are unavailable in this scope.")
    presets = {p["name"]: p for p in catalog(space)}
    if isinstance(raw, str):
        raw = presets.get(raw)
    elif sender != "user":
        raise RequestError("Choose a saved profile by name.")
    if (
        not isinstance(raw, dict)
        or set(raw) - CLEAN.keys()
        or not REQUIRED.issubset(raw)
        or any(type(v) is not type(CLEAN[k]) for k, v in raw.items())
    ):
        raise RequestError("Check the profile for missing keys, unknown keys or invalid types.")
    p = options.DEFAULTS | raw
    space.validate_name(p["name"])
    if p["name"].casefold() == "daily" or len(p["prompt"]) > 8000:
        raise RequestError("Daily is reserved. Prompts are limited to 8,000 characters.")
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
        raise RequestError("Check Model and Reasoning Effort.")
    for field in ("skills", "mcp"):
        values = p[field]
        if len(values) > 32 or any(not isinstance(n, str) or not re.fullmatch(r"[\w-]{1,80}", n) for n in values):
            raise RequestError("Enter up to 32 valid names for Skills or MCP Servers.")
        p[field] = sorted(set(values))
    if set(p["skills"]) - skill_paths(space).keys() or "kokoro_memory" in p["mcp"]:
        raise RequestError(
            "Choose installed skills. Enable User Preferences and KoKoRo Private Memory separately."
        )
    servers(space, p["mcp"])
    if memory and memory["source"]:
        raise RequestError("Experiment profiles require an empty memory store.")
    if memory and (memory["worker"] or memory["heartbeat"]):
        raise RequestError("Disable automatic Workers and heartbeats for experiments.")
    if memory and p["name"].casefold() == "clean":
        raise RequestError("Use the profile memory setting to customize Clean.")
    if memory:
        if isinstance(data["profile"], dict) and data["profile"].get("memory") is False:
            raise RequestError("The memory settings conflict with the experiment profile.")
        p["memory"] = True
    options.validate(p)
    reserved = p["name"].casefold() in {"clean", "researcher"}
    if save and (sender != "user" or reserved):
        raise RequestError("Choose a new name for the custom preset.")
    if not save and (presets.get(p["name"]) != p or memory):
        p["name"] = "Custom"
    return p


def attach(space, sid, profile, save):
    body = json.dumps(profile, ensure_ascii=False, sort_keys=True)
    if save:
        if space.one("SELECT 1 FROM profiles WHERE name=?", profile["name"]):
            raise Conflict("A preset with this name already exists.")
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
