# 从干净目录复现 R5

## 1. 选择运行方式

所有命令从完整的 KoKoRo Git 仓库开始。不要用只含文件的源码 ZIP。引擎从本仓库的 `7469dc80305a27fdc26b74a28aac855471247807` 读取跟踪文件，并仅在实验目录应用 [R5 差异](../scripts/engine.patch)。浅克隆需要先补齐该提交。实验不会修改主项目源码、日常 Space 或 Codex 的全局配置。

```sh
./nightly/setup.sh
P="$PWD/nightly/.venv/bin/python"
E="$PWD/experiments/001_autonomous_research"
RUN="$PWD/.kokoro/experiments/smoke-01"
"$P" -B "$E/scripts/prepare.py" "$RUN" --engine-only
"$RUN/lab" tests
"$RUN/lab" web
"$RUN/lab" report
"$RUN/lab" board
"$RUN/lab" stop
```

离线模式禁用 `launch`。每次准备必须使用新目录。准备失败时保留现场，排查后换目录。可以通过 `LAB_PYTHON` 临时指定已安装相同依赖的解释器。

## 2. 准备独立工程

完整路径按 Apple Silicon、Lima VZ 和 Ubuntu 24.04 ARM64 设计。需要可用的 Codex CLI 和本地登录，支持本实验配置的模型。模型和推理配置见 [pilot.py](../scripts/pilot.py)。环境预留 5 CPU、8 GiB 内存和 20 GiB 虚拟磁盘容量。

**运行边界**　模型有宿主文件和命令执行能力，工具无需逐次批准。独立的 HOME、Space 和工程目录用于分开状态，不能限制宿主访问。请在自己控制的环境中运行，只使用允许交给模型处理的材料。启动后持续自主运行，产生真实用量。只想验证工程用例时可以省略登录和启动模型。

准备自己的单份 ShareGPT JSON，例如下面这份合成数据。支持对象或只含一个对象的数组。角色接受 human/gpt 或 user/agent。原始文件不改写，工作副本统一角色、逐行排版，保留消息顺序和正文。单行超过 30,500 字节会停止准备。选择能放进模型窗口的记录，给后续研发保留余量。

```json
[{"id":"demo","conversations":[
  {"from":"human","value":"同一实例在两个工作角的功耗差多少？"},
  {"from":"gpt","value":"报告只列出了一个数。"},
  {"from":"human","value":"先找出实际用了哪份库，再做个能解释差异的功能。"}
]}]
```

将输入和镜像放到自己指定的位置。镜像由 [Lima 模板](../scenarios/opensta/sta.yaml.in) 中的摘要校验。下面是原实验镜像位置。如需其他镜像，应先单独验证并更新模板。

```sh
RUN="$PWD/.kokoro/experiments/opensta-01"
REF="$HOME/Downloads/reference.json"
IMG="$HOME/Downloads/ubuntu-24.04-arm64.img"
curl -fL https://cloud-images.ubuntu.com/releases/noble/release-20260321/ubuntu-24.04-server-cloudimg-arm64.img -o "$IMG"
"$P" -B "$E/scripts/prepare.py" "$RUN" --reference "$REF" --image "$IMG" \
  --auth "$HOME/.codex/auth.json"
"$RUN/lab" vm
```

默认按提交下载 OpenSTA 和 CUDD。离线环境可以追加 `--bundle PATH`（包含指定 OpenSTA 提交的本地浅 Git bundle）、`--cudd PATH`（指定提交的 git archive 经 gzip -n 压缩）和 `--debs DIR`（Ubuntu ARM64 的依赖目录，带 SHA256SUMS）。依赖列表和安装步骤见 [provision.sh](../scenarios/opensta/provision.sh)。`--auth` 在运行目录创建指向现有凭据的链接，勿分享运行目录。

## 3. 启动与观察

```sh
cd "$RUN"
./lab web        # 默认回环随机端口，可在准备时选择 --port
./lab report     # 生成当前实验的本机设计页
./lab board      # 获取本次服务的地址
./lab launch     # 从这里开始实际调用模型
./lab guide      # 在独立的说明群列出角色和首信
./lab status     # 打印群地址、状态、心跳
./lab check
./lab progress
```

在项目群观察 Master 的决策，点击 Master ↔ Servant 看每笔工程委托和回传。负责人可选用 `fork-worker Servant 新名字` 从最近完成的轮次分叉自己的 Worker。新会话继承历史和负责人，仍需单独委托。共享工作区中要避免同时改同一文件。

首轮派工后可运行 `bash desk/check-first.sh`。可选设置 `LAB_URL` 为本次 Web 根地址，配合 Node、Playwright 和 Chrome 验证聊天。脚本检查角色、原文分段返回、派工时间和 Token。要求原文按完整连续段原样返回，遇到分段变化、日志格式变化或自动压缩时应人工复核。工具看到全文只能证明材料到达，不能证明理解质量。设计页通过 `./lab report` 刷新。

## 4. 回放与停机

`./lab replay` 在已构建的虚拟机中运行[公开的双角用例](../scenarios/opensta/power-corners.sh)。无需启动 Web 或模型。每次向 `workspace/runs/power-corners.*` 写独立记录。输出包含源码状态、输入摘要、完整模型组和缺模型组的日志与退出码。缺模型组可能返回 139，详见[验证记录](VERIFICATION.md)。

```sh
./lab pause
./lab status     # 已经开始的工作仍可能在执行，等 running 和 sending 清空
./lab stop
./lab vm-stop
# 恢复同一实验
./lab vm
./lab web
./lab status
./lab resume
```

恢复时不重复发首信。异常关机遗留的未确认任务需要先核对日志与实际产物，再决定是否继续。端口和设计页地址可能变化。停止使用实验时不要只关闭浏览器。

## 5. 保留什么

运行目录内的 `private/`、`room/`、`.lima/`、`home/`、原始输入、日志、工作产物和临时链接不提交。OpenSTA 位于 `workspace/code`，有独立 Git 历史。保存工程提交、输入版本、测试命令、回放步骤与缺口，避免用旧产物证明新版本通过。

整理本机历史时可运行 `python3 scripts/preserve.py 新备份目录 实验目录1 实验目录2`（在本实验源码根目录）。它按目录复制脚本、角色、引擎和文档并生成文件校验清单。旧脚本和文档可能嵌有私人示例，备份只留本机。
