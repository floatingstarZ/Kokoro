# Hindsight · Codex 方法核对

2026-12-29 · [统一协议](CODEX_PLAN.md) · [历史两路融合组件](methods/hindsight-rrf.md)

## 复现分界

- [AMB 9905feb](https://github.com/hindsightai/agent-memory-benchmark/tree/9905feb48f7f0a820629ac06a88b75ecfef77b7f) 是官网榜单的评测快照。[上游适配器](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/memory/hindsight.py#L957-L993) 在嵌入式 Hindsight 中配置 Gemini 2.5 Flash-Lite。[依赖锁](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/uv.lock) 指向 hindsight-api 0.4.15 和 pg0-embedded 0.12.0，实际榜单使用的服务构建尚不能从依赖锁单独证明。
- 在独立 venv 装载这两个版本，清空凭据并设置相同 Gemini 提供方和模型，构造 MemoryEngine 时触发 `LLM API key is required`。0.4.15 只列出 concise、verbose、custom 抽取模式。此次尝试止于初始化，未提交历史，未重建官网全流程。上游 [PersonaMem](https://github.com/hindsightai/agent-memory-benchmark/blob/9905feb48f7f0a820629ac06a88b75ecfef77b7f/src/memory_bench/dataset/personamem.py#L1-L20) 采用原版数据并按会话组织。这里沿用 [PersonaMem-v2](QA.md) 开发题，不能同列比较。
- **Hindsight 1.4.1 · chunks** 使用 [官方 PyPI 包](https://pypi.org/project/hindsight-api-slim/1.4.1/) 的 Python MemoryEngine 和真实内嵌 PostgreSQL。禁用 LLM 后，库本身启用 chunks，关闭事实抽取与观察整合。只执行 retain 和 recall，不调用 Reflect、外部 LLM 或远程存储。现有两路 RRF 是另一项独立实验。
- 14 位用户各设独立 bank。按历史顺序将 user、assistant 发言分别拼成 `role: content`，每人一次批量写入，用原问句检索，不传选项。使用现有 [ONNX 资产](extensions.lock.json)，MiniLM-L6-v2 量化版 384 维、256 tokens，BGE-reranker-v2-m3 量化版 192 tokens。调用 `recall_async` 指定 HIGH 和 4096 tokens，验证每条返回 ID 均属于该次写入。独立的 Codex 读者再取前五块，限制 4096 个 o200k_base tokens。返回块可短于原始发言，公开问答和原文检索不能直接混排。

## 复用与复跑

运行目录位于 `.kokoro/benchmarks/codex-lab/hindsight/`。保留失败记录 `preflight/gemini.log`、构造例 `smoke-v1.log`、依赖 `slim.lock`、实跑 `trial1.log` 和 `trial1/receipt.json`。回执包含盲题、脚本、模型与输出的 SHA-256、逐题检索来源 ID、得分和时间。数据库、逐题文本与凭据不进 Git。

在仓库根目录先验证原批次。确需复跑时，使用新批次名，目录已存在则拒绝覆盖。脚本通过 Python 3.12 执行，依赖已安装在本地 slim 虚拟环境。重建时可据 `slim.lock` 恢复。跨机器需备齐 QA 盲题及检索资产，排序可能受索引随机性和写入时点影响。

```sh
D=.kokoro/benchmarks/codex-lab/hindsight
(cd "$D" && python3 -B verify.py)
# 以下只在明确需要独立复跑时执行
env -i PATH="$PATH" HOME="$PWD/$D" "$D/slim/bin/python" -B benchmarks/codex_hindsight.py trial2
```

## 试验核验 · trial1

2026-12-29，北京时间 14:15–14:18，14 个独立 bank 全部成功。3,199 条发言生成 3,261 个记忆单元。按原生预算返回 369 个块，每问 18–34 个。其中 122 个记录了语义得分，329 个记录了关键词得分，369 个均有交叉编码和最终得分，来源可以重叠。跨库无重复返回 ID，未发现其他历史的返回项。回执仅证明检索与写入已执行，答对与否由下游独立判分。

本机串行调用的 retain 总耗时 30.25 秒，recall 总耗时 91.62 秒、中位数 6.58 秒。未计启动、迁移、Codex 作答和结束清理，且同机有其他作业运行，不用于独占延迟排名。正式实验共享的 `native.json` 内容摘要为 `9e347912ef58a992439cb304054313fa7b28554aacf61622acce011d2a0eefd9`。
