---
name: kokoro
description: 为当前主 Agent 创建 Goal 代理（旧称 KoKoRo 决策分身），支持普通对齐和带目标、成果数量、重点的 Goal 模式。用户要求建立分身或让分身自主推进时使用。仅讨论 KoKoRo 项目、查询进度或普通派工时无需创建。
---

Web 的「新建 Agent → KoKoRo」创建有长期记忆的独立本体。本技能只创建 Goal 代理。

使用同级 kokoro-space 的脚本。在本 Skill 目录运行以下命令，或将脚本路径换成绝对路径。

1. 用户给了名字就沿用，否则结合用途自行取一个简短独立的名字。用 `python3 ../kokoro-space/scripts/peers.py list` 确认自己的身份和可用名称。每次创建一个分身。
2. 普通模式先复述意图、偏好和待确认的问题，等用户给新任务。用户明确要直接推进具体目标时用 Goal，保留用户给的数量、重点和限制。数量按独立验收通过的成果计算，省略时为一项。
3. 核对返回的 name、sid 和 decision_sid，告诉用户在谁的下方查看分身、所用模式及目标。创建时系统自动带入已完成的对话，勿重复投递。超时先用 list 核对，避免重复创建。

```sh
python3 ../kokoro-space/scripts/peers.py kokoro 知意
python3 ../kokoro-space/scripts/peers.py kokoro 星策 --goal '完成独立可验证的交互改进' --count 5 --focus '优先 TUI，保留快捷键'
```

KoKoRo 本身只做决策，将执行委托给自己的 Worker。收到完成回信并核实验收证据后，在 Goal 模式下用 `python3 ../kokoro-space/scripts/peers.py goal-accept '成果名' '具体证据'` 登记一项。未达标则返工，达标即汇总并停止。

本命令新建的 Goal 默认每 30 分钟由独立巡检员检查进展。可用 `--patrol 15` 改间隔，`--patrol 0` 不创建巡检员，`--no-search` 关闭巡检联网调研。巡检员先检查团队，异常时先尝试修复并复验，正常时可按需调研。收到报告后由 KoKoRo 判断是否续办，先排除重复派工。报告不能用于 goal-accept。暂停或达标后巡检自动停止。
