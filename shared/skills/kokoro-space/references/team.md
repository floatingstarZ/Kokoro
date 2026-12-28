# 团队协作
共享入口是 kokoro-space 技能目录的 `scripts/peers.py`。用它的绝对路径在当前 Codex 会话执行，以下示例假设已进入本 Skill 目录。可运行 `python3 scripts/peers.py --help` 查看现有命令。

```sh
python3 scripts/peers.py list
python3 scripts/peers.py create qa
python3 scripts/peers.py read qa --limit 5
python3 scripts/peers.py send qa '请检查测试并在最终答复中报告结果' --return-result --key review-731
python3 scripts/peers.py reply '检查结果在 workspace/review.md' --key result-731
python3 scripts/peers.py status MESSAGE_ID
```

- 用 list 的 self 确认当前身份，按完整名称选择同一 Space 的目标。
- send 只确认入队。保存返回的 id。用户要对方回信、汇报或返回结果时，优先使用 send --return-result。成功完成后 runner 将最终答复回传一次，已手动 reply 则不重复，失败、中断或无正文时请用 status 核实。发出后可结束当前轮，自己的下一轮才能接收回信。status 加消息 ID 可查询执行状态、结果和直接回信的 ID。
- 回复本轮直接来信时使用 reply，避免按旧名误投。用户输入、定时和规则触发的轮次无可回复的直接消息。不要自动回信形成循环。
- send、reply、timer 可选 --key。首次提交时为每件事选新键，重试必须复用原键和原参数。示例键仅示意。没有键时先通过 read 或 list 核对。定时任务只创建一次，告知目标、间隔、次数及取消 ID。
- 用户要求改进操作时，直接编辑这里的脚本和相应示例。编排、参数、筛选和输出可在脚本里改，下一次运行即生效。优先用只读命令验证，投递测试用隔离 Space。改动会影响共享这份 Skill 的其他 Agent。

## KoKoRo 决策分身

主 Agent 创建自己的分身时使用同级 `kokoro` Skill。每个 Space 最多同时运行 20 个 Agent，空闲会话不占名额，超出并发上限的委托会排队，先用 list 确认已有分工，优先复用自己的 Worker。普通 send 不限消息层数，无需处理的回信到此结束。

Goal 分身用 `python3 scripts/peers.py goal-accept '成果名' '具体证据'` 验收当前直属 Worker 的完成回信。每项只计一次，达标后停止派工。

## 持久 Worker

用 `workers` 找到自己的 Worker，按需复用或新建。新 Worker 有独立上下文，收到任务才启动。

```sh
python3 scripts/peers.py workers
python3 scripts/peers.py worker 校对
python3 scripts/peers.py send 校对 '检查这次修改并报告结果' --worker --return-result --key check-731
```

`--worker` 在入队前核对归属。按上面的回传约定查询结果。用户要求结束长期关系时，`python3 scripts/peers.py release 校对` 仅解除关联，历史和已派的普通任务保留。解除任一授权成员的关联会停止涉及该成员的整项有限返工，撤销排队中的返工消息。归属不改变 Space 内的访问权限。


## 交接

`handoff` 给已有同伴发一条带项目交接标记的直接消息。只写继续工作需要的目标、已有证据、未决项和下一步。它复用 send 的队列、状态和重试键，保留原线程、Worker 归属与定时设置。需要复制历史用 fork-self，需要结果回传用 send --return-result。

```sh
python3 scripts/peers.py handoff 接班人 '目标是修复窄屏换行。复现步骤见 workspace/review.md。请先核对 320px，再补回归。' --key transfer-731
```

## 受控实验

新建 Agent 或 Worker 时可指定 `--profile`。先用 `list` 核对 Space 支持 `supports_profiles`。省略选项保留原有日常行为。每次创建实验都要用新名称，后续直接向已有名称派题。

```sh
python3 scripts/peers.py worker Control --profile Clean
python3 scripts/peers.py send Control '这里放完整题干，不依赖上文。' --worker --return-result --key control-1
python3 scripts/peers.py create Literature --profile Researcher
```

- Clean 使用 Astra High、Full Access 和实时搜索配置，保留 Codex 基础指令、系统技能、Shell 及同一会话的历史。默认关闭项目说明、偏好、长期记忆、外接工具和群聊。命令可读写实验目录以外的文件。独立样本请分开创建，派题不要拼入答案。回传由 Space 完成。
- Researcher 默认允许网页搜索，保留自己在本会话的历史。实际搜索能力取决于模型与服务。两种实验均从记录页操作。
- 也可用 Web 里另存的预设名称。观察输出时一并核对会话详情中的实验配置。需要改变变量时新建对照，不在旧线程切换。
