"""Short public activity labels. Do not relay shell arguments or tool payloads."""

import re

STEPS = {
    "webSearch": "搜索网页", "fileChange": "修改文件", "commandExecution": "执行命令",
    "collabAgentToolCall": "协调子任务", "subAgentActivity": "跟进子任务",
    "imageGeneration": "生成图片", "imageView": "查看图片", "contextCompaction": "整理上下文",
    "plan": "更新计划", "mcpToolCall": "调用工具", "dynamicToolCall": "调用工具",
}


def step_label(kind, value=""):
    if kind == "commandExecution":
        # Only recognise known programs, never show a command string as a label.
        if re.search(r"\b(pytest|unittest|gradle|scripts\.verify|npm test|node --test)\b", value):
            return "运行检查"
        if re.search(r"\b(rg|grep|find)\b", value):
            return "查找文件和内容"
        if re.search(r"\b(cat|sed|head|tail)\b", value):
            return "查看文件"
        if re.search(r"\bgit\b", value):
            return "执行 Git 操作"
    if kind in ("mcpToolCall", "dynamicToolCall") and re.fullmatch(r"[a-zA-Z][\w.-]{0,60}", value):
        return "调用工具 · " + value
    return STEPS.get(kind)
