# 内部小榜 v1

2026-12-29。先登记或复现方法，再试开发题。榜单按基准、原始快照、样本版本、可见历史、方法版本、指标和预算分开。首轮仅测来源检索，不给问答、行动或全系统打分。不能与作者整套跑分混排。

## 运行前约定

- 外部方法先查论文表、数据和实现，复跑公开结果。记录原值、本地值、分母和不一致原因。分清同设置数值复现、与作者代码等价、仅有改编或未复现。内部方法先重放已有独立实验。未通过或无原始结果的方法只列待核，改写的适配器明确标出。原始复现题和已使用的开发历史均标为已见。
- 对比 LongMemEval 官方 flat-bm25、KoKoRo 经典搜索、工作区 AgentRecall 词法组件。前者先核原始 S，另查 M。后两者在既有合成回放 05 上逐条比对来源与展示原文。只比较等量来源，不推断同 token、同耗时的回答收益。每题从隔离历史重建。主指标 All@5 为前五条包含全部标注来源的题占比，辅报 Any@5。空返和异常记零，缺题或错版本拒绝生成榜单。
- LongMemEval-S cleaned 取用户侧会话，排除实验 003 及同根题号、共享目标会话，拒答和无用户标注另列。按题型分层，按母池题量加权。LoCoMo 按整段对话抽簇，每段抽第 1–4 类各 2、3、1、6 问，按这套固定比例计分。无完整四类的对话不入此诊断，缺失或无法解析的证据排除。文本仅含说话人和发言。保留对抗题做后续诊断。两个库都只读问题正文，检索器拿不到标注、答案或原始 ID。
- 使用开发池的逐题结果模拟 500 次，三种方法共享抽样。候选规模为 S 的 48、72、96 问，LoCoMo 的 3、5、7 段对话（36、60、84 问）。按三方法中最差的平均绝对误差不超过 5 个百分点且第 90 百分位不超过 10 个点选最小规模。都未达标就选最大规模并标记不足。另报全池差距至少 5 点的两两严格反转率和打平率。固定样本使用独立预设种子 mini-v1，禁止按分数挑种子。节约按题数与需索引的历史量计算，不能换算成实际费用。模拟误差只描述这三种方法与开发池，不是未来模型的置信界。
- 小榜只用于发现退化与筛选候选。新方法接近、出现反转或准备给出研究结论时，扩大到完整可比池，另做未用于开发的独立验证。历史重复、单种子或成对案例不能按题数推断独立性。

## 已固定的面板

[内部小榜与复现差异](LEADERBOARD.md) · [固定题号摘要](mini-v1.lock.json)。按带种子的 SHA-256 排序，不依赖文件所在路径或 Python 的随机状态。原始材料、完整题号与逐题输出只留在本机。新增面板另开版本，保留旧版的脚本和锁。

- S cleaned 的 500 问排除旧 34 题及关联记录共 38 问。余下 26 道拒答与 51 道无用户目标题各留 6 道作问答诊断。检索池 385 问。小榜 48 问覆盖时序 16、多会话 11、更新 8、用户 8、偏好 4、助手 1。少量分组不能单独用于排名。
- [LoCoMo](https://github.com/snap-research/locomo/blob/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json) 从四类齐全的 9 段对话按摘要取 7 段开发，保留 1,106 道证据可定位的常规问。按对话等权，类内按 2、3、1、6 的比例加权。固定样本为 5 段各 12 问，另取每段 2 问对抗题。题号为 sample_id 加从零开始的 qa 下标。向方法提供文本，不给图片、摘要和评分标注。
- 以下仅生成抽样清单。referent 三类各 3 对，dc-retail 四类各 4 对，保留两侧全部历史。cognoscenti 六类各 4 问，回放完整事件流至对应截止。groupassist 取六种任务难度组合齐备的 5 个群，各组合每群 1 问。namr 只取 dev 的 12 个 episode。drift 取两个 C 面板各三层每层 3 例。forget 使用 synthetic 三个 dev 配置各自的 3 个种子。专项使用 PROTOCOL.md 的隔离要求。尚未复现的方法不填分。BEAM、MemoryAgentBench、PersonaMem-v2 尚未固定版本，留待接入。

## 从仓库根目录执行

Python 3.12。已有环境可跳过安装。带 --fetch 时才下载缺失的公开文件。两个主榜只需要 S cleaned 和 LoCoMo。独立复算原始 S、M 各需约 278 MB 和 2.75 GB，日常复测无需重新下载。使用 uv 或等价的隔离环境。

```sh
P=.kokoro/benchmarks/repro/.venv/bin/python
test -x "$P" || uv venv --python 3.12 .kokoro/benchmarks/repro/.venv
uv pip install --python "$P" -r benchmarks/mini-requirements.txt
python3 -B benchmarks/check.py --fetch longmemeval-s
# 单独复算原始论文的 BM25。已有复现记录时可跳过
"$P" -B benchmarks/reproduce.py --size s --fetch
"$P" -B benchmarks/reproduce.py --size m --fetch
# 日常小榜。首次加 --fetch 取得 LoCoMo
"$P" -B benchmarks/mini.py run --fetch
# 要重建两套开发池及误差表时执行。simulate 只复用本机逐题结果
"$P" -B benchmarks/mini.py calibrate
"$P" -B benchmarks/mini.py simulate
# 要生成所有专项清单和完整校验时执行
python3 -B benchmarks/check.py --fetch referent cognoscenti dc-retail groupassist namr drift forget
"$P" -B benchmarks/mini.py samples
# 取上一次 run 的目录，也可以直接指定运行目录
RUN_DIR=$(ls -td .kokoro/benchmarks/mini-v1/runs/*/ | head -1)
"$P" -B benchmarks/verify_mini.py "$RUN_DIR"
```

输出在 .kokoro/benchmarks/mini-v1/。panels.json 仅含本地题号。每次 run 写入独立 runs 目录的 scores.json 与 board.md。记录源代码及样本摘要、依赖版本、逐题候选位置、耗时、目标与异常。calibrate 重新生成本机开发池缓存，比较新版本前保留旧缓存。新检索方法按 mini.py 的 METHODS 接口注册，仅接收问题、文本列表、上限，返回零起始位置。加入正式对比前更新方法复现记录、基准行和验证用例。
