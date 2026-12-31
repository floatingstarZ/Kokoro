# Mini700 错题与评测复核

2026-12-30 · v030 · [案例与全部分项](http://127.0.0.1:8792/leaderboard/?view=bad-cases) · [复核表](http://127.0.0.1:8792/leaderboard/?view=bad-cases#bcAudit) · [原榜](http://127.0.0.1:8792/leaderboard/?view=main)

700 题的五组主表加 Dense15 消融共 4,200 份作答。排除 No Memory 后，455 题至少一组未满分，102 题五组均未满分。BEAM 有部分分，不能把未满分都算成答错。页面挑选的 11 题包括错误、争议和满分反例，按诊断价值选取，未用于估计错误归因占比。

| 方法 | 零分 | 部分得分 | 低于 No Memory | LongMemEval 助手回忆答对 / 16 |
|---|---:|---:|---:|---:|
| KoKoRo 首包 | 314 | 38 | 27 | 11 |
| Hindsight 回放 | 135 | 62 | 26 | 16 |
| Mem0 OSS | 141 | 60 | 14 | 7 |
| RAW-RAG | 148 | 63 | 25 | 16 |
| Dense15 | 209 | 61 | 23 | 15 |
| No Memory | 610 | 2 | — | 1 |

## 先检查评测

- **题面时间。** 全部 840 份 LoCoMo 输入都使用了各自历史第 9 个时间点。10 份历史的最终时间都更晚。冻结 AMB 源码 locomo.py 第 107–116、243–249 行已经按会话号排序，但这批输入使用存档元数据，仍要核对实际题面。修订时从原始会话号重算日期并相互校验。重建受查询日期影响的检索，再重答。当前不能由此推算改分幅度。
- **标答。** 冻结的 locomo_fixed_exclusions.json 与本地 140 题相交 5 题。剔除后 135 题沿用同一组旧答案和旧日期，不能当作重新运行 LoCoMo-fixed。conv-48_q87 的旅行地混淆了两位说话人，原文第 136、516、615 条可以交叉核对。
- **历史边界。** [PersonaMem 原版说明](https://huggingface.co/datasets/bowen-upenn/PersonaMem-v1/blob/a8076d5608c93ba2a28983cd78aa99b01a163ae7/README.md) 明确使用 Python 的前缀切片。逐题核对原问题、四个选项、标答、用户和 37 份完整历史。140 题的公共历史超出本题可见范围 1 至 26 条。把截止后每条发言去掉角色前缀、折叠空格和大小写，检查前 64 个字符是否出现在记忆文本且未在有效历史中出现。至少 73 题有匹配，Hindsight 回放 71、RAW-RAG 49、Dense15 50、KoKoRo 17，题号重叠。Mem0 为 0 只能说明未匹配到长原文，摘要仍可能携带后续信息。命中不代表泄露了答案，未量化对得分的影响。
- **裁判。** 15_temporal_reasoning_0 两个等义答案都缺起止日，同一量规得到 0.5 和 0。1_event_ordering_1 把集成测试写在部署之前仍满分。检查 beam.py 第 764–786 行可见，当前标准逐条评主题覆盖。该分数不保证事件顺序正确。LongMemEval 的 b46e15ed 按 longmemeval.py 第 204–215 行允许差一个时间单位，宽松判对属于预设规则。
- **可复算范围。** 840 份 PersonaMem 直接比选项，840 份 BEAM 按 2,058 个量规引用逐题平均，其余 2,520 份复算布尔判分。所有分数吻合。核验请求指纹、成功回执、Reader 输入、Judge 所见问题和答案。2,100 份早期 Reader 输入和 655 次判分引用使用重建请求，原始请求可用的分别为 2,100 和 3,923。引用数包含复用。没有把 4,200 份答案重新提交给新裁判，也没有对每题人工裁决。

本地 AMB 源码在 .kokoro/benchmarks/alignment/src/memory_bench/dataset，冻结版本 9905feb48f7f0a820629ac06a88b75ecfef77b7f。Hindsight 使用上游检索文本，无法仅据此确定原生 Retain、图搜索或重排环节的责任。

## 改进试验

1. **优先修订评测。** 保留旧版本，仅在新版本修改当前日期和可见前缀。按历史、截止位置、正文摘要和配置缓存。同题分别运行改日期、改前缀两种处理，检查边界后的发言不再可见。对无法重建上游检索的回放单列缺项。冻结标答争议清单后，盲化方法名和分数，独立复核正反例。BEAM 另加等义改写与倒序两种对照。倒序答案如果仍不降分，顺序指标不可用。
2. **助手原话回查。** 在 8aef76bc 的第 2 条原始回复中找到密封剂。Mem0 的 193 条写入事实未命中产品名或相关关键词。对照原配置、只加助手原文索引、保留索引但随机替换证据三组。固定返回 token 上限。分别记录来源命中、关键短语可见和答对率。若只改善命中而没有改善答案，转查 Reader。
3. **时间和实体核验。** 针对 5K 题交换两条成绩的顺序，分别询问上一次和最新值。针对海报题只改项目身份，检查拒答与误拒。针对 LifeBench 区分设立、实际执行、不同产品。固定总上下文和 Reader。对缺证据题，不以拒答率单一上升作为改进。

本轮 11 例均视为已看开发例。后续用未见历史验收，按历史配对重采样，先登记主要指标和失败界限。给出改对、改错、95% 区间、读取量和 P95 延迟。若增益区间跨零，不据此宣称稳定优势。若负例恶化，检查后再考虑推广。

## 复算

在独立工作树根目录使用已有缓存。首次重建只需下载下面两份公开原件，脚本固定检查 SHA-256。已有文件时直接执行最后两条命令。无需模型或用户对话。

```sh
D=.kokoro/benchmarks/bad-cases
mkdir -p "$D"
base=https://huggingface.co/datasets/bowen-upenn/PersonaMem-v1/resolve/a8076d5608c93ba2a28983cd78aa99b01a163ae7
for file in questions_32k.csv shared_contexts_32k.jsonl
do
    test -f "$D/$file" || curl -fsSL "$base/$file" -o "$D/$file"
done
python3 -B benchmarks/bad_cases.py
node benchmarks/check_leaderboard.cjs
```

运行 bad_cases.py 加 --write 仅更新 references.js 中的 badCases 字段。页面 CSV 每题一行，有六个原分、LoCoMo 时间和排除标记、PersonaMem 截止与多余条数、每种方法第一条匹配的位置。位置从 1 开始，0 表示没有发现该种逐字匹配。原始账本在 research/memory/Notes/Mini700-five.csv 和 .kokoro/benchmarks/ablation700/qa/ledger.csv。勾稽时通过例题下方的 Reader 与 Judge 指纹定位相应调用。
