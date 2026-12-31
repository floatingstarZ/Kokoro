# QA 开发面板 v1

2026-12-29 首跑。66 问对应 20 段不同历史。数据在 [extensions.lock.json](extensions.lock.json) 固定，题单与评分键另在 [qa.py](qa.py) 中校验 SHA-256。下表均为离线规则测试，用于发现接入问题。分数不可与作者成绩混排。

|面板|历史与题量|已运行的低成本对照|结果|
|---|---|---|---|
|[MemoryAgentBench](https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/tree/7ea066982b140a19337e17e60d45d4076e042faf) · Conflict Resolution|4 段，32 问|按问句词交集选事实，同分选靠后行，取关系词后的尾部文本|本地精确匹配 6/32|
|[PersonaMem-v2](https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2/tree/ed956dea41521fc4499acbc63f966e0fd3c053ba) · text 32k|14 人，各 1 问|取与问句重叠最多的 5 条用户发言，去掉问句的词后按选项词覆盖率选答|四选一 2/14|
|[BEAM](https://huggingface.co/datasets/Mohammadta/BEAM/tree/3205395e897e7318c7b094ef4e6047b9b82dbb03) · 100K|2 段，各 10 问|开放题待评。另用已验证的 flat-bm25 对单条发言排序|18 问有来源标注，Any@5 为 11/18，All@5 为 5/18|

- 按摘要固定抽样，标签只用于抽样与判分。冲突题从单跳、多跳各 6k、32k、64k、262k 八组各抽 4 问。单跳与多跳共享同长度的事实，题量不能当成独立历史数。原始 context 整段给出，不模拟上游增量写入。把提交答案和可接受答案各自折叠大小写和空白后匹配，未做生成式评判。
- PersonaMem-v2 的 5,000 个候选按七类偏好各取两题，固定编号范围从 0 起。仅暴露 user 和 assistant 发言，去掉预填人设的 system 消息，排除用户画像和偏好标注。候选选项按另一摘要顺序打乱。只接收单个大写字母。14 题中正确选项 A/B/C/D 各 6/4/1/3 题，恒选 A 即可得 6/14。不能根据弱对照分数推断用户历史是否有用。
- BEAM 从 20 段历史固定取第 4、17 号，各十类各抽一问。只给按段保留的角色与文本。参考答案和评分规则按原题型封存到 judge。开放问答只报有效提交数量，需另做 rubric 评审。证据诊断核对原始消息 ID 连续后按零起始位置计算，字典型来源合并去重，2 道缺来源题不参与检索评分，3 道超过 5 条证据的题仍计入分母。开源包许可证分别为 MIT、CC BY 4.0、CC BY-SA 4.0，原文与衍生文件仅在本地缓存。

## 运行与分离判分

依赖 [lab-requirements.txt](lab-requirements.txt)，从仓库根目录执行。仅缺少数据时运行第一条下载命令。

```sh
P=.kokoro/benchmarks/lab/bench/bin/python
D=.kokoro/benchmarks/lab/qa
"$P" -B benchmarks/lab_sources.py --fetch BEAM MemoryAgentBench PersonaMem-v2
"$P" -B benchmarks/qa.py
"$P" -B benchmarks/verify_qa.py
"$P" -B benchmarks/qa.py --score "$D/baseline.json"
```

为新方法仅提供 `blind/panel.json` 和 `blind/template.json`。前者按历史指纹去重，questions 每题只含 history 引用、question 和可选 choices。后者含固定的 sample 和 outputs。填入题号到答案字符串的映射后另存为新文件，传给 `--score`。被测进程应另行隔离，仅挂载 blind 目录。此脚本的文件分离本身不提供系统权限隔离。不要把上游数据、判分文件或回放输出送给被测方法。

本地评分从锁定原件重建题单与评分键。缺答、空答和无效选项计零。摘要错误、重复键和多余题号拒绝判分。reports 按提交内容摘要保存，仅含汇总。judge/key.json 和 beam-retrieval.json 用于本地复核。离线自测覆盖输入字段、评分上限、空答、未知题、重复键、错版本、逐题回放和 BEAM 证据统计。
