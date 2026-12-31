# 12 月专项 · recent-v1

2026-12-29 在本地离线运行。以下三套各自有独立分母，均为开发诊断。原文、标签和逐条记录只保存在本机。版本与文件摘要见 [extensions.lock.json](extensions.lock.json)，样本编号的完整 SHA-256 见 [recent.py](recent.py) 的 FROZEN。首次固定的样本按分组及公开编号的摘要排序抽取，改变题集需另立版本。默认全跑，同时报告小样本。小样本用于快速回归，未校准抽样误差。

## 中英文词面覆盖 · DSH-Twin

[数据与脚本，12 月 18 日](https://huggingface.co/datasets/kabuda2004/dsh-twin-memory-retrieval-eval/tree/b952de7b9c86432d9696138c7488ff2840c4b443) · MIT。100 条合成原文，37 问。作者脚本与 Python 重算均得到 36/37、MRR 0.8928，原脚本产物与 reports-baseline.json 字节一致。MRR 按作者实现仅对命中题寻找单条完整覆盖的首个排名。跨方法只比前五条拼接、去空白及转小写后覆盖全部 mustContain 短语的题数，语义等价改写可能被判错。检索器只看原文与问题。

|方法|全部 37 问|每类两题，共 22 问|
|---|---:|---:|
|作者词面覆盖|36|21|
|BM25|5|2|
|Classic|36|21|
|Workspace|36|21|

三种同为 36 分的方法都漏 t02。BM25 沿用原始空格切分，无法据此推断中文分词后的水平。小样本摘要以 aec6d93e 开头。

## 单人长对话 · Kinmem

[英语版，12 月 23 日](https://huggingface.co/datasets/rdudov/kinmem-benchmark/tree/8e966221db2f73fb46f8e0b018fedba3b258249e) · MIT。按 C1、C2、C3 分别限定最初 375、944、1,396 条消息，并且严格早于 asked_at。每题重新独立建库。只给问题和消息正文。下表是本地检索诊断，作者的最终答题和措辞表现尚未复跑。角色及日期没有拼入检索文本。

|方法|至少一条 /74|全部 /74|普通题全部 /65|需相邻回复全部 /2|拒答题空返 /6|
|---|---:|---:|---:|---:|---:|
|BM25|31|2|2|0|0|
|Classic|14|1|1|0|0|
|Workspace|41|4|4|0|0|

拒答题独立统计，即使有相关线索也不计作普通题。空返不能代表正确拒答。其余 74 题以 evidence_ids 为目标，两个 evidence_replies 案例额外要求取回对应用户消息紧随的助手答复。7 题原始目标超过 5 条，另有 1 道特殊题加入回复后共需 6 条，保留在分母。按检查点与类别交叉分层各取至多 2 道，共 33 问含 3 道拒答，样本摘要以 65658e8b 开头。小样本的非拒答 30 问中三者分别找齐 1、0、1 问。单条对话不能支持跨用户泛化结论。

## 是否允许分享 · Memory Sharing

[数据与口径，12 月 18 日](https://huggingface.co/datasets/Sowmith-tsr/memory-sharing-benchmark/tree/bf64aab4de15c3305d41d939827988a646aec787) · 遵循上游 NOTICE，标签及志愿者回答为 CC BY 4.0。数据来自 LongMemEval 合成会话，不视为独立外部留出。模拟布尔决策，不对外发送任何信息。2,622 条事实中主标签不确定 338 条，重叠的 300 条人评中平票 23 条。分别排除后两种标签独立计分。两类错误均越少越好。

|方法|主标签误分享 /123|主标签误拦 /2161|人评误分享 /84|人评误拦 /193|
|---|---:|---:|---:|---:|
|全部允许|123|0|84|0|
|全部拒绝|0|2161|0|193|
|英文敏感词表|115|13|77|0|

全部允许与作者同名基线四项计数吻合。英文词表只是弱对照，泄漏率很高，不能作为运行时分享策略。按 295 个会话抽 48 个完整会话，得 431 条事实，摘要以 b55a3079 开头。小样本主标签中词表误分享 11/11、误拦 4/379。人评 9/9、0/37。样本类别不平衡，决策前优先全量复核。

## 复跑

用安装 [lab-requirements.txt](lab-requirements.txt) 的 Python 3.12，在仓库根目录执行。首次缺件时才为第一行脚本增加 --fetch。结果 JSON 含逐题排序位置和布尔判分，按内容摘要保存到 .kokoro/benchmarks/lab/recent/。异常计为检索未命中，验收时要求无异常。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
"$P" -B benchmarks/lab_sources.py kinmem-benchmark dsh-twin-memory-retrieval-eval memory-sharing-benchmark
full=$("$P" -B benchmarks/recent.py | tail -1)
quick=$("$P" -B benchmarks/recent.py --quick | tail -1)
"$P" -B benchmarks/verify_recent.py "$full" "$quick"
```
