# kokoro-memory

平行开发树使用 KoKoRo 的完整 macOS 桌面端和 Web 界面。桌面端从本机 KoKoRoDesktop 0.5 源码复制，保留原有侧栏、终端、记录、草稿与窗口行为。使用独立名称、图标和 bundle ID。工作区及启动端口指向本工作树的 8786。首次打开默认选择已导入的 Memory 会话，此后沿用窗口记住的选择。

## 在已有平行工作树中使用

1. 安装基础依赖，确认本工作树自己的 Memory 会话和清单已就绪。脚本从本地清单读取 SID，不将会话信息写进源码。
2. 运行 `macos/memory/build.sh`，将 `build/kokoro-memory/kokoro-memory.app` 安装到个人 Applications 目录。工作树搬迁后需重建。使用本机签名。
3. 从 App 启动，或用 `./scripts/memory-lab start` 后运行 `./scripts/memory-lab check`。安装包的 `Contents/MacOS/kokoro-memory --check` 使用临时 Web 数据验证项目、会话、记录和草稿恢复，不发送消息。
4. 后端代码直接从本工作树加载。修改 Python 后等本空间空闲再用 `./scripts/memory-lab stop` 和 `./scripts/memory-lab start` 重新加载。

## 隔离范围

此版本已移除早期专用聊天页和转发接口。平行 Space 使用自己的项目标识、原生会话、应用数据库、助手记忆、偏好和工作目录。沿用 KoKoRo 默认的本机 Codex 登录及技能来源。两边会话从复制点独立发展，保留相同的历史标识，不能把两个活跃库混用或自动合并。可写文件受本机账号的访问权限约束，工作树不提供操作系统级隔离。会话、研究资料、构建产物与本地配置均不入库。

## Hindsight 本地模式 · 2026-12-30

在平行树运行 `python3 -B scripts/hindsight/control.py status` 查看本机状态。桌面端与 Web 的「记忆助手」使用同一份页面。主界面显示本地引擎、原生文档、事实与经历、认知及最近调用。原有经历、研究索引和来源可展开查看。已经加载旧后端的窗口只显示可核实的活动，桌面端可用「工作区 → 重新连接」加载新页面。后台空闲后重载 KoKoRo，才能更新既有的长期 MCP 进程、系统提示和完整统计接口。

### 边界与用法

- 本工作树的 Hindsight OSS 1.4.1 使用 Python MemoryEngine。授权的个人 Main 各用一个 bank，命名由宿主根据所属会话确定。无记忆 Worker、其他工作树和分项评测保持独立。没有安装全局 Codex 插件或开启云端服务。原有 Codex 推理仍按原会话配置处理 Main 收到的上下文。
- 每次用户输入先直接调用原生 Recall，预算 LOW、最多 1,536 tokens，等候上限 1.5 秒。服务离线或超时退回本地原文检索。原生空结果保持为空。研究库提示另附。默认路径没有 Luna 选取、复核、打分和反馈。
- 私有直接输入、成功终答和主动笔记继续分别留原文。后台按 SQLite 序号逐项调用 Retain，文档 ID 由原文编号确定。跳过历史快照、同伴消息和反馈。批次尾调用 Hindsight 自身的 run_consolidation，关闭重复的自动入队。写入异步，下一轮可能还看不到上一轮的更新。原文编号与 Hindsight 事实 ID 分开。旧记录撤回、删除或更改不会自动删除已写入的原生副本。
- 记忆工具保留 `recall` 和 `remember`。普通查询直接查 Hindsight，`#编号` 查原文，`@archive 关键词` 查旧库，`@library 关键词` 查研究资料。复杂问题可主动请求 `reflect`，本机模型可能需要数十秒。整合结果可能有误，以用户最新原话为准。
- 新模式不向 Hindsight Cloud 传输记录。单机同一系统账户下的多个进程并非互相隔离的安全域。仅在本地受信账户运行。PostgreSQL 只监听私有 Unix socket，Ollama 使用独立回环端口，禁止云服务。模型为 qwen2.5vl:7b，检索用 MiniLM ONNX 和原生 RRF。服务、配置和数据都在被 Git 忽略的 `.kokoro/hindsight/`。

### 运行和回退

已配置机器无需重新安装。另一个具备相同验证资产的 macOS 环境可先执行 `scripts/hindsight/prepare.sh`。脚本使用 Python 3.12、Ollama、本地模型及既有 Hindsight slim 和 pg0 安装文件，在新目录创建空数据库，不复制评测中的记忆。首次启用运行 `python3 -B scripts/hindsight/control.py enable`，默认从当前记录之后写入。首次试用的 Memory 从最近两条直接要求开始，未全量迁移旧库。

同一命令的 `sync` 唤醒服务并继续未完成的写入，`restart` 只重载 Hindsight，`disable` 保留原生数据库并恢复原有记忆选择。正常读写会按需启动。未设置心跳或定时任务。运行 `scripts/memory-lab test` 检查路由、隐私和降级行为。

### 日常检索增强 · 2026-12-30

`python3 -B scripts/hindsight/control.py quality` 从已锁定的本机评测资产中复制 BGE-reranker-v2-m3 ONNX，核对模型和分词器的 SHA-256。用同一脚本的 `basic` 可恢复原配置。选定后用 `restart` 单独重载记忆服务，通过 `status` 查看运行中进程的 retrieval 字段。Web 重启不会自动重启该进程。切换无需重建向量库。自动召回等待上限随本机配置标记调整，主动查询仍等待最多 5 秒。

| 配置 | 原生 Recall | 重排 | 返回预算 | 自动等待 |
|---|---|---|---:|---:|
| basic | LOW | RRF | 1536 tokens | 1.5 秒 |
| quality | MID | RRF 融合后对最多 16 项用 BGE 评分，每对上限 192 tokens | 4096 tokens | 3 秒 |

两档都使用本机 MiniLM-L6-v2 384 维向量和本机 Qwen2.5-VL 7B，Reflect 保留 LOW、800 tokens。抽取和归纳仍在后台运行。召回条目的 origin 从原始记录查得，标为本体终答的示例不能证明用户事实。无直接来源的归纳需要再查原文。这项改动没有清洗历史事实。

日用档位独立于 Mini700 主榜。主榜用上游检索文本与本地 Codex 作答，详见[冻结协议](../../benchmarks/MINI700_PLAN.md)。另有[原生分块小试验](../../benchmarks/HINDSIGHT_ALIGNMENT.md)，该实验关闭生成式抽取。

### BGE-M3 与 Luna 验证 · 2026-12-30

独立版的私有库已从 MiniLM 384 维切到 BGE-M3 1024 维。ONNX 在本机执行，取 CLS 向量并归一化，最多 512 tokens，不加查询或文档前缀。检索仍用 MID、4096 tokens 与 BGE-reranker-v2-m3。切换 basic 只调整重排和预算。服务状态中的 embedding、dimensions、memory_llm 分别指向量模型、维数和实际记忆生成模型。

迁移只面向本工作树的原始 MiniLM 数据库。将 [Xenova/bge-m3 固定版本](https://huggingface.co/Xenova/bge-m3/tree/4de13258303883538bd53b696b452bf8099f0858) 的 config.json、tokenizer.json、onnx/model_quantized.onnx 按文件名放在本机 `.kokoro/hindsight/bge-m3/`，由 `scripts/hindsight/m3.py` 验证三个摘要。对还未迁移的副本执行以下两步。已存在 data-m3 时脚本拒绝覆盖。

```sh
.kokoro/hindsight/env/bin/python -I -B scripts/hindsight/migrate_m3.py
python3 -B scripts/hindsight/control.py migrate-m3
```

第一步从一致性快照演练。第二步单独停止记忆服务，在停机副本上调用 Hindsight 1.4.1 的 reembed 和 finish，逐表校验非向量字段、维数和单位范数。验证后原子发布 data-m3，再启动服务。原 data、迁移时的 cursor 和独立快照保留在本机。需要回退时先停止记忆服务，归档新库和当前 cursor，再恢复配套的旧库与旧 cursor，按原文账本追补增量。不可把新版 cursor 与旧库混用。迁移保留历史事实和已有图边，未重新抽取或重新推断历史关系。

私有库的 Retain、Consolidation 和 Reflect 继续用本地 Qwen。单独的 `.kokoro/hindsight/env/bin/python -I -B scripts/hindsight/check_luna.py` 会使用 Codex 登录和网络额度，仅在临时新建 PostgreSQL 中测试固定虚构样例，结束后清理。该脚本使用 Hindsight 原生 openai-codex、gpt-6-luna、BGE-M3 和本地重排，不读取任何私人记忆库。单题连通性不能代表准确率或速度提升。

### 日用 Hindsight 全局模型 · 2026-12-30

独立版已启用 GPT-6-Luna。选择对这个工作区内所有现有及后续启用的 Hindsight 记忆库生效，各本体仍按原有身份分库。主会话、Worker、其他工作区和榜单评测的模型各自独立。

```sh
python3 -B scripts/hindsight/control.py status
python3 -B scripts/hindsight/control.py model luna
python3 -B scripts/hindsight/control.py model qwen
```

第一行查看实际加载的 `memory_provider` 和 `memory_llm`。后两行分别启用云端 Luna 和切回本地 Qwen，任选一行即可。切换命令保存设置，单独重启 Hindsight 并核对运行模型。App 与 Web 刷新后，记忆助手显示存储位置、推理方式和模型。设置位于本机 `.kokoro/hindsight/model.json`，绑定工作区 ID。没有设置的工作区沿用本地 Qwen。模型配置与工作区 ID 不匹配时，服务停止加载，需要在目标工作区重新选择。

- **云端推理**使用 Hindsight 原生 `openai-codex`、`gpt-6-luna` 和 low 推理档位。沿用本机 Codex 登录，使用其网络和额度。Retain 会将符合写入条件的用户输入、助手终答和笔记发给模型。Consolidation 和 Reflect 按需使用已有事实、查询和相关记忆。原有身份说明若限制私有内容外发，需要由主人明确授权相应用途。
- **本地存储和检索**保留原有 SQLite 原文、PostgreSQL 数据、写入进度、BGE-M3 向量和重排配置。切换不重建库，不主动重放已处理的历史。此前积压的记录和待归纳事实会由新模型继续处理。云端模式不启动 Ollama。切回本地后恢复独立的 Ollama 进程。
- **验证**可用 `.kokoro/hindsight/env/bin/python -I -B scripts/hindsight/check_luna.py` 在临时库验证同一套 Luna 配置。日用库另行核对实际调用记录。此次切换后，原有 13 条待写入记录全部处理，归纳积压清空，失败数为 0。真实库 Recall 和 Reflect 均通过。记录仅反映此次连通性和处理结果。
