# 两组对话面板 · matrix-v1

2026-12-29，依照 [固定方案](MATRIX_PLAN.md)，从 [AMB 9905feb](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) 的公开归档构建。仅用于开发诊断。分层等量抽样改变了类型占比，LoCoMo 有同一历史被多题复用的情况，不能把这里的均分直接当全量榜分。

| 题库 | 归档各类型题量 | 抽样 | 历史簇 | 会话 / 发言 / 检索单元 |
|---|---|---|---:|---:|
| LongMemEval-S | 用户 70，助手 56，偏好 30，跨会话 133，时间 133，更新 78 | 500 中每类 2 题 | 12 | 581 / 5921 / 7703 |
| LoCoMo | 单跳 282，多跳 96，开放域 841，时间 321 | 1540 中每类 3 题 | 7 | 331 / 6900 / 6900 |

上表后三个计数按题累加，含复用。所有归档题的 ID、问题、标准答案均与对应的 Hindsight 非 oracle RAG 记录一致。组内按 `sha256("matrix-v1/"+suite+"/"+qid)` 从小到大，优先每个历史第一次出现的题，若仍不足再取其余。两组都选出 12 题。没有按分数、金标证据或回放质量选题。

## 哪些信息给谁

- 本地检索只用原问句和相同 user_id 的全部会话。按时间稳定排序，发言保留说话者及原时戳。超过 1600 字符的发言按该长度连续切片，每片重附说话者和时间。LoCoMo 附原有图片说明，跳过图片链接、搜索词及下载信息。没有通过 gold_ids 过滤来源。
- 作答端只收所选方法的证据及问题。LongMemEval-S 附提问日期。LoCoMo 提问发生在全部对话之后，问句原样给出。[时间处理](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/locomo.py#L106-L116) 和 [提问定义](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/locomo.py#L240-L248) 已按编号排序，归档中 10 组提问日期仍全等于第 9 次会话。核对全部编号与真实时间顺序一致后，使用最后一次会话为截止点，同时保留缓存时间。未重新请求上游检索，故不能推断原检索使用了哪个时点。
- 题号仅用于内部关联，不能进入作答提示。私有评分文件保留原金标及精简判据，参见 [LongMemEval 评分模板](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/longmemeval.py#L177-L238) 和 [LoCoMo 评分模板](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/locomo.py#L172-L197)。偏好题允许正确使用部分个人信息，时间数量允许相差一单位。样本中一题的参考答案明确说明信息不足，单独提示裁判接受有根据的拒答。裁判提示与上游不完全相同。

## 回放核查

只取逐题 `results[].context`，不用作者回答、推理或评语。两组 [LongMemEval](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/longmemeval.py#L129-L136)、[LoCoMo](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/locomo.py#L150-L163) 均有优先使用原始 JSON 返回的提示分支，结果元数据未保存该字段。这里评估已落盘文本经统一读者处理的效果，无法证明复现了原作者完整模型输入。

LongMemEval-S 的两题共移除 255 处时间元数据行尾的 chunk ID，其中 28 处带 `_answer_`，136 处带 `_abs`，两者可能重叠。所有题使用相同规则，回填 ID 后与原文逐字相等。LoCoMo 没有此类 ID，全文原样保留。核查 836 和 592 条引用，完整 JSON 中的每条发言在对应历史中都能找到，12 和 8 条截断引用按发言前缀验证。校验不涵盖自动摘要中的每个事实。预算截断由读者脚本另行实施。

## 本机复查

从仓库根执行 `python3 -B benchmarks/matrix_chat.py`，依赖已锁定的本地 AMB Git 对象。脚本不调用模型，在 `.kokoro/benchmarks/matrix/{long,locomo}/` 分开生成 blind.json、key.json、receipt.json。已有文件逐字比对，若变化则停止。回执含输入 Git 对象、SHA-256、每题时间、历史与回放前后摘要。以 UTF-8 计算原始回执文件 SHA-256，首次构建和复查一致。

| 面板 | receipt.json SHA-256 |
|---|---|
| long | `1cbac09e014101c4df5e21e2d55dbda5fffbe42c51b159a08aabc00b15f354e2` |
| locomo | `782fc2942645fd0bbb2a0f707d35039c44f3e4b683fb0724d125ce4512f8b65c` |
