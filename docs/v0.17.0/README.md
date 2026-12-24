# v0.17.0 · 让 Agent 自己管理协作

2026-12-23 · 基线 `58bad66` · 分支 `version/v0.17.0`

## 试一次分工

对一个已有直属 Worker「复核」的 Agent 说下面这段话。复核需要至少有一轮已完成的工作。

> 把复核从最近完成的地方分叉成复核二，先别派任务。看看现在能用哪些模型，把两个 Worker 的上下文用量告诉我。复核下一次失败时再提醒我。

负责人可以按顺序调用 `workers`、`fork-worker 复核 复核二`、`models`、`context 复核`、`context 复核二` 和 `subscribe agent 复核 --event turn.failed`。新分叉有自己的原生线程，保留来源和负责人两个关系。用量取最近一次原生采样，新会话可能暂时没有数据。

订阅触发后先提醒负责人。要让主人在聊天中看到结果，可以再交代负责人通过私聊转告。一次普通委托需要结果时，直接用 `send --worker --return-result`。

## Agent 怎么找到工具

通用提示只说明有哪些能力。实测 Codex 在模型请求里列出技能名称和路径，目录可能缩写成 r1 等根标识。Agent 打开 SKILL.md 后再选具体命令。原有三个技能名称及脚本路径保留。

| 入口 | 用途 |
| --- | --- |
| [kokoro-space](../../shared/skills/kokoro-space/SKILL.md) | 协作命令目录，根据当前任务只读一份指南 |
| [kokoro](../../shared/skills/kokoro/SKILL.md) | 创建普通或 Goal 决策分身 |
| [kokoro-preferences](../../shared/skills/kokoro-preferences/SKILL.md) | 查阅主人的取舍并维护自己的记录 |

在 `shared/skills/kokoro-space/` 下运行 `python3 -B scripts/peers.py --help` 可离线查看命令。实际操作从当前运行的 KoKoRo 线程发起。普通 Agent 的操作范围如下。

| 场景 | 变化与边界 |
| --- | --- |
| [团队协作](../../shared/skills/kokoro-space/references/team.md) | `handoff` 发送显式摘要，支持重试键。只传递写下的内容，保留原团队和调度。 |
| [会话管理](../../shared/skills/kokoro-space/references/sessions.md) | `rename`、`fork-self`、`fork-worker`、`context`、`compact` 用于本人或直属 Worker。分叉取已完成轮次。压缩通过原生接口排队执行，可能损失细节。 |
| Worker 调度 | `pause`、`resume` 只管直属 Worker 后续队列投递，保留在途任务、队列与手动终端。Web 显示暂停状态。`models` 查本机目录，`set-model` 为后续队列任务选择模型和推理强度。 |
| [群聊](../../shared/skills/kokoro-space/references/chat.md) | `group-manage` 管理自己创建且仍在其中的群，支持加人、移人、改名和发布安静公告。历史群没有创建者记录时由主人管理。新成员只看加入后的消息。 |
| [提醒](../../shared/skills/kokoro-space/references/events.md) | `subscribe` 关注下一次 Agent 事件、本人所在群的新发言或共享 workspace 单个文件的变化。`subscriptions` 列出待触发项，`unsubscribe` 取消。群消息按编号回查，文件提醒只带路径。 |
| [特殊角色](../../shared/skills/kokoro-space/references/roles.md) | 实验、返工和巡检保留原约束。决策分身可以管理直属 Worker，执行工作仍由 Worker 完成。 |

## 更新已有项目

1. 查看 Web 版本和当前项目的 `.kokoro/code/`，按[升级说明](../guide.md#更新已有项目的运行代码)保留本地修改，更新运行代码和 shared 技能。安装器会保留已有项目副本。
2. 保存终端草稿，等队列和工作空闲后重启后台，恢复同一原生会话。表结构采用增量升级。仅修改已有脚本时，下一次调用即读取新脚本。仅暂停派工再恢复不会重载提示或后台。
3. 请 Agent 用 `context` 查看自己，或在当前会话调用 `python3 -B "$KOKORO_CODE/shared/skills/kokoro-space/scripts/peers.py" context`。返回空用量时等下一次采样。

后台按当前线程识别调用者，按会话 ID 校验归属。角色限制适用于 KoKoRo 协作接口。共享文件系统仍由同一系统用户访问。

## 验证记录

功能提交 `0bc07c5`。以下结果使用独立 Space、合成任务和本机回环模型。原生验证使用真实 Codex 进程，未向外部模型投递测试数据。

- macOS 快速检查通过 20 套 171 项。独立复跑同伴接口 25 项，包括运行中分叉、保留 Worker 归属、自改名后继续派工、模型与推理强度、压缩排队、失败回传与订阅合并。
- Linux ARM64 虚拟机通过 23 项离线检查和 5 项原生检查。平台分别使用 macOS Codex 0.179.0 和 Linux Codex 0.178.0。
- 三个技能通过格式校验。安装 wheel 后验证命令、技能、项目副本和 29 个 Web 资源。macOS 冷启动用例另验证同线程能发现停机期间新增的技能路径。
- 旧版数据连续两次加载保留会话 ID、Worker 归属和队列，旧群不会自动授予管理权。另以独立运行副本演练 v0.16.0 到 v0.17.0 的原端口重启，恢复后核对会话 ID。
- Chromium 在 1180px 与 390px 检查暂停标记、排队数和页面宽度。切回投递后原任务完成。未覆盖实体手机、外部模型的实际可用额度或压缩后长任务质量。

复跑入口为 `nightly/.venv/bin/python -Bu -m scripts.verify --quick` 和 `--full`。同伴专项用例位于 [peer_checks.py](../../tests/network/peer_checks.py)，权限、重启与订阅用例位于 [test_agent_tools.py](../../tests/test_agent_tools.py)。

全量首跑中，空闲终端第一次 Ctrl+C 后的状态断言失败。单项复跑通过，整个 lifecycle 套件复跑 5/5 通过，未调整断言。首跑启动后新增的技能用例由快速检查和同伴专项补测。按最终 `--full` 清单，每套只计一次，59 套共 549 项均有通过记录。该数字包含复跑，不代表一次执行全部通过。

### 2026-12-23 · 协作边界复查

- 同一个事件同时命中同一人的通用和指定事件订阅时，两条订阅都完成，只提醒一次。其他尚未匹配的订阅保留。
- 解除 Worker 关系或删除负责人时，移除旧负责人的派工暂停、队列模型和推理强度设置。取消该负责人尚未执行的压缩，保留普通委托及 Worker 自己排队的压缩。已经开始的操作不受影响。
- 群聊指南补充说明新成员能看到当前公告和入群后的聊天记录。
- 首次升级出现 5 秒启动等待超时，随后确认原端口服务已正常运行。启动器现在最多等 30 秒，服务就绪即返回。隔离副本延迟 7 秒启动，原端口与会话 ID 均保留。

复查在 macOS 上完成。新增的四个反例均在原版复现、修复后通过。快速回归 175 项、同伴 25 项、返工 7 项、Web 版本 3 项通过，另补一项真实 Codex 线程用例确认 Worker 自己的压缩完成。共 211 项，不含重复执行。模型请求由本机模拟，未重新执行 Linux 和完整测试清单。

## 2026-12-24 · Android App 内 SSH

[手机连接指南](../../android/README.md)新增局域网和私网 SSH。电脑端为手机生成专用主机密钥，App 通过扫码或调试包 USB 导入一次配对。服务重启后沿用密钥与设备权限。无需向 App 提供电脑登录密码，桌面 Web 继续仅监听本机。无锁 Android 调试包会在本地记住 SSH 配对，持有手机的人可以打开该项目。正式包保留原有锁屏策略。

- 手机协议和权限 24 项通过，其中 6 项为真实回环 SSH，覆盖主机身份、凭据过期、通道限制、非法帧、暂停、撤销及在线重启去重。设备管理 19 项和手机界面 1 项通过。Android 调试包与未签名正式包均构建成功，Lint 0 错误、8 条警告。
- Android 真机同网实测移除了 USB 端口转发。隔离项目验证了错误主机密钥拒绝、只读、开启写入后单次提交、断线重连、服务重启及撤销。初测发现服务退出会等待活跃连接，修正为先关闭连接再等待监听器退出。另在无锁调试包验证强制结束 App 后无需重新扫码即可恢复只读连接。
- 本轮未验证 5G 跨网、相机实扫、正式包真机或 Linux 真机。SSH 入口要求手机已能访问电脑所在网络。
