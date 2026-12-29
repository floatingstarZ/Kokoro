"""Per-agent Codex environment. Never fall back to the daily server on failure."""

import json
import os
from pathlib import Path

from kokoro.codex.client import Codex
from kokoro.core import chat, long_memory, profile_options, profiles
from kokoro.core.archive import append, folder, stamp
from kokoro.errors import RequestError


def flags(p, skills):
    features = {k: p[k] for k in profile_options.FEATURES}
    for name in ("hooks", "shell_tool", "unified_exec"):
        setting = p[name]
        if setting == "auto":
            keep_default = p["memory"] if name == "hooks" else bool(skills)
            if keep_default:
                continue
            setting = "off"
        features[name] = setting == "on"
    result = [part for name, on in features.items() for part in ("--enable" if on else "--disable", name)]
    # Project docs are loaded explicitly below, never discovered from ancestor directories.
    return result + [
        "-c",
        "project_doc_max_bytes=0",
        "-c",
        "check_for_update_on_startup=" + json.dumps(p["check_for_update_on_startup"]),
    ]


def start(space, agent):
    profile = profiles.config(agent)
    # Machine credentials and caches stay outside the portable Space. Codex can
    # recover its session from the archive even after the temporary HOME is gone.
    client = Codex(space.cwd, space.home, space.port)
    try:
        root = Path(client.directory.name).resolve()
        home = folder(root / "codex")
        work = root / "work"
        if profile["workspace"] == "persistent":
            work = space.database.parent / "experiment-work" / agent["sid"]
        client.cwd = folder(work)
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
        if not profile["inherit_proxy"]:
            client.env = {k: v for k, v in client.env.items() if not k.lower().endswith("_proxy")}
        if profile["auth"] not in ("auto", "key"):
            client.env.pop("OPENAI_API_KEY", None)
        if profile["auth"] == "key" and not client.env.get("OPENAI_API_KEY"):
            raise RequestError("OPENAI_API_KEY is unavailable.")
        client.env.update(HOME=str(root), CODEX_HOME=str(home))
        (home / "sessions").symlink_to(folder(profiles.sessions(space, agent)), target_is_directory=True)
        auth = space.home / "auth.json"
        if profile["auth"] == "file" and not auth.is_file():
            raise RequestError("This Space has no auth.json file.")
        if profile["auth"] in ("auto", "file") and auth.is_file():
            (home / "auth.json").symlink_to(auth.resolve())
        available = profiles.skill_paths(space)
        if missing := set(profile["skills"]) - available.keys():
            raise RequestError("Unavailable skills — " + ", ".join(sorted(missing)))
        allowed = {name: available[name] for name in profile["skills"]}
        if profile["preferences"]:
            allowed["kokoro-preferences"] = space.skills / "kokoro-preferences"
        if any(path.parent == space.skills for path in allowed.values()):
            client.env.update(KOKORO_PORT=str(space.port), KOKORO_SPACE=str(space.archive.root))
            if "KOKORO_CODE" in os.environ:
                client.env["KOKORO_CODE"] = os.environ["KOKORO_CODE"]
            if profile["preferences"] and "KOKORO_PREFERENCES" in os.environ:
                client.env["KOKORO_PREFERENCES"] = os.environ["KOKORO_PREFERENCES"]
        for skill, path in allowed.items():
            (folder(home / "skills") / skill).symlink_to(path.resolve(), target_is_directory=True)
        client.flags = flags(profile, allowed)
        client.connect()
        client.experiment_skills = (
            []
            if profile_options.isolated(profile)
            else restrict_skills(client, allowed, builtin=profile["builtin_skills"])
        )
        return client
    except Exception:
        client.disconnect()
        raise


def restrict_skills(client, allowed, *, builtin=False):
    def active():
        result = client.request("skills/list", {"cwds": [str(client.cwd)], "forceReload": True})
        return [s for s in result["data"][0]["skills"] if s["enabled"]]

    # Built-in skills can appear even with an empty HOME. Only configure the
    # throwaway server and verify the result before the first model request.
    expected = {(path / "SKILL.md").resolve() for path in allowed.values()}
    for skill in active():
        path = Path(skill["path"]).resolve()
        if builtin and skill.get("scope") == "system":
            expected.add(path)
        if path not in expected:
            client.request(
                "skills/config/write", {"path": skill["path"], "enabled": False}
            )
    actual = active()
    if {Path(s["path"]).resolve() for s in actual} != expected:
        raise RequestError("Experiment stopped. The skills loaded by Codex differ from the profile.")
    return sorted(s["name"] for s in actual)


def options(space, agent, client):
    p = profiles.config(agent)
    isolated = profile_options.isolated(p)
    use_base = p["prompt_role"] == "base" or (p["prompt_role"] == "auto" and not isolated)
    guidance = ["" if use_base else p["prompt"], p["developer_instructions"]]
    if p["project_docs"]:
        doc = space.cwd / "AGENTS.md"
        if doc.is_symlink() or not doc.is_file() or doc.stat().st_size > p["project_doc_max_bytes"]:
            raise RequestError("Check that AGENTS.md exists, fits the size limit and is a regular file.")
        guidance.append(doc.read_text(encoding="utf-8"))
    if p["preferences"] and p["preference_guidance"]:
        guidance.append("用 kokoro-preferences 查阅用户偏好。")
    if p["chat"] and p["chat_guidance"] and "kokoro-space" in p["skills"]:
        guidance.append(chat.GUIDANCE)
    args = {
        "cwd": str(client.cwd),
        "sandbox": p["sandbox"],
        "approvalPolicy": p["approval_policy"],
        "baseInstructions": (p["prompt"] or p["default_prompt"]) if use_base else "",
        "developerInstructions": "\n".join(filter(None, guidance)),
        "config": {},
    }
    if agent["memory"]:
        original = args["developerInstructions"]
        target = dict(agent, thread=None) if profiles.transient(agent) else agent
        long_memory.configure(space, target, args, client=client, home=Path(client.env["CODEX_HOME"]))
        if not p["memory_guidance"]:
            args["developerInstructions"] = original
    if p["model"]:
        args["model"] = p["model"]
    # Omission lets Codex build the model prompt. Empty strings deliberately clear it.
    if p["prompt_role"] == "native":
        del args["baseInstructions"]
        if not args["developerInstructions"]:
            del args["developerInstructions"]
    config = args["config"]
    config["model_reasoning_effort"] = p["effort"]
    config["web_search"] = p["web_search_mode"] if p["web_search"] else "disabled"
    config["agents.enabled"] = p["agents_enabled"]
    for name in (
        "model_verbosity",
        "model_context_window",
        "model_auto_compact_token_limit",
        "tool_output_token_limit",
    ):
        if p[name] != profile_options.DEFAULTS[name]:
            config[name] = p[name]
    if p["web_search"] and p["search_mcp"] != "auto":
        args["useSearchMcp"] = p["search_mcp"] == "on"
    if p["allow_provider_model_fallback"] and (not agent["thread"] or profiles.transient(agent)):
        args["allowProviderModelFallback"] = True
    if p["service_tier"] != "default":
        args["serviceTier"] = p["service_tier"]
    if profiles.transient(agent):
        args["ephemeral"] = True
    if isolated:
        args.update(isolatedDynamicTools=True, environments=[], dynamicTools=[])
    for name, server in profiles.servers(space, p["mcp"]).items():
        config["mcp_servers." + name] = server
    return args


def turn_options(p):
    params = dict(effort=p["effort"])
    if p["model"]:
        params["model"] = p["model"]
    if p["summary"] != "default":
        params["summary"] = p["summary"]
    if p["output_schema"]:
        params["outputSchema"] = json.loads(p["output_schema"])
    return params


def replay(space, agent, client):
    """Only replay completed plain-text dialogue belonging to this SID."""
    log = client.experiment_manifest
    if not log["isolated"] or log["profile"]["history"] != "retain":
        return
    rows = space.rows(
        """SELECT id,body,output FROM messages
        WHERE target_sid=? AND state='completed' AND timer_id IS NULL AND id NOT LIKE 'chat-%'
        AND body != '' AND output != '' ORDER BY rowid DESC LIMIT ?""",
        agent["sid"],
        log["profile"]["replay_limit"] or -1,
    )
    rows.reverse()
    log["history_ids"] = [r["id"] for r in rows]
    if rows:
        items = [
            {"type": "message", "role": role, "content": [{"type": kind, "text": r[key]}]}
            for r in rows
            for role, kind, key in (("user", "input_text", "body"), ("assistant", "output_text", "output"))
        ]
        client.request("thread/inject_items", dict(threadId=log["thread"], items=items))


def manifest(agent, args, result, client):
    """Keep declared capabilities separate from the server's actual response."""
    thread = result["thread"]
    isolated = bool(args.get("isolatedDynamicTools"))
    if args.get("ephemeral") and thread.get("ephemeral") is not True:
        raise RequestError("Experiment stopped. Codex did not confirm an ephemeral thread.")
    if isolated and (result.get("isolatedDynamicTools") is not True or thread.get("environments") != []):
        raise RequestError("Experiment stopped. Codex did not confirm tool isolation.")
    return {
        "thread": thread["id"],
        "codex": thread.get("cliVersion"),
        "isolated": isolated,
        "profile": profiles.config(agent),
        "ephemeral": thread.get("ephemeral"),
        "model": result.get("model"),
        "effort": result.get("reasoningEffort"),
        "sandbox": result.get("sandbox"),
        "base": args.get("baseInstructions"),
        "developer": args.get("developerInstructions"),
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
