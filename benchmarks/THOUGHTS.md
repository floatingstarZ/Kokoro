# KoKoRo 日用记忆 · thoughts-v1

2026-12-30。只在独立版使用。研究问题是后台提醒和自主查询在已有轨迹之外，实际补充了什么，有没有赶上决策。

## 接入位置

依据 [官方 Coding Agents 配置](https://hindsight.ai/oss/sdks/integrations/coding-agents) 和 0.10.1 的 codex-live-hook 检查触发点。使用已安装的 hindsight-api-slim 1.4.1 的 MemoryEngine.sessions、SessionService 和原生 watch 判断、Reflect、去重、来源与确认，KoKoRo 负责传递事件。未安装全局插件，未改用户的 Codex 配置。

    私有输入 ───────► Codex Agent ───────► 终答
       │                │  ▲                 │
       │     主动搜索    │  │ 工具返回或本轮取件  │
       │                ▼  │                 │
       ├────────► 官方 Sessions + Thoughts    │
       │                 │                   │
       └─────► 原有写入服务 ◄────────────────┘
                         ▼
                  Main 专属记忆库

- 位于独立 Space 的个人 Main 才能启用。空间配置只在本地生效。群聊、其他 Agent 通知、心跳和实验任务不以个人请求进入这里。主服务保留原有模型和 Retain 写入路径，Sessions 设置 thoughts=true、document=false、index_tool_output=false，避免重复提取。后台随事件工作，无定时任务。
- 每条直接输入单独建立原生 Session，复用同一 Main 的 bank。会话连续性来自 bank 和 Agent 的轨迹。它牺牲跨轮的 watcher 状态和重复提醒抑制，以保证旧提醒不进入下个请求。仅向本地观察进程传递当前用户输入前 24000 个字符和最多 100 个去重的工具调用名称。不传参数、输出、工具内文、完整历史或推理。工具名称可能不足以判断实际行为。当前输入和已完成的终答仍按原有 Memory LLM 配置处理。
- 实时观察使用独立本机 Qwen2.5-VL 7B 和原有本地索引，推理进程不加载云端凭据。原生 Sessions 的同步任务在单独进程执行，主路径只递交通知、读取本地收件箱。主服务继续支持 recall 和 reflect。切换后也取消自动研究库提示，可用 @library 主动查。
- 官方 watch 可能按短请求规则跳过，尤其要观察无空格中文。1.4.1 的请求门槛为 5 个正则分词，跳过、已检查无提示、重复、失败分别留档。工具返回可以触发后续检查。与官方整会话客户端的开销、效果不可直接等同。
- 当前台和后台均使用新版本时，UserPromptSubmit 启动观察，PostToolUse 仅在匹配线程和输入且没有成功终答时发放。老进程的 UserPromptSubmit 也会调用更新后的脚本。已打开的线程若没有新 PostToolUse，用 take 领取本轮提醒，后端下次正常启动并恢复线程后自动具备工具钩子。旧 MCP 仅计成功的主动查询，完整尝试计数需要新进程。

## 运行与回退

在独立仓库根目录运行。开启前需要已启用的 Hindsight、可用的银行和本地 Ollama 模型。仅在观察进程就绪后才切换模式。关闭保留所有记录并恢复旧的每轮检索路径。

```sh
python3 -B scripts/hindsight/control.py thoughts-on
python3 -B scripts/hindsight/control.py thoughts-status
python3 -B scripts/hindsight/control.py thoughts-off
```

## 每轮记录

接入点自动落盘。Memory 终答前只取一次，不等后台完成。按实际展示顺序，逐条使用 [原协议的 H/R/D/B/N/S/X/U](RECALL_FEEDBACK.md) 评价。未展示时填写短横线。另评判断当时的历史信息是否足够，enough 表示充分，missing 表示确有缺失，unknown 表示无法判断。即使无提醒也留短评。追评使用已保存的版本号，整组追加。未评、未送达和无帮助各自统计。

```sh
python3 -B benchmarks/thoughts.py take EVENT
python3 -B benchmarks/thoughts.py rate EVENT - enough '当前轨迹足以回答'
python3 -B benchmarks/thoughts.py status
python3 -B benchmarks/thoughts.py pending
python3 -B benchmarks/thoughts.py freeze
python3 -B benchmarks/thoughts.py check SHA256
```

- ledger 在个人 graph.db 的 recall:事件号下，按协议版本隔离。记录官方检查结果、工具名称、生成与展示时间、来源编号、尝试结果和延迟、各版主观评价。主动查询账本不保存检索词和返回正文。按提示输出记为已展示，不能证明模型读完或采用。后台确认指本地收件箱已保存。
- 统计每条直接输入、展示条数、标记 H 的轮数、未评、仍缺证据和准备好但未展示的条数。late 表示输入已结束或被替代时没有送达，包含无后续工具边界的情形。offer_p50_ms 是从收到输入到交付提醒的时间，不是前台阻塞时长。未完成的后台检查单列。主动成功次数与尝试结果可能重叠，不相加。
- 快照按内容摘要保存在 .kokoro/benchmarks/thoughts-v1/，包含本地私有资料，不提交、不并入公共榜。不能从主观观察推断任务收益或与旧样本直接比较。需要做结论时采用冻结历史、相同可见轨迹与工具、相同预算和独立任务判分的配对对照。

## 验证

```sh
./scripts/memory-lab test
.kokoro/hindsight/env/bin/python -B scripts/hindsight/check_thoughts.py
.kokoro/hindsight/env/bin/python -B scripts/hindsight/check_thoughts.py --luna
```

后两项仅使用虚构场地和临时 PostgreSQL。检查原生会话输出、工具边界展示、短请求跳过、确认后不重复。带 --luna 的检查使用云端推理。模型可能选择沉默，失败要记录，不能据此宣称真实日用收益。隔离试验不进入个人样本。

## 2026-12-30 追加 · 本地模型选择

仅调整实时观察进程。主记忆服务、向量模型、重排和各人的 bank 保持独立。可选 qwen2.5vl:7b 和 qwen3.5 的 0.8b、2b、4b 三个标签。切换前先安装权重，切换时仅重启观察进程，启动失败自动尝试恢复前一个模型。原有事件保留生成时的模型名。状态中的 model 来自运行进程，selected 来自空间配置。

新运行时取自 [Ollama v0.40.26](https://github.com/ollama/ollama/releases/tag/v0.40.26) 的 ollama-darwin.tgz，SHA256 为 9398294c675959cbe0e01aa87682dc01efd36a38d307eaa7ce1ba4bae040ab3c。解包在 .kokoro/hindsight/ollama-local/。通过这份运行时的本机 /api/pull 下载 [官方模型](https://ollama.com/library/qwen3.5)，模型目录为本仓库 .kokoro/hindsight/models。没有替换系统 Ollama。版本较旧的系统程序不能直接下载这些新版标签。

```sh
python3 -B benchmarks/thoughts_qwen.py qwen3.5:4b
.kokoro/hindsight/env/bin/python -B scripts/hindsight/check_thoughts.py --local qwen3.5:4b
python3 -B scripts/hindsight/control.py thoughts-model qwen3.5:4b
python3 -B scripts/hindsight/control.py thoughts-status
# 恢复原先的系统运行时和 7B
python3 -B scripts/hindsight/control.py thoughts-model qwen2.5vl:7b
```

筛选脚本自带 12 道虚构中文题和答案。按给定的两个候选选择一条，或选择沉默。7 道需要补证据，5 道需要沉默。模型串行运行，各预热一次，16K 上下文，温度 0，关闭思考，JSON Schema 限制输出。先看输出是否有效，然后按总命中数、负例误报、加载大小和暖态时延选择。预热不计入中位数。模型加载大小来自 Ollama /api/ps 的 size，不能解释为整个系统峰值内存。不同模型的量化格式和计算后端有差异。记录保存在 .kokoro/hindsight/qbench/，包括模型摘要、请求、响应和计时。已有同名结果时程序退出，重测前需显式归档。没有使用个人会话。

原生验收另建临时数据库，确认自动判断、工具调用后交付、确认后重放和短消息跳过。额外两题分别用中文询问已知会场和无关借书记录。筛选集准确率不代表真实日用效果，迁移检查单列。真实观察按模型分组，切换前后不是配对试验。

### 本机筛选记录

| 本地标签 | 选对或正确沉默 / 12 | 有用证据选对 / 7 | 误报 / 5 | 暖态中位秒 | 加载 GiB | 摘要前缀 |
|---|---:|---:|---:|---:|---:|---|
| qwen2.5vl:7b | 8 | 6 | 3 | 0.630 | 5.71 | 5ced39dfa4ba |
| qwen3.5:0.8b | 6 | 2 | 1 | 0.118 | 1.18 | d9c89605f39a |
| qwen3.5:2b | 5 | 4 | 4 | 0.202 | 2.92 | dfaf2605162e |
| qwen3.5:4b | 8 | 4 | 1 | 0.316 | 3.79 | 7f3251fa6878 |

四组共 48 个回复，均可解析。独立核对题序、提示、答案和得分。4B 与旧版总分相同，少误报两次，也少选对两次有用证据。4B 漏掉常规会场、饮食约束、报告格式，重复了一条已知信息。对后台可选提醒按预设规则优先 4B。对于需要尽可能找全的主动查询，不用此结果改检索参数。

旧版为 GGUF Q4_K_M，新版 4B 为 MLX NVFP4。小样本的时延同时受权重、缓存和推理实现影响，不用于证明模型架构优势。用 `python3 -B benchmarks/thoughts.py by-model` 分开复核各模型的日用数据。真实任务不按时间前后直接作因果比较。

### 原生验证与启用

2B 和 4B 都通过了原生会场题、确认去重、PostToolUse 交付和短请求跳过。中文会场题均给出 Maple Hall、47 号，2B 耗时 6.14 秒，4B 耗时 13.32 秒。无关的中文借书题两者都保持沉默，分别耗时 5.47 和 9.49 秒。这些为各一次临时库后台检查的墙钟秒数。没有足够样本估计线上延迟。选用 qwen3.5:4b，切换后通过本地合成请求核对运行实例和筛选时的模型摘要一致。回退指令已保留。
