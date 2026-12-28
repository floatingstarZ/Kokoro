"""Shared form and validation for the configurable experiment runtime."""

import json

from kokoro.errors import RequestError


def field(group, label, default, *choices, help="", **limits):
    entry = dict(group=group, label=label, default=default, **limits)
    if choices:
        entry["choices"] = choices
    if help:
        entry["help"] = help
    return entry


FEATURES = (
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
TRISTATE = ("auto", "on", "off")
FIELDS = {
    "history": field(
        "Context",
        "Conversation History",
        "auto",
        "auto",
        "fresh",
        "retain",
        help="fresh starts a new conversation each turn. retain keeps prior turns. auto keeps them in native mode.",
    ),
    "tools": field(
        "Context",
        "Tool Mode",
        "auto",
        "auto",
        "none",
        "native",
        help="none disables all tools. native uses Codex tools. auto follows the capabilities you select.",
    ),
    "replay_limit": field(
        "Context",
        "Replay Limit (turns)",
        0,
        min=0,
        max=10000,
        help="Applies to retain without tools. Set 0 to replay all completed turns.",
    ),
    "memory": field(
        "Context",
        "KoKoRo Private Memory",
        False,
        help="Starts with an empty store and enables memory tools and hooks. Memory persists even with fresh history.",
    ),
    "peer_envelope": field(
        "Context",
        "Peer Message Prefix",
        "auto",
        *TRISTATE,
        help="auto adds the sender and reply instructions in native mode only.",
    ),
    "prompt_role": field(
        "Instructions",
        "Prompt Role",
        "auto",
        "auto",
        "base",
        "developer",
        "native",
        help="native keeps the Codex base prompt and appends any custom prompt to developerInstructions. "
        "auto uses developerInstructions without tools and baseInstructions with tools.",
    ),
    "builtin_skills": field(
        "Context",
        "Codex Built-in Skills",
        False,
        help="Keep enabled system skills in addition to explicitly selected skills.",
    ),
    "default_prompt": field(
        "Instructions", "Default Base Instructions", "Answer the user's request."
    ),
    "developer_instructions": field("Instructions", "Developer Instructions", ""),
    "preference_guidance": field("Instructions", "Preferences Guidance", True),
    "chat_guidance": field("Instructions", "Chat Guidance", True),
    "memory_guidance": field("Instructions", "Memory Guidance", True),
    "project_doc_max_bytes": field("Instructions", "AGENTS.md Size Limit (bytes)", 32768, min=1, max=1048576),
    "allow_provider_model_fallback": field("Reasoning & Output", "Allow Provider Model Fallback", False),
    "summary": field(
        "Reasoning & Output", "Reasoning Summary", "default", "default", "auto", "concise", "detailed", "none"
    ),
    "model_verbosity": field(
        "Reasoning & Output", "Model Verbosity", "default", "default", "low", "medium", "high"
    ),
    "service_tier": field("Reasoning & Output", "Service Tier", "default", "default", "fast", "flex"),
    **{
        k: field("Reasoning & Output", label, 0, min=0, max=100000000, help="Set 0 to use the Codex default.")
        for k, label in (
            ("model_context_window", "Context Window (tokens)"),
            ("model_auto_compact_token_limit", "Auto-Compact Token Limit"),
            ("tool_output_token_limit", "Tool Output Token Limit"),
        )
    },
    "output_schema": field(
        "Reasoning & Output",
        "Output Schema",
        "",
        help="Enter a JSON Schema or leave blank for free-form output. Requires model support.",
    ),
    "web_search_mode": field("Tools & Permissions", "Web Search Mode", "live", "live", "cached"),
    "search_mcp": field(
        "Tools & Permissions",
        "Use Search MCP",
        "auto",
        *TRISTATE,
        help="Only applies when Web Search is enabled. The server determines the available routes.",
    ),
    "shell_tool": field(
        "Tools & Permissions", "Shell Tool", "auto", *TRISTATE, help="auto follows the selected skills."
    ),
    "unified_exec": field("Tools & Permissions", "Unified Exec", "auto", *TRISTATE),
    "hooks": field("Tools & Permissions", "Hooks", "auto", *TRISTATE, help="auto follows KoKoRo Private Memory."),
    "agents_enabled": field("Tools & Permissions", "agents.enabled", False),
    "sandbox": field(
        "Tools & Permissions",
        "Sandbox Mode",
        "read-only",
        "read-only",
        "workspace-write",
        "danger-full-access",
        help="danger-full-access allows changes to host files, even in a temporary workspace.",
    ),
    "approval_policy": field(
        "Tools & Permissions", "Approval Policy", "never", "never", "on-request", "untrusted"
    ),
    "workspace": field(
        "Runtime",
        "Workspace",
        "temporary",
        "temporary",
        "persistent",
        help="persistent keeps files for this session, even with fresh history.",
    ),
    "auth": field(
        "Runtime",
        "Authentication",
        "auto",
        "auto",
        "file",
        "key",
        "none",
        help="auto uses available auth.json and API key credentials. Profiles store only the source.",
    ),
    "inherit_proxy": field("Runtime", "Inherit Proxy Variables", True),
    "check_for_update_on_startup": field("Runtime", "Check for Updates on Startup", False),
    **{key: field("Codex Feature Flags", key, False) for key in FEATURES},
}
DEFAULTS = {key: spec["default"] for key, spec in FIELDS.items()}
FIXED = {
    "Session": "Profiles are fixed at creation. Older presets use defaults for missing fields. Each Codex process gets a temporary HOME and CODEX_HOME.",
    "Credentials": "Exports exclude server credentials, paths and hook commands. Keep secrets out of prompts.",
    "Isolation": "Tool-free sessions use ephemeral threads. Native features depend on the Codex version, account and provider.",
    "Project": "Only the project root AGENTS.md can be loaded, and only when selected. Experiments start without heartbeats or automatic Workers.",
}


def validate(p):
    for key, spec in FIELDS.items():
        value = p[key]
        if "choices" in spec and value not in spec["choices"]:
            raise RequestError(f"Invalid option for {key}.")
        if "min" in spec and not spec["min"] <= value <= spec["max"]:
            raise RequestError(f"{key} is out of range.")
        if isinstance(value, str) and len(value) > 8000:
            raise RequestError(f"{key} is limited to 8,000 characters.")
    if p["output_schema"]:
        try:
            schema = json.loads(p["output_schema"])
        except (ValueError, RecursionError):
            raise RequestError("Invalid JSON in Output Schema.") from None
        if not isinstance(schema, dict):
            raise RequestError("Output Schema must be a JSON object.")
    if p["replay_limit"] and (p["history"] != "retain" or not isolated(p)):
        raise RequestError("Replay Limit requires retain history with tools disabled.")
    if p["memory"] and p["hooks"] == "off":
        raise RequestError("KoKoRo Private Memory requires Hooks.")
    if p["tools"] == "none" and (conflicts := native_options(p)):
        raise RequestError("Disable " + ", ".join(conflicts) + " or set Tool Mode to auto or native.")


def native_options(p):
    switches = (
        "preferences",
        "skills",
        "mcp",
        "web_search",
        "chat",
        "memory",
        "builtin_skills",
        "agents_enabled",
        *FEATURES,
    )
    return [k for k in switches if p[k]] + [
        k for k in ("hooks", "shell_tool", "unified_exec") if p[k] == "on"
    ]


def isolated(p):
    return p["tools"] == "none" or (p["tools"] == "auto" and not native_options(p))
