"""Per-agent Codex environment. Never fall back to the daily server on failure."""

import json
import os
from pathlib import Path

from kokoro.codex.client import Codex
from kokoro.core import chat, long_memory, profiles
from kokoro.core.archive import append, folder, stamp
from kokoro.errors import RequestError

_DISABLED = (
    "apps",
    "plugins",
    "memories",
    "external_agent_memory_import",
    "multi_agent",
    "multi_agent_v2",
    "goals",
    "sleep_tool",
    "image_generation",
    "view_image",
    "skill_mcp_dependency_install",
    "browser_use",
    "computer_use",
    "shell_snapshot",
    "statsig_gates",
    "daemon_auto_start",
    "tool_suggest",
)


def start(space, agent):
    profile = json.loads(agent["profile"])
    # Machine credentials and caches stay outside the portable Space. Codex can
    # recover its session from the archive even after the temporary HOME is gone.
    client = Codex(space.cwd, space.home, space.port)
    try:
        root = Path(client.directory.name).resolve()
        home = folder(root / "codex")
        client.cwd = folder(root / "work")
        client.env = {
            k: v
            for k, v in client.env.items()
            if k.lower()
            in {
                "path",
                "lang",
                "lc_all",
                "shell",
                "tmpdir",
                "https_proxy",
                "http_proxy",
                "all_proxy",
                "no_proxy",
                "ssl_cert_file",
                "ssl_cert_dir",
                "openai_api_key",
            }
        }
        client.env.update(HOME=str(root), CODEX_HOME=str(home))
        (home / "sessions").symlink_to(folder(profiles.sessions(space, agent)), target_is_directory=True)
        auth = space.home / "auth.json"
        if auth.is_file():
            (home / "auth.json").symlink_to(auth.resolve())
        allowed = set(profile["skills"])
        if profile["preferences"]:
            allowed.add("kokoro-preferences")
        if allowed:
            client.env.update(KOKORO_PORT=str(space.port), KOKORO_SPACE=str(space.archive.root))
            if "KOKORO_CODE" in os.environ:
                client.env["KOKORO_CODE"] = os.environ["KOKORO_CODE"]
            if profile["preferences"] and "KOKORO_PREFERENCES" in os.environ:
                client.env["KOKORO_PREFERENCES"] = os.environ["KOKORO_PREFERENCES"]
            for skill in sorted(allowed):
                (folder(home / "skills") / skill).symlink_to(space.skills / skill, target_is_directory=True)
        disabled = list(_DISABLED)
        if not agent["memory"]:
            disabled.append("hooks")
        if not allowed:
            disabled.extend(("shell_tool", "unified_exec"))
        client.flags = [part for feature in disabled for part in ("--disable", feature)]
        client.flags += ["-c", "project_doc_max_bytes=0", "-c", "check_for_update_on_startup=false"]
        client.connect()
        client.experiment_skills = (
            [] if profiles.stateless(agent) else restrict_skills(client, allowed, space.skills)
        )
        return client
    except Exception:
        client.disconnect()
        raise


def restrict_skills(client, allowed, root):
    def active():
        result = client.request("skills/list", {"cwds": [str(client.cwd)], "forceReload": True})
        return [s for s in result["data"][0]["skills"] if s["enabled"]]

    # Built-in skills can appear even with an empty HOME. Only configure the
    # throwaway server and verify the result before the first model request.
    expected = {(root / name / "SKILL.md").resolve() for name in allowed}
    for skill in active():
        if Path(skill["path"]).resolve() not in expected:
            client.request("skills/config/write", {"path": skill["path"], "enabled": False})
    actual = active()
    if {Path(s["path"]).resolve() for s in actual} != expected:
        raise RequestError("Codex 实际加载的技能与实验白名单不符，已停止")
    return sorted(s["name"] for s in actual)


def options(space, agent, client):
    p = json.loads(agent["profile"])
    guidance = []
    if p["project_docs"]:
        doc = space.cwd / "AGENTS.md"
        if doc.is_symlink() or not doc.is_file() or doc.stat().st_size > 32768:
            raise RequestError("请核对工作目录 AGENTS.md（最多 32 KiB，不接受链接）")
        guidance.append(doc.read_text(encoding="utf-8"))
    if p["preferences"]:
        guidance.append("用 kokoro-preferences 查阅用户偏好。")
    if p["chat"] and "kokoro-space" in p["skills"]:
        guidance.append(chat.GUIDANCE)
    args = {
        "cwd": str(client.cwd),
        "sandbox": "read-only",
        "approvalPolicy": "never",
        "baseInstructions": p["prompt"] or "Answer the user's request.",
        "developerInstructions": "\n".join(guidance),
        "config": {},
    }
    if agent["memory"]:
        long_memory.configure(space, agent, args, client=client, home=Path(client.env["CODEX_HOME"]))
    args["model"] = p["model"]
    config = args["config"]
    config["model_reasoning_effort"] = p["effort"]
    config["web_search"] = "live" if p["web_search"] else "disabled"
    config["agents.enabled"] = False
    if profiles.stateless(agent):
        # Some models repeat baseInstructions when developerInstructions is empty.
        # An explicit empty base also allows a genuine user-only control.
        args.update(
            ephemeral=True,
            isolatedDynamicTools=True,
            environments=[],
            dynamicTools=[],
            baseInstructions="",
            developerInstructions="\n".join(filter(None, [p["prompt"], *guidance])),
        )
    for name, server in profiles.servers(space, p["mcp"]).items():
        config["mcp_servers." + name] = server
    return args


def manifest(agent, args, result, client):
    """Keep declared capabilities separate from the server's actual response."""
    thread = result["thread"]
    isolated = bool(args.get("isolatedDynamicTools"))
    if isolated and (
        result.get("isolatedDynamicTools") is not True
        or thread.get("ephemeral") is not True
        or thread.get("environments") != []
    ):
        raise RequestError("Codex 未确认临时线程与工具隔离，已停止实验")
    return {
        "thread": thread["id"],
        "codex": thread.get("cliVersion"),
        "isolated": isolated,
        "profile": json.loads(agent["profile"]),
        "model": result.get("model"),
        "effort": result.get("reasoningEffort"),
        "sandbox": result.get("sandbox"),
        "base": args["baseInstructions"],
        "developer": args["developerInstructions"],
        "skills": client.experiment_skills,
        "memory": bool(agent["memory"]),
        "mcp": sorted(k.split(".", 1)[1] for k in args["config"] if k.startswith("mcp_servers.")),
    }


def record(space, message, client):
    """Link every attempted turn to its configuration without copying MCP credentials."""
    append(
        space.archive.agents / message["name"] / "experiment.jsonl",
        dict(client.experiment_manifest, at=stamp(), message=message["id"]),
    )
