# MemoryAgentBench · 主榜接入候选

2026-12-30 在独立工作树完成离线接入。**可供协议复核，正式题单、总分、读者和裁判尚未冻结。** 本包只准备数据、产生事件、重放和分来源计分。没有执行检索、模型推理或正式实验。两份试样是同一组 28 问的两种输入方式。

|口径|来源数|物理行|按原文去重的历史|问题|用途|
|---|---:|---:|---:|---:|---|
|HF 四个分区|22|146|136|3,671|全量盘点，含缩短版和长度变体|
|论文表 6|14|130|123|2,071|接入人口，与 RAW-RAG 的 14 个来源逐项核对|
|本包离线试样|14|17|16|28|每源 2 问，验证接口和预算，不估总体成绩|
|[旧规则分榜](../../QA.md)|8|8|4|32|只测冲突题，整段给规则，折叠大小写和空白后精确匹配，6/32|

[论文](https://arxiv.org/abs/2507.05257v4)由 Yuanzhe Hu、Yu Wang 和 Julian McAuley 于 2025-07-07 首发，采用 2026-06-28 的 v4，ICLR 2026。[表 6](https://arxiv.org/pdf/2507.05257v4#page=21)给出序列与题数，[表 2](https://arxiv.org/pdf/2507.05257v4#page=5)和[作者计分说明](https://github.com/HUST-AI-HYZ/MemoryAgentBench/blob/477003a471ba343a0ca54058c5dff2545656aae0/README.md#L171-L185)给出指标。论文称第四项为 Selective Forgetting，数据分区名仍为 `Conflict_Resolution`。它测新事实覆盖旧事实和关系链推理，不能据此声称完成了隐私删除。

## 1. 固定来源与许可

[数据快照](https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/tree/7ea066982b140a19337e17e60d45d4076e042faf)为 `ai-hyz/MemoryAgentBench@7ea066982b140a19337e17e60d45d4076e042faf`，HF 记录更新时间为 2026-06-21 10:21:33 UTC。与旧 [extensions.lock.json](../../extensions.lock.json) 的冲突分区逐字节相同。本包补齐其余三个分区和 ReDial 实体表。

**许可存在冲突。** [数据卡](https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/blob/7ea066982b140a19337e17e60d45d4076e042faf/README.md)标 MIT，[论文 Ethics Statement](https://arxiv.org/pdf/2507.05257v4#page=11)写明计划以 CC BY 4.0 发布数据与评测材料，并保留第三方材料原许可。[代码仓库](https://github.com/HUST-AI-HYZ/MemoryAgentBench/blob/477003a471ba343a0ca54058c5dff2545656aae0/LICENSE)在 `477003a471ba343a0ca54058c5dff2545656aae0` 的 LICENSE 为 MIT。这里保留两项数据声明，未得到统一许可澄清。原文、词表、提示、题单、第三方代码和逐题记录仅在本机，外发或交外部裁判前需复核各来源条件。

|文件|字节|SHA-256|
|---|---:|---|
|Accurate_Retrieval|20,024,386|`56c3cd80fb6731a3e53cd1a6be3148f54df60ff2d290ee50e28f8acebf9655c1`|
|Test_Time_Learning|3,947,476|`5338753be48f925d03318eed66117286e3489025fabe050a547bd086cd7d79c0`|
|Long_Range_Understanding|49,342,452|`5ab175461954db67770d4a4cb69e569b513ebb96aceb9ee79b57f67488bcd539`|
|Conflict_Resolution|1,491,588|`24d5c3f09ce0ce15625cb9f8a98f44f0d864ca6c94d7b4ad04eb697ca3a5ff45`|
|entity2id.json|1,758,081|`63353aca481bc9558b502f91cb98f6fa26438796fdd7e0bc06b5a1532126e8b5`|
|README.md|9,883|`5a9fd0dc2fbab5beb081eae40f24964ad1e47da75b9a7a01f0007791845b1580`|

四个 Parquet 共 74,805,902 字节，已与 [HF 文件元数据](https://huggingface.co/api/datasets/ai-hyz/MemoryAgentBench/revision/7ea066982b140a19337e17e60d45d4076e042faf?blobs=true)的 LFS 摘要核对。另两个文件在接入时核对 Git blob。[sources.lock.json](sources.lock.json) 记录逐文件摘要、固定下载地址、上下游提交、两篇 PDF、分词资源和本机历史输入指纹。更新时请建立新锁和新批次，保留旧试样供复查。

## 2. 题型与分母

|能力|表 6 来源|行 × 每行问题数|计分|
|---|---|---:|---|
|AR 准确检索|RULER QA1 197K、QA2 421K|各 1 × 100|多别名 SubEM|
|AR|EventQA full，六选一续写事件|5 × 100|事件文本 SubEM|
|AR|LongMemEval S*，带提问日期的合并对话|5 × 60|分题型的二元裁判|
|TTL 测试时学习|Banking77、CLINC150、NLU、TREC coarse、TREC fine|各 1 × 100|数值标签 EM|
|TTL|ReDial，看新对话推荐 20 部电影|1 × 200|逐题 Recall@5|
|LRU 长程理解|∞Bench-Sum 双示例摘要|100 × 1|流畅度 × F1|
|LRU|DetectiveQA 侦探小说推理|10 行共 71 问|完整选项文本 EM|
|CR 冲突消解|FactConsolidation SH 与 MH，均为 262k|各 1 × 100|按最大事实序号更新，SubEM|

四项依次为 1,000、700、171、200 问。发布包还含 EventQA 65,536 与 131,072 的十行共 1,000 问，以及 SH/MH 的 6k、32k、64k 六行共 600 问。`audit` 盘点全包，`pilot` 只从表 6 取样。源码保留数据的真实拼写 `icl_clinic150_7050shot_balance` 和 `longmemeval_s*`。[来源映射](data.py)明确列出全部 22 个来源。

- `qa_pair_ids` 在五本 EventQA 和五行 S* 中重复。论文人口 2,071 问只有 1,431 个不同的上游编号、1,874 种不同题面。位置键采用版本、分区、零起始物理行和行内问题索引，盲化后保留 32 位十六进制摘要。上游编号仅存评分端。
- 同一本书可能同时用于 EventQA 和摘要，五本全部重叠。摘要内部另有一对相同原文，SH/MH 同长度共享事实库。TREC 粗细分类各 100 问共享题面，标签空间不同。按物理行隔离状态，估计不确定性时仍需考虑共享历史和跨任务相关性。
- S* 有 555 个会话、6,440 条发言。多会话与时间推理各 75 问，知识更新与单会话用户信息各 45 问，助手信息和偏好各 30 问。13 个题号带 `_abs`。摘要每题有 10–48 个要点。ReDial 单、双、三参考题各 142、45、13 问。

## 3. 离线复查

以下命令在工作树根目录执行。现有独立副本已准备好本机材料。`-B` 关闭字节码写入，`-S` 隔离全局 site-packages。已用 CPython 3.13.11 测试，工具需要 Python 3.11+。本地目录以下记为 `D`。

```sh
umask 077
D="$PWD/.kokoro/benchmarks/expansion/mab"
export PYTHONPATH="$D/deps" TMPDIR="$D/tmp"
python3 -BS -m benchmarks.expansion.mab audit --project --research
python3 -BS -m benchmarks.expansion.mab.test_mab
python3 -BS -m benchmarks.expansion.mab verify table6-check --rebuild
python3 -BS -m benchmarks.expansion.mab verify asof-check --rebuild
```

`audit` 不带参数即可核对公开数据。`--project` 还会比对本机旧题单和 LongMemEval-S，`--research` 另验论文、对照源码及事实审计回执。`verify` 会重抽题号、从原件重建评分键、逐事件检查顺序，`--rebuild` 还重建整份写入流、提示、版本与所有文件摘要。常规 CLI 和自测均拒绝 Python socket 操作，不使用模型客户端，不启动服务。

**首次准备**只在缺材料的新副本执行。下段是可选联网下载步骤，和离线命令分开。所有依赖与缓存均写在 `D`。上游依赖未锁版本，本地明确使用 [requirements.txt](requirements.txt)。`fetch` 只读取固定公开文件，已有文件摘要不符时停止。

```sh
umask 077
D="$PWD/.kokoro/benchmarks/expansion/mab"
mkdir -p "$D/tmp"
export TMPDIR="$D/tmp"
python3 -B -m pip --isolated install --no-compile --no-cache-dir --disable-pip-version-check \
  --target "$D/deps" --only-binary=:all: -r benchmarks/expansion/mab/requirements.txt
export PYTHONPATH="$D/deps"
python3 -BS -m benchmarks.expansion.mab.fetch
python3 -BS -m benchmarks.expansion.mab audit
```

重建本机两套试样用下段命令。同名批次只允许内容一致。独立移植且无本机 LongMemEval 历史材料时可换一个批次名，显式加 `--portable`，此时仍排除旧 CR 题。新清单的摘要和重叠风险需要重新报告。

```sh
python3 -BS -m benchmarks.expansion.mab pilot table6-check --profile table6
python3 -BS -m benchmarks.expansion.mab pilot asof-check --profile asof
```
