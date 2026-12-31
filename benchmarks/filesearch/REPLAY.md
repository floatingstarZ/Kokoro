# FS900 第一版 · 如何复核和续跑

从独立工作树的 `benchmarks/filesearch` 执行。仅当本机已有冻结数据、原始请求及对应虚拟环境时可以复算全部结果。代码仓库不分发模型回执、题目、原始对话、环境或凭据。复算给定的输出可以确定地得到同一分数。重新请求模型有随机波动。

## 冻结识别

|项目|第一版标识|
|---|---|
|方案|[FINAL.md](FINAL.md) · 2026-12-30 22:31:26 北京时间|
|16 个方案的联合清单|`b1b34ce027d062345505b21e9a8981fcdcabb58c55317b305fedc937d7479e82`|
|Mini900|`a4bb78888ea7eb6668fe3d795e112b6236096acc9088f1162ccc6c08648d364a`|
|追加 300|`8ac02c00e7969a1dd323f0224ba4ea0a7087bc1307bdddffe7c9e607af576c82`|
|AMB|`9905feb48f7f0a820629ac06a88b75ecfef77b7f`|
|模型|Codex CLI 0.180.0，搜索和回答使用 gpt-6-luna high，模型判分使用 gpt-6.1-sol high|
|本机依赖|arm64，Python 3.12.13，SQLite 3.50.4，numpy 2.4.3，tiktoken 0.12.0，MAB 评分使用 Python 3.13.11|

`OUT` 为工作树下 `.kokoro/benchmarks/fs-search`。从 `OUT/locks/Lite8.json` 读出 key，按同名 JSON 核对联合清单。对应 `code/<key>/` 存放方案、42 个方法依赖、56 个执行及核验文件和独立的 external 目录。时间是旁边的 `<key>.time.json`。每个方案检查同一份锁，切分使用不同 manifest。核验失败时先定位不同的文件，不重新签当前版本来代替历史版本。

## 只读查看

```sh
./run progress.py
./run progress.py --all
./run progress.py --json
./run campaign.py plan
./run reconcile.py
```

进度统计只读文件，每次执行输出一份快照。inference 是已封存到题级的作答数，judgments 是判分记录条数。选择题等没有模型裁判的题也会有记录。checked 要求相应校验文件齐备。32 个方案与切分的组合共 16,176 条作答位置，多组可引用同一个模型请求。不能将位置总数视为实际调用量。plan 依照开发集调用的精确键去重后放大，只给理想 8 路估计。

progress 中的额度带采样时间，只表示历史读数。reconcile 按运行日志、Weekly 回执和实际模型尝试的时间及数量核对连续完成的方案，不依靠最终分数。其时间戳精度为秒，模型调用起点稍晚于通行检查。它不能替代实时额度读取，也不能据此反推出平台计费公式。

## 判分中断的单独凭证

[INCIDENT.md](INCIDENT.md) 保留了 12 月 30 日 23:44 中断经过。原流程缺少裁判连续两次技术失败的合并分支。续跑时锁定 [resume_campaign.py](resume_campaign.py) 和四份配套文件，补充摘要为 `9f34b9d73ea6ca69f76e7eba0fc2eb16bd04e8df1b13f9d9d0f8db72e8ef1d1f`，保留原锁。这个断点涉及两个已耗尽的完整判分请求。按原定整题记零，记录失败、真实用时和其他量规，保留总分母。原生对照和 Lite8 对 F8 的主比较均未受这两项影响。

在本机先核对原来的 2,156 份文件及中断时的回执，再检验补充清单。下文全部用同一入口执行和复验，防止单独启动原程序把已耗尽的请求视作缺失。

```sh
./run paused.py --check ../../.kokoro/benchmarks/fs-search/proof/pause-afd7a64f6e493320
./run paused.py --check ../../.kokoro/benchmarks/fs-search/proof/pause-0fca8bd1d7d050e1
./run -c 'import resume_campaign as r; print(r.guard())'
```

另见 [TRANSPORT.md](TRANSPORT.md)。12 月 31 日 00:07 的第二次连接中断发生在 Spec 作答阶段。断点后新入口 [transport_campaign.py](transport_campaign.py) 复用前述入口，追加锁定的服务错误立即停发规则和七个耗尽的推理请求。摘要为 `739429fd657d412a3e790059df31fbfef70ce63f485544927258a95253ea5c4e`。六个未能完成搜索的题没有 Reader 请求。没有作答就没有判分请求。七题均保留失败证据。MEME 缺失前测与后测分开处理，门控失败按原约定记零。

```sh
./run spec_checkpoint.py --check
./run -c 'import transport_campaign as t; print(t.guard())'
```

## 追加组的两条部分线索

12 月 31 日 01:12 在完成首两组追加作答、判分后单独封存 [补充记录](PARTIAL_LABELS.md)。原始语料两道拒答题有部分线索，不进完整支持覆盖统计，仍计问答成绩。新的最外层入口只分发这一个事后核对步骤，其余操作继续调用原服务、额度闸门和锁定脚本。运行 `./run -c 'import partial_labels as p; print(p.validate())'` 应得到 `140d607c05c333f30c4d377d6a56b737c90c1ba197d94a200b81d149372491e3`。

## 中断后继续

当且仅当允许发起新实验、未收到暂停要求且额度已复核，才执行这一段。先检查协作目录 `fs900/STOP` 以及有无在途进程。遇到旧的停跑标志，保留原记录并在核实恢复与暂停原因解决后再单独归档。没有自动恢复。

```sh
./run weekly.py && ./run partial_labels.py run
```

每次模型尝试受 `weekly.STOP_PERCENT = 20` 约束。剩余不超过 20%、读取失败或收到限额通知，均中止新增调用，已发请求落盘。余量 21% 时每次检查，22% 时最多 8 次，23% 到 28% 时最多 24 次，更高时最多 64 次，均在 150 秒后重新核对。退出码 10 代表停止状态。限额变更时通知同组持久 Worker。不会创建新的后台任务。

命令按 [campaign.py](campaign.py) 的顺序执行。已封存的组跳过，逐题复用相同摘要的请求和响应。只有技术失败允许相同请求补试一次。禁止因回答质量重试。新判分在全部回答封存后才开始。可用 `./run partial_labels.py run holdout --only Lite8 F8` 将范围限定为一个已登记的子集，同样必须先检查额度。不要同时运行第二个模型批次。

|阶段|样本|顺序|
|---|---|---|
|holdout、independent|711、300|Lite8、F8、Q8、P8、FlexF、Flex、Spec|
|templates|711|OLite8、OF8、OFlex|
|mechanism、repeat|711、300|AM8、RM8、Gate8、Scout8、W2、GF2|
|extra_templates|300|OLite8、OF8、OFlex|

## 离线复验

以下命令不发新请求。replay 需要运行锁，与正在计算的批次互斥。限定一个已完成的阶段也可单独复算。check 检验模型原始帧、答案来源、可见范围、提示、统计量、实际用时和选择路径。replay 以已记录的 Agent 指令重新执行检索，从既有的回答和裁判响应生成同一份评分。缺少响应时必须有真实的失败凭证及锁定的补充清单。已有文件必须逐项一致。

```sh
./run -m unittest discover -s . -p 'test_*.py'
./run partial_labels.py check holdout --only Lite8 F8
./run partial_labels.py replay holdout --only Lite8 F8
./run compare.py test Lite8 F8 FlexF Flex Spec
./run value.py test Lite8 F8
./run robustness.py test Lite8 F8
./run crosscheck.py test primary
./run crosscheck.py confirm primary
```

全部组完成后才启用以下完整验收。若有额度暂停，保留各已完成组的验证和部分进度，不使用 `--final`。

```sh
./run partial_labels.py replay
./run crosscheck.py test primary templates mechanism
./run crosscheck.py confirm primary templates mechanism
./run option_audit.py dev test confirm --templates
./run relation_case.py
./run reconcile.py --final --save
./run receipts.py --final
```

从仓库根目录用 `shasum -a 256 -c` 核对 `OUT/proof/sources-*.sha256` 中对应本版的文件。来源清单涵盖索引、冻结方案、程序读取、问答、裁判、原始帧、时间记录与分析，不随页面更新重写。额度核对与整体验证分别生成本地证书。开发期间已失败的尝试及未知 token 另计，不能补写为零成本。

## 哪些差异可以归给搜索

- 同一份题单先看 Lite8 与 F8，二者用同一答题条件和 8,192 个最终记忆 token 的限制。再看 Lite8 与更强的 FlexF，后者允许宽读。额外的预览、查询改写也消耗模型输入和时间。
- Flex 相对 FlexF 和 Q8 相对 F8 在分散档案上共用相同的新增请求。两条差值不能当成两次独立复现。Spec 同时改变检索和答题。三组以 O 开头的方法复用搜索和证据，单独恢复原模板。只在有完整原生 Hindsight 账本且模板一致时进行同题比较。
- 按 `OUT/experiments/<方法>/<切分>/` 追到某条问题的 trace、答案、判分键，再到 `OUT/rpc` 取全过程。需要分开检查候选有无原文、最终窗口有无决定性限定、Reader 是否确实使用、裁判是否接受。网页只列公开题示例与汇总。
- 失败分析供下一轮设计。留出和追加不能回流到本版选型。各任务的历史成簇、公开题暴露和不同统计尺度详见 [PLAN.md](PLAN.md)、[CONFIRM.md](CONFIRM.md) 和 [RELATED.md](RELATED.md)。

## 原生对照与榜单

当独立原生运行完成并已封存其结果时，用以下只读入口核对。文件侧查询由当前实验按需触发，原生侧来自另一条流水线的保留记录。这些命令不初始化 Hindsight 服务，不修改对方的原始账本。

```sh
./run public.py test all confirm
./run mirror_native.py
./run native_cost.py --matched
./run source_audit.py
./run source_routes.py
./run source_dev.py freeze
./run source_dev.py evaluate
./run external_meme.py
```

第一项读取原 AMB 逐题记录并按题号匹配。第二项要求原生问答与结果齐备，逐条复核原始帧、日期、前缀、回答、裁判和扩展计分。第三项复核建库与召回成本，已完成原模板交叉验证的组还会逐题对齐原生答题请求。最后一项使用 [外部结果说明](REFERENCES.md) 中的本地证据包。外部参考不改变实验锁及排名。

来源核查需先完成 F8 的开发和留出评估，并保留同题原生服务的 `view-*/tables.json.gz` 快照与 `recall/*.json`。`source_audit.py` 按各自的时间边界把上游标注映射到原始会话和段号，再逐级核对 Hindsight 事实的来源与 F8 的实际展示位置。`source_routes.py` 按通道重算 RRF，追查每条路的首位去哪了。生成的逐题文件 `OUT/analysis/native-source-stages.json` 与 `native-first-lanes.json` 只在本机保留。

`source_dev.py` 是事后复盘，只用开发题。按[原设计](SOURCE_DEV.md)先冻结不读标注的选择，再关联标注计算重排前的来源触及数。两份文件在工作记录的 `review/source-dev-{choices,report}.json`。不执行模型、不改变问答得分。网页只给聚合数字、凭据摘要和公开样题。本轮不依据这些分析重选正式方法。

[个性化核查](OPTION_AUDIT.md) 读取已封存的作答、真实可见历史和原始四选项。开发及已经完成原模板的组使用 `./run option_audit.py dev test confirm --templates`。尚未完成原模板时，用 `./run option_audit.py test` 只做来源定位。服务故障后增设无回答状态，开发 29 问的原始核查与第二版逐题完全一致。

榜单先放在协作目录里核对。将 TAG、DAY 换成本次存档标识与北京时间日期，WORK 指向工作记录目录。现存版本使用独立标识。带有 preview 标记的草稿不允许写入榜单。

```sh
WORK="$KOKORO_SPACE/workspace/memory-research/fs900"
./run release_book.py "$TAG" "$DAY" --native
./run dashboard.py "$WORK/$TAG.json"
./run verify_book.py "$WORK/reports/$TAG/Notes/FileSearch-$TAG.json" --seal
./run attach.py "$WORK/reports/$TAG"
./run ui_check.py "$WORK/reports/$TAG"
```

每版正式成绩同时绑定 `./run reconcile.py --save` 输出的当前完成组用量凭证。全量验收须加 `--final`。默认要求正式样本的三类组都经验证。只到主组阶段可指定 `--through primary`，仅完成 711 主组时可指定 `--through holdout`。只展示复核过的组，部分中断项单列在进度记录。无原生审计时省略 `--native`。调试版用 `--preview`，输出在 `$WORK/stage`，原封存报告不覆盖。

报告在独立目录生成。网页读取汇总数据，完整题面和证据正文不会通过 JSON 批量导出。使用者可下载总体成绩、成对分差、证据摘要、聚合 JSON 和校验和。正式写到本机榜单还须确认网页基底与暂存时一致，运行 `attach.py` 的 `--apply`、项目的 `board_versions.py --save` 与 `--check`，最后以 `ui_check.py` 的 `--live` 复核本机页面与下载。v035 开发版的原始模板及 CSV 继续保留。网页资料和临时浏览器检查文件都不作为推理输入。

`verify_book.py` 只以 Python 标准库和 NumPy 从封存的逐题账本独立复算。它复核每个分数、各阶段调用数、总 token、推理 P95、配对胜平负、汇总与下载的对应关系。用每组历史被抽取的次数作矩阵权重，复算 20,000 次配对区间。它复用冻结的抽样种子和已经判分的回答，能够发现汇总或网页导出的错误，不能估计重新作答和重新判分的波动。`--seal` 将复核结果写在报告目录的 `independent-recount.json`。以后重新核对时省略 `--seal`，不会改动原版。

## 单题追查

```sh
./run case_cli.py dev life__马秀兰_q182 Lite8 F8 P8 --lines 13526 13558
./run case_cli.py dev life__于晓雯_q192 Lite8 F8 P8 --lines 14750 14751 --text
./run case_cli.py dev long__a08a253f Flex Archive --text
./run case_cli.py test life__叶明轩_q174 Lite8 F8 --lines 7995 8622 9555 --text
./run case_cli.py test long__ce6d2d27 Lite8 F8 --lines 9 190 199 201 --text
./run case_cli.py test life__于晓薇_q15 Lite8 F8 --lines 5315 5316 5318 --text
./run case_cli.py test life__于晓薇_q18 Lite8 F8 --lines 3751 3787 4109 4395 --text
./run case_cli.py test locomo__conv-26_q17 F8 --lines 89 --text
```

只接受已通过原始帧审计的样本。默认显示路径、模型调用和证据位置。LongMemEval 与 LoCoMo 会额外显示可映射的上游标注。每路查找的名次、融合次序、模型点名和最终展示位置分别记录。名次从 1 开始。空值可能是未命中或没有执行该阶段，应结合该组的路线判断。`--text` 在本机显示题面、指定来源、提交答案与逐条判分。`--full` 另展示整个搜索轨迹和最终正文，不宜公开分享。

出游问题中的 13526 和 13558 在 Lite8、F8、P8 的最终展示位置都为空，只有 F8 获得通过。车险题的两条付款信息在 Lite8 展示位置为 80、81，两个程序对照均没展示。健身题原文 341 在两组都排第 154 段。三个例子分别帮助排查无依据的正确答案、找回缺失证据、已有证据的阅读遗漏。


## 只核对发布时的原件

[pin_report.py](pin_report.py) 只读检查依赖 Python 3.11 或更高版本的标准库。把 `TAG` 换成报告页顶部的标识，可用 `--expect` 与实验结论中记录的 SHA-256 核对。快速模式覆盖当时 HTML 归档、表格、复算结果、恢复凭证，以及代码和日志副本。完整模式还要求正式收尾的原始证据清单，逐份校验指纹，不会再向模型发送请求。清单指纹用于检测变更，不提供第三方签名。

```sh
python3 -B pin_report.py "$TAG" --check
python3 -B pin_report.py "$TAG" --check --full --expect "$DIGEST"
```

发布者在本机完成 HTML 归档和实际访问校验后，用 `./run pin_report.py "$TAG" --bind "$VERSION"` 建立凭证。完整版加 `--ledger "$RECEIPT"`，值为 `receipts.py --final` 输出的 64 位文件名，不含扩展名。首次建立后不可覆盖。所有原始数据、日志和凭证只保留在独立工作树，不放在网页路径。

[多跳核查](relation_case.py) 在首六组留出结果封存后运行 `./run relation_case.py`。定位同一合成档案的排位、实际入选原文、三次多跳失分和另一个格式差异。同时读出有疑义的作品题，保留原评分。

## fs900-final1 的本机复验顺序

所有命令均在 `benchmarks/filesearch` 下运行。下列检查依赖同一台机器上保留的凭证，不发模型请求。先用 `pin_report` 核对网页及源码副本。对当前工作树执行 `replay` 时，原始锁和外部依赖必须仍然匹配。

```sh
TAG=fs900-final1
WORK=../../.kokoro/shared/workspace/memory-research/fs900
OUT=../../.kokoro/benchmarks/fs-search
./run pin_report.py "$TAG" --check --full
./run report_tables.py "$TAG" --check
./run address_review.py --check
./run verify_book.py "$WORK/reports/$TAG/Notes/FileSearch-$TAG.json"
./run progress.py --all
./run reconcile.py --final
```

四次服务中断中，两次发生在判分，两次发生在作答或搜索。原件、失败帧、事前上限和是否重试可分别核对。已归档的历史 STOP 不会因复验被重新创建。实时额度与历史账本分开处理。

```sh
./run paused.py --check "$OUT/proof/pause-afd7a64f6e493320"
./run spec_checkpoint.py --check
./run paused.py --check "$OUT/proof/pause-0fca8bd1d7d050e1"
./run oflex_checkpoint.py --check
```

该版按以下顺序分三段执行了全部离线回放。F8 在第三次服务中断期间已经重放，后两条命令复用它。以后一次完整复验只需运行上面的 `./run partial_labels.py replay`。日志追加到本机，核对历史发布包请使用快照里的副本。

```sh
./run partial_labels.py replay holdout --only F8
./run partial_labels.py replay holdout --only Lite8 Q8 P8 FlexF Flex Spec
./run partial_labels.py replay independent templates mechanism repeat extra_templates
```
