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


FEATURES = {
    "apps": "应用连接",
    "plugins": "插件",
    "memories": "Codex 原生记忆",
    "external_agent_memory_import": "外部 Agent 记忆导入",
    "multi_agent": "多智能体",
    "multi_agent_v2": "多智能体 v2",
    "goals": "目标",
    "sleep_tool": "等待工具",
    "image_generation": "图片生成",
    "view_image": "查看图片",
    "skill_mcp_dependency_install": "技能依赖安装",
    "browser_use": "浏览器",
    "computer_use": "电脑操作",
    "shell_snapshot": "Shell 快照",
    "statsig_gates": "远程功能门控",
    "daemon_auto_start": "自动启动守护程序",
    "tool_suggest": "工具建议",
}
TRISTATE = ("auto", "on", "off")
FIELDS = {
    "history": field(
        "上下文",
        "历史",
        "auto",
        "auto",
        "fresh",
        "retain",
        help="fresh 每轮重开，retain 保留。auto 仅在使用原生工具时续接。",
    ),
    "tools": field(
        "上下文",
        "工具环境",
        "auto",
        "auto",
        "none",
        "native",
        help="none 严格零工具，native 使用原生环境。auto 随所选能力切换。",
    ),
    "replay_limit": field(
        "上下文", "零工具回放轮数", 0, min=0, max=10000, help="仅 retain + 零工具有效，0 回放全部已完成对话。"
    ),
    "memory": field(
        "上下文", "KoKoRo 私有记忆", False, help="新建独立空库，挂载记忆工具和 Hook。即使每轮重开，记忆仍可跨轮。"
    ),
    "peer_envelope": field(
        "上下文", "委托来源提示", "auto", *TRISTATE, help="auto 仅在原生环境添加发件人和回传提示。"
    ),
    "prompt_role": field(
        "提示与注入",
        "提示词位置",
        "auto",
        "auto",
        "base",
        "developer",
        help="auto 在零工具时用 developer，在原生环境用 base。",
    ),
    "default_prompt": field("提示与注入", "base 为空时的默认提示", "Answer the user's request."),
    "developer_instructions": field("提示与注入", "附加开发者指令", ""),
    "preference_guidance": field("提示与注入", "加载偏好技能时提示查阅", True),
    "chat_guidance": field("提示与注入", "聊天和协作技能启用时附加说明", True),
    "memory_guidance": field("提示与注入", "启用私有记忆时附加说明", True),
    "project_doc_max_bytes": field("提示与注入", "项目文档上限（字节）", 32768, min=1, max=1048576),
    "allow_provider_model_fallback": field("推理与输出", "允许提供方在启动时替换不可用模型", False),
    "summary": field("推理与输出", "推理摘要", "default", "default", "auto", "concise", "detailed", "none"),
    "model_verbosity": field("推理与输出", "回答详略", "default", "default", "low", "medium", "high"),
    "service_tier": field("推理与输出", "服务档位", "default", "default", "fast", "flex"),
    **{
        k: field("推理与输出", label, 0, min=0, max=100000000, help="0 沿用原生默认值。")
        for k, label in (
            ("model_context_window", "上下文窗口（token）"),
            ("model_auto_compact_token_limit", "自动压缩阈值（token）"),
            ("tool_output_token_limit", "工具输出上限（token）"),
        )
    },
    "output_schema": field("推理与输出", "输出 JSON Schema", "", help="留空不约束。模型和服务须支持所选参数。"),
    "web_search_mode": field("工具与权限", "开启网页搜索后的模式", "live", "live", "cached"),
    "search_mcp": field(
        "工具与权限", "使用 MCP 路由搜索", "auto", *TRISTATE, help="仅作用于已启用的搜索，可用路径由服务端决定。"
    ),
    "shell_tool": field("工具与权限", "Shell 工具", "auto", *TRISTATE, help="auto 随技能启用。"),
    "unified_exec": field("工具与权限", "统一执行", "auto", *TRISTATE),
    "hooks": field("工具与权限", "Hooks", "auto", *TRISTATE, help="auto 随私有记忆启用。"),
    "agents_enabled": field("工具与权限", "原生 agents.enabled", False),
    "sandbox": field(
        "工具与权限",
        "文件沙箱",
        "read-only",
        "read-only",
        "workspace-write",
        "danger-full-access",
        help="完全访问可修改主机文件。临时目录无法隔离主机。",
    ),
    "approval_policy": field("工具与权限", "操作审批", "never", "never", "on-request", "untrusted"),
    "workspace": field(
        "启动环境",
        "工作目录",
        "temporary",
        "temporary",
        "persistent",
        help="persistent 按会话独立留存文件，fresh 不清空文件。",
    ),
    "auth": field(
        "启动环境",
        "凭据来源",
        "auto",
        "auto",
        "file",
        "key",
        "none",
        help="auto 沿用可用的 auth.json 和 API Key。仅保存来源，不保存凭据。",
    ),
    "inherit_proxy": field("启动环境", "继承代理环境变量", True),
    "check_for_update_on_startup": field("启动环境", "启动时检查更新", False),
    **{k: field("Codex 功能", label + " · " + k, False) for k, label in FEATURES.items()},
}
DEFAULTS = {key: spec["default"] for key, spec in FIELDS.items()}
FIXED = {
    "会话": "创建时冻结，沿用旧预设的缺省值。每次独立启动 Codex，HOME 与 CODEX_HOME 临时生成。",
    "凭据": "不导出连接参数、密钥、路径和 Hook 命令。请勿把秘密写入提示词。",
    "隔离": "零工具使用临时线程。原生功能依赖安装版本、账号和服务，开启选项不保证可用。",
    "项目": "关闭原生文档发现，仅按开关加载项目根 AGENTS.md。实验不自动启用心跳或创建 Worker。",
}


def validate(p):
    for key, spec in FIELDS.items():
        value = p[key]
        if "choices" in spec and value not in spec["choices"]:
            raise RequestError(f"{key} 选项无效")
        if "min" in spec and not spec["min"] <= value <= spec["max"]:
            raise RequestError(f"{key} 超出范围")
        if isinstance(value, str) and len(value) > 8000:
            raise RequestError(f"{key} 最多 8000 字")
    if p["output_schema"]:
        try:
            schema = json.loads(p["output_schema"])
        except (ValueError, RecursionError):
            raise RequestError("输出 JSON Schema 无效") from None
        if not isinstance(schema, dict):
            raise RequestError("输出 JSON Schema 须为对象")
    if p["replay_limit"] and (p["history"] != "retain" or not isolated(p)):
        raise RequestError("回放轮数仅适用于保留历史的零工具模式")
    if p["memory"] and p["hooks"] == "off":
        raise RequestError("KoKoRo 私有记忆需要 Hooks")
    if p["tools"] == "none" and (conflicts := native_options(p)):
        raise RequestError("零工具与 " + "、".join(conflicts) + " 冲突，请关闭这些选项或改用 auto / native")


def native_options(p):
    switches = ("preferences", "skills", "mcp", "web_search", "chat", "memory", "agents_enabled", *FEATURES)
    return [k for k in switches if p[k]] + [k for k in ("hooks", "shell_tool", "unified_exec") if p[k] == "on"]


def isolated(p):
    return p["tools"] == "none" or (p["tools"] == "auto" and not native_options(p))
