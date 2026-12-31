# Mini700 四组问答补测

2026-12-30。依照 [补测登记](COMPLETE_PLAN.md) 和 [Mini700 原方案](MINI700_PLAN.md)，接收 Mem0 OSS 与 RAW-RAG 在 long、replay、beam、life 的公开题检索文本，每组 140 题。LoCoMo 直接沿用 v017，本脚本不合并或重跑该列。

## 操作

从仓库根执行。下例使用 rawrag，另一方法将方法名替换为 mem0。仅 infer 和 judge 可调用模型，进程锁防止两组同时抢同一请求。并发参数应预留其他工作所用容量。

```sh
PYTHON=.kokoro/benchmarks/alignment/env/bin/python
"$PYTHON" -B benchmarks/complete_qa.py parity
"$PYTHON" -B benchmarks/complete_qa.py infer rawrag --workers 15
"$PYTHON" -B benchmarks/complete_qa.py judge rawrag --workers 15
"$PYTHON" -B benchmarks/complete_qa.py check rawrag
```

- 输入为 `.kokoro/benchmarks/complete/<method>/<suite>/context.json`，仅接受该组冻结的全部题号与字符串。问句、题型、用户、时间和提示字段取 Mini700 锁定面板。沿用 AMB 9905feb 的模板、Reader 03 C、gpt-6-luna high 和 gpt-6.1-sol high。输出目录为 `.kokoro/benchmarks/complete/qa/<method>/`。
- infer 固定四组 manifest，使用 mini700_run 的任务生成器和批处理。新调用由 mini700_capture 保存原始帧，mini700_io 校验。封存 560 条回答到 answers.json 后才能判分。judge 重查回答再封存 scores.json。PersonaMem 在本地按选项评分，BEAM 按量规逐项等权平均，其他两组沿用原裁判。空包按零分计，技术失败单列 invalid。
- 指纹含提示摘要、结构、模型、运行配置、CLI、AMB 版本、努力级别及阶段。按 v017 条件只复用首试成功且原始请求和响应都通过校验的同指纹回执，依次查 v015、v017 两方法、另一新增方法。复用保留来源路径和回执摘要。早期只有解码输出的 v015 记录可做离线对照，不进入新增复用池。
- 断开后用同一命令继续。部分复制先按来源补齐。若本次调用只落了原始帧而没有完整回执，保留帧摘要，记录一次中断失败。单请求最多两次尝试，不从孤立响应提取答案。已封存阶段只读，缺档或摘要漂移停止。
- check 从原始请求和回执重建输入、输出与计分，对照 ledger.csv 和 audit.json。逐题字段与 v015 一致。seconds、input、output 取最后一次有效读者回执，复用项保留来源耗时和用量，不能拿逐题总和当新增实付成本。两阶段 audit.json 另记去重调用、复用来源、尝试和无效结果。

## 离线核对

在锁定环境执行 parity 两次。v015 的 none、workspace、upstream 四列合计 1680 行，验证 1680 个去重读者请求、1674 个去重裁判请求，逐题请求键、输出和分数与归档一致。筛选后 CSV 字节一致，SHA-256 为 `d375d69211dd2c64514e212d89ec97b70f7cc7739d35d8be654590118bfac39c`。临时目录测试覆盖完整帧复用、缺帧不复用、复制中断续传、两次孤立帧各计一次失败。离线核对不产生新增方法的成绩。

另在一次性临时目录禁用模型调用，以模拟回执跑通 560 行封存、评分、导出和只读核验，包含未封存拒绝判分、空包、读者和裁判各有两次技术失败的案例。所有模拟文件随临时目录清理。
