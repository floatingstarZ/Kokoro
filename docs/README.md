# KoKoRo 版本索引

| 版本或阶段 | 状态 | 阅读入口 |
| --- | --- | --- |
| 0.3.0 Web 实验版 | 平级 Agent，按工作目录共享 Space | [框架与时序图](v0.3.0/architecture.html) · [使用与设计](v0.3.0/README.md) · [Agent2Agent 测试](../exps/002_agent_network/README.md#agent2agent-验收) · [生命周期实验](../exps/002_agent_network/README.md) |
| 0.2.1-nightly | 当前默认版，已保存[本地检查点](../exps/002_agent_network/README.md#当前版本检查点) | [使用说明](../nightly/README.md) · [后台投递与恢复](v0.2.1/README.md) · [验证](v0.2.1/verification.json) · [来源](v0.2.1/provenance.json) |
| 0.2.0-nightly | 历史版本 | [设计](v0.2.0/README.md) · [验证](v0.2.0/verification.json) · [来源](v0.2.0/provenance.json) |
| 001 至 005r | 历史实验，沿用原编号 | [旧版备份说明](v0.2.0/README.md#8-旧版备份与首个日常版) · [实验索引](../exps/README.md) · [旧架构](architecture.html) · [app-server 原型](SESSION_CONTROL.md) |

仓库的 [Python 包配置](../pyproject.toml) 当前声明 `0.1.0`。旧实验编号与正式版本号没有一一对应关系，未核验的版本不补记为已发布。长期研究目标见 [个人化主动控制层](goal/Kokoro.md)。

新增版本在 `docs/v主版本.次版本.修订号/` 下建立 README，先写范围、验收和待定项。完成验证后再补使用说明、验证记录与来源，并在本表更新状态。历史版本保留当时的结论。

## 版本追加记录

从 2026-12-17 起，版本按时间顺序追加。上面的索引保留迁移前的状态。新版本创建独立的 `docs/vX.Y.Z/` 目录，在本页末尾追加版本、代码引用、验证结果和已知限制。同一版本的进展与更正追加到对应文档末尾，保留原记录。

### 2026-12-17 · 0.3.0 Web 实验版 · Git 基线

- 从 `ad6f993` 起，将原有实验、nightly、共享 Skill 和 Web 源码纳入 Git。检查点为 `ckpt/agent-network`。历史压缩包继续保存在本机，不追补发布标签。
- 采用 GitHub Flow。从 `main` 创建短期功能分支，按功能提交，在私有仓库通过 Pull Request 合入验证过的改动。用带说明的 `ckpt/<名称>` 标签保留实验节点，正式发布再打 `vX.Y.Z` 标签。已有标签保持不变。
- [公开仓库](https://github.com/floatingstarZ/Kokoro) 的 `main` 同步验收后的稳定版本。提交前检查暂存区，排除凭据、真实会话、数据库、录制、调研产物、归档和虚拟环境。
- [Web 与协作验收](../exps/002_agent_network/README.md)覆盖共享文件交接、失败通知、按名称委托、自动回传和后台定时消息。22 项 Web、14 项协作、63 项 nightly 回归通过。旧服务已完成的委托不会补发回信。
- 复现检查点时可用 `git worktree add --detach ../kokoro-check ckpt/agent-network` 在独立目录查看源码。运行环境和会话数据另行管理，代码回退不回退 SQLite。

### 2026-12-17 · 版本分支

从 0.3.0 开始，每个版本从稳定的 `main` 建立一个独立分支。当前使用 `version/v0.3.0`。同版按功能提交，阶段检查点同步验证 Linux，稳定后通过私有仓库的 Pull Request 合入 `main`。历史分支和标签保留，正式发布标签仍用 `vX.Y.Z`。

### 2026-12-17 · 0.3.0 默认启动入口

`kokoro` 默认进入当前目录的 Web 工作空间，显示服务状态并在本机 macOS 上打开 Chrome。原 0.2.1 选择器使用 `kokoro nightly`。详见[启动与兼容选项](v0.3.0/README.md#2026-12-17--默认入口更新)。

### 2026-12-17 · 0.3.0 TUI

在本机或 SSH 中运行 `kokoro tui`，用键盘管理 Web 的会话与定时消息，按 Enter 接入原生 CLI，按 Ctrl+] 返回列表。见[终端会话管理](v0.3.0/README.md#终端会话管理)。

### 2026-12-17 · TUI 快捷键更新

接入原生终端后，返回列表的快捷键已统一为 **Ctrl+Q**。见[返回列表改用 Ctrl+Q](v0.3.0/README.md#返回列表改用-ctrlq)。

### 2026-12-17 · 下一版计划 · 持久化 Worker

先完成 0.3.0 的 TUI 同步和验收，下一版再实现。Agent 可以自行创建并持续使用自己的 Worker，多次派发任务、接收结果，Worker 保留独立会话和任务上下文。Web 要能直接看出谁在使用哪个 Worker，并可查看其工作状态。

首版设计建议

- 分开记录两种关系。Fork 表示对话从哪里分出，Worker 表示谁长期负责谁的任务。已有分叉保持原关系，普通的一次委派也不自动建立绑定。
- 使用会话 SID 保存绑定，复用现有投递和回传机制。按需唤起 Worker，空闲时不要求终端常开。
- Web 沿用可折叠层级，给 Worker 加独立标记，支持双向跳转。解除绑定保留历史，避免误删。

验收场景：同一 Agent 连续两次委派，第二次能接上第一次的结果。双方改名、关闭终端、重启服务后，仍能找到同一 Worker。Web 能区分分叉来源与长期协作关系。

## 0.4.0 · 持久 Worker

0.3.0 通过私有 PR #2 合入 `main`。从合并提交 `02c8e98` 创建 `version/v0.4.0`。见[持久 Worker 的使用、关系与迁移](v0.4.0/README.md)。

### 2026-12-17 · 0.4.0 终端搜索修正

[终端搜索的选择与回车](v0.4.0/README.md#2026-12-17--终端搜索的选择与回车)说明同名会话替换后的重新选择，以及连续输入搜索词、方向键和回车时的接入顺序。

## 0.5.0 · 有上限的自主返工

从 `3138b5e` 开始，见[显式授权、按回信派工、查停与隔离验收](v0.5.0/README.md)。

## 0.6.0 · 决策对齐试验

从 Web 会话记录中选取历史决策点，预览前文、独立试答、揭晓原话并导出反馈。见[使用步骤、模型配置与试答边界](v0.6.0/README.md)。

## 0.7.0 · Fork 方案对照

在会话的 **… → Fork 方案对照** 中查看分歧起点，选择答复并编辑带来源的合并草稿。见[操作步骤与范围](v0.7.0/README.md)。

## 0.8.0 · 星图里的原生 Subagent

基线 `3138b5e`，分支 `version/v0.8.0`。见[展开子代理、证据边界和隔离演示](v0.8.0/README.md)。

## 0.9.0 · SSH 团队观察台

在 `kokoro tui` 选中负责人按 **w** 查看团队委派、执行结果和回信。见[观察台操作、数据范围与搜索修复](v0.9.0/README.md)。

## 0.10.0 · 六版集成

[从独立工作树启动与复验](v0.10.0/README.md)涵盖持久 Worker 和搜索保护、有限返工、决策对齐、Fork 对照、原生子代理星图及 SSH 团队观察台。

## 0.11.0 · KoKoRo 决策分身

[普通对齐、Goal 自主推进和创建 Skill](v0.11.0/README.md)说明如何让主 Agent 创建自己的 KoKoRo、设定验收数量和重点、跟踪进度及暂停派工。

v0.11.0 [并发上限更正](v0.11.0/README.md#更正--20-个名额只限制同时运行的-agent)将 20 个名额用于同时运行的 Agent，开放会话数量不限。

### 0.11.0 · 当前分支使用指南

从[快速开始](../README.md#快速开始)进入，或按任务查阅[使用指南](v0.11.0/guide.md)。已有服务先读[多页接入](v0.11.0/guide.md#并排打开两个会话)和[升级与 Goal 恢复限制](v0.11.0/guide.md#试用升级和迁移)。早期版本的入口与限制保留作历史记录。

**v0.11.0 更正**　包含 `ed95340` 的后台已修复旧版 Goal 分身在服务重启后无法接入终端的问题。见[适用范围与升级步骤](v0.11.0/guide.md#goal-重启恢复已修复)和[复验记录](v0.11.0/README.md#goal-终端恢复修复)。

v0.11.0 支持从 Web 页脚[检查是否需要刷新或重启](v0.11.0/guide.md#刷新页面还是重启后台)。[版本检查记录](v0.11.0/README.md#web-运行版本与更新检查)包含同版更新和旧后台兼容性验证。

**v0.11.0 版本检查更正**　含 `e1038f1` 的 Web 修复了同秒等长修改后仍执行旧缓存却显示同步的问题。见[首次升级操作](v0.11.0/guide.md#旧缓存误报同步已修复)和[复验记录](v0.11.0/README.md#web-启动时绕过旧字节码)。

v0.11.0 从 `22535d5` 起支持在侧栏[跨 Agent 查看最新回复](v0.11.0/guide.md#跨-agent-查看最新回复)，点摘要可直接定位具体轮次。[实现与复验记录](v0.11.0/README.md#跨-agent-查看最新回复)

**v0.11.0 最新回复更正**　含 `e0177a0` 的页面已修复定位后追问不跟随，以及删除其他 Agent 后已读回复重新标新。见[使用与刷新步骤](v0.11.0/guide.md#最新回复定位后继续追问)和[复验记录](v0.11.0/README.md#最新回复定位跟随与已读回流修复)。

**v0.11.0 记录页更正**　含 `0a7435f` 的页面修复了满 100 条后阅读位置跳动的问题。见[阅读位置与适用范围](v0.11.0/guide.md#记录满-100-条时的阅读位置)和[满窗口复验记录](v0.11.0/README.md#满窗口记录的阅读位置修复)。

### 0.11.0 · 稳定分支更新

`main` 从 v0.3.0 更新至 v0.11.0，包含持久 Worker、决策分身、Goal 和跨 Agent 最新回复。见[快速开始](../README.md#快速开始)、[稳定分支与版本选择](v0.11.0/guide.md#稳定分支与版本选择)和[合入前验收](v0.11.0/README.md#合入前验收)。

### 0.12.0 · 共享用户偏好

首次记录时为每个 Agent 生成独立 Markdown。跨 Space 检索，按稳定 SID 维护，改名继续使用原文件。见[使用示例、共享边界与隔离验收](v0.12.0/README.md)和[偏好 Skill](../shared/skills/kokoro-preferences/SKILL.md)。

### 0.12.0 · Goal 独立巡检

[创建选项、团队关系、巡检时序与验证](v0.12.0/README.md#goal-独立巡检)。巡检员检查运行状态、尝试修复并按需提供建议，主 KoKoRo 决定后续派工与验收。

### 开发分支 · main_test

[源码与故障排查](maintenance.md)说明运行目录、测试入口、服务探测和 Web 错误码。基线为 v0.11.0。

### 0.12.0 · Web 与 TUI 体验

[合入 main_test 后的体验改进](v0.12.0/README.md#合入-main_test-后的体验改进)涵盖跨会话续读、协作追踪、定时消息纠错与核对、窄屏查找和新测试入口。

### 0.12.0 · 合入前候选版

2026-12-18 · `main` 仍为 v0.11.0（`b51f330`）。候选源码基线 `1a94fa0`，本机已试用 Web 和 TUI，并以默认布局和独立状态根演练停机升级及备份回退。发行安装和最终集成结果待确认。[候选发布说明](v0.12.0/README.md#候选发布说明) · [首次使用](guide.md) · [升级与回退](guide.md#升级与回退) · [排障](guide.md#排障) · [源码验证](verification.md)

早期索引中的默认版本、包版本、个人工作目录和实验路径反映当时的环境。当前按[首页](../README.md)和[包配置](../pyproject.toml)核对，项目路径请用自己的绝对路径。原网络实验的会话逻辑见 [core](../src/kokoro/core/)，原生通信见 [codex](../src/kokoro/codex/)，浏览器和终端入口见 [web](../src/kokoro/web/) 与 [tui](../src/kokoro/tui/)。历史材料见[实验目录](../exps/README.md)和[设计与研究归档](archive/README.md)。

查阅 v0.3.0 旧命令时，`-C` 后的示例路径请替换成自己的项目目录（如 `-C "$PWD"`）。早期架构图与版本记录里的源码链接按[旧源码路径对照](../exps/002_agent_network/README.md#旧源码路径对照)查找。

### v0.12.0 交付说明

[功能、兼容性和跨平台验收](v0.12.0/README.md#v0120-交付说明) · [新用户指南](guide.md) · [完整测试入口](verification.md) · [第三方资源](../THIRD_PARTY_NOTICES.md)

### v0.13.0 项目工作空间

[项目内存储、旧版迁移与备份](v0.13.0/README.md)

### v0.13.0 · 公开主线与协作体验

2026-12-21 · [公开仓库 PR #1](https://github.com/floatingstarZ/Kokoro/pull/1) 已合入 [main（a0f1a7a）](https://github.com/floatingstarZ/Kokoro/commit/a0f1a7a79374d35275ca3f7f4b6034c9fca2c057)。从本版起，开发与合并均在公开仓库进行。各版从稳定的 `main` 创建 `version/vX.Y.Z` 分支，验收后经 Pull Request 合入。页首的 nightly 和包版本信息属于早期记录。当前包版本由 [WEB_VERSION](../src/kokoro/runtime.py) 提供。

[项目迁移与运行代码](v0.13.0/README.md) · [记录检索与字号](guide.md#找会话和找记录) · [星图与 Goal 验收](guide.md#追踪委托与回信) · [TUI 与 SSH](guide.md#在终端接着用) · [两端验证及限制](verification.md#本版验收) · [维护与排障](maintenance.md)

### v0.14.0 · 多窗口和上手体验

2026-12-21 · [版本日志与验证](v0.14.0/README.md) · [第一次使用](guide.md#第一次使用) · [多开和并排看](guide.md#多开和并排看) · [记忆点、模板与草稿](guide.md#记忆点模板与草稿) · [更新已有项目](guide.md#更新已有项目的运行代码)

2026-12-21 · [Android 跨网络原型与 USB 配对](v0.14.0/README.md#2026-12-21--android-跨网络原型)

2026-12-21 · [Android App 与设备管理](v0.14.0/README.md#2026-12-21--android-app-与电脑设备管理) · [安装、配对和访问控制](../android/README.md)

2026-12-21 · [飞书私聊与任务回传](feishu.md) · [手机直连与固定入口](../android/README.md#方式一--kokoro-直连) · [集成验证与限制](v0.14.0/README.md#联合验证)

2026-12-22 · [Android 真机直连验收](v0.14.0/README.md#2026-12-22--android-真机直连与调试) · [调试模式与日志](../android/README.md#真机调试)

2026-12-22 · [手机断线恢复与实测](v0.14.0/README.md#2026-12-22--手机断线恢复) · [合入前复验](verification.md#合入前复验)

2026-12-22 · [v0.15.0 聊天、群公告与成员状态](v0.15.0/README.md)

2026-12-23 · [v0.16.0 个人收件箱、补看、话题和安静旁听](v0.16.0/README.md)

2026-12-23 · [实验 001 · 长期自主研发](../experiments/001_autonomous_research/) · [设计](../experiments/001_autonomous_research/docs/DESIGN.html) · [验证记录](../experiments/001_autonomous_research/docs/VERIFICATION.md)

2026-12-23 · [v0.17.0 Agent 协作技能、会话管理与一次性订阅](v0.17.0/README.md)

2026-12-24 · [Android App 内 SSH 隧道与首次配对](../android/README.md#app-内-ssh-隧道) · [v0.17.0 手机验证](v0.17.0/README.md#2026-12-24--android-app-内-ssh)

2026-12-24 · [v0.17.0 KoKoRo 长期记忆与持久执行 Worker](v0.17.0/README.md#2026-12-24--kokoro-长期记忆与持久执行-worker)

2026-12-24 · [Luna 与记忆图 · 交互式 HTML](v0.17.0/memory-design.html) · [Android 账号登录与设备重连](../android/README.md#第一次登录)

2026-12-24 · [联想超时、本地检索与跨平台验证](v0.17.0/README.md#2026-12-24--联想超时与本地检索)

2026-12-28 · [Web 实验配置速查 · 60 个字段、可选值和 Clean 默认值](v0.17.0/web-profile-reference.md)

2026-12-29 · [v0.17.1 macOS 桌面端与程序坞角标](v0.17.1/README.md) · [构建说明](../macos/README.md) · 源码 `805158f`，macOS 和 Linux 各通过 284 项快速检查，原生窗口仅在 macOS 验证。

2026-12-29 · [v0.17.2 安装助手与 Tutorial 答疑](v0.17.2/README.md) · [90 秒互动教程](v0.17.2/tour.html) · 代码 `330215e`，macOS 和 Linux 各通过 289 项快速检查。

2026-12-29 · [v0.17.2 进阶篇](v0.17.2/README.md#2026-12-29--进阶篇上线) · [3 分钟互动教程](v0.17.2/tour.html) · 新增 Fork、聊天、分身、Goal 代理、触发器和定时消息。

2026-12-30 · [Android 0.18.0 扫码配对与 iroh](v0.18.0/README.md#2026-12-30--手机扫码配对) · [首次连接](../android/README.md#扫码连接电脑)

2026-12-30 · [Android 0.18.0 离线记录与重连同步](v0.18.0/README.md#2026-12-30--手机离线记录) · [离线使用](../android/README.md#离线看消息)

2026-12-30 · [Android 0.18.0 增量同步、执行步骤与回执](v0.18.0/README.md#2026-12-30--手机增量同步与发送回执)
