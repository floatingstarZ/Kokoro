# 近期方法复核 · 2026-12-29

## 运行前约定

先复核 LongMemOS 公开裁判记录与作者汇总，再用 GrepMem 作者工具检查大小写、历史顺序、翻页和跳过旧搜索输出。可运行的 GrepMem 局部对照按 mini-v1 旧锁选题。每道仅看原问和原文。取问句中长度至少四的英文或数字词，在历史中有整词命中者按文档频率升序、长度降序和首次出现顺序取前二，转义后整词 OR，单次搜索，最多五个匹配行，零上下文。未找到词项则空返。按返回顺序对来源去重，无补位，沿用两项检索指标与题型权重。禁用模型与网络，不接外部服务。完成后独立进程复跑。

## LongMemOS · 公开判分复算

[Wang，2026-12-03，论文第 1 页](https://arxiv.org/pdf/2612.04831v1#page=1) · [公开预测、运行约定与汇总](https://github.com/LongmemOS/longmemos-benchmarks/tree/7d0c4aa2474e70ca8c6d804bbd9e65b428905ef9/public-audit-kit/longmemeval) · [作者判分汇总规则](https://github.com/LongmemOS/longmemos-benchmarks/blob/7d0c4aa2474e70ca8c6d804bbd9e65b428905ef9/public-audit-kit/verify_public_kit.py#L120-L153)

逐条检查裁判名、布尔结论和分数一致，按分区检查 500 个唯一 ID 与作者锁中的排序摘要。S 的 477/500（95.40%）、M 的 462/500（92.40%）均吻合论文与汇总文件，含拒答。两个分区与本地 S 题号集合相同。作者的 S input 指纹与本地原始文件 SHA-256 不同，指纹计算口径未对齐，不能确认历史输入相同。两个分区的同一题也不能当作独立样本。

作者锁定的回答模型为 `deepseek-v4-1-flash-261017`，裁判为 `gpt-4o-2024-08-06`。材料仅能复算公开记录。未运行作者二进制、推理或裁判，无法由最终回答重建五条检索来源，不进入组件小榜。

## GrepMem · 上游工具实测与单次查询改编

[Yang、Shi、Zhao，2026-11-18](https://arxiv.org/abs/2611.25123v1) · [原作模型与五项任务](https://github.com/limenlp/GrepMem/blob/b7e3744c2f7489feac4060b379be6936960dc7bd/README.md#results-at-a-glance) · [作者检索函数](https://github.com/limenlp/GrepMem/blob/b7e3744c2f7489feac4060b379be6936960dc7bd/agents/common.py#L153-L267)

原策略使用强化学习训练的 Qwen3.5-9B，能自行压缩、选词和多次查找。本机从固定源码只加载经核对的六个函数，禁用环境覆盖，使用标准库正则。首轮先检查工具在混合大小写、既往工具输出、分页和无匹配上的行为，均通过。模型与五项任务未复跑。

|固定面板|找齐 All@5|至少一条 Any@5|返回五个不同来源的题数|
|---|---:|---:|---:|
|LongMemEval-S|53.51%（26/48）|89.65%（43/48）|1/48|
|LoCoMo|23.33%（14/60）|33.33%（20/60）|39/60|

S 按开发池分层加权。S 中有 47 道题返回少于五个不同来源，原因可以是总命中不足，也可以是一个会话占了多个匹配行。当前结果只能说明单次固定词项的表现。选择词项需预扫历史，工具还要再次扫描。预算只统一到最多五个来源，不可推断完整方法的模型调用、耗时或准确率。

## 复跑

使用已有 mini-v1 环境和固定样本。首次缺少七份公开文件时加 `--fetch`，只取 [fresh.lock.json](fresh.lock.json) 固定的版本并校验摘要。原始材料和逐题排序留在本地 `.kokoro/benchmarks/fresh/`。脚本核验全部六个数值和两组完整排序摘要。首次提取时尚未写入期望值，末尾校验按设计失败，锁定后由两个独立进程重新执行，结果及排序摘要一致。

```sh
.kokoro/benchmarks/lab/bench/bin/python -B benchmarks/fresh_method.py
```
