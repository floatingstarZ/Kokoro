# KoKoRo 首次使用与维护

适用范围为 **v0.13.0**。已有服务请先读[升级与回退](#升级与回退)。需要排查异常可直接查[故障表](#排障)。[版本变化与验证范围](v0.13.0/README.md) · [系统架构和协作案例](../README.md#系统架构)

## 准备源码

- 需要 macOS 或 Linux、Python 3.11 及以上（含 venv 和 pip）、可用的 [Codex CLI](https://github.com/openai/codex) 和浏览器或交互式终端。先在可信项目里确认 Codex 能独立回答一句话。模型调用可能产生费用。
- 收到源码压缩包时，解压并进入含 `nightly.sh` 的根目录。也可以用 Git 获取公开仓库的稳定分支。核对提交号，确认与交付版本一致。

```sh
git clone --branch main https://github.com/floatingstarZ/Kokoro.git
cd Kokoro
git rev-parse --short HEAD
```

以下都从源码根目录执行。在运行安装脚本前检查版本。它会创建或更新仓库内的 `nightly/.venv` 并通过 pip 读取[依赖清单](../nightly/requirements.txt)，通常需要访问包源。系统默认 Python 较旧时，可将安装命令改为 `PYTHON=python3.12 ./nightly/setup.sh`，前提是已安装该解释器。

```sh
python3 --version
codex --version
./nightly/setup.sh
nightly/.venv/bin/python -m pip check
```

源码方式无需安装全局 `kokoro` 命令。没有源码、只收到 wheel 时，可跳到[安装包用法](#使用-wheel-安装)。

## 使用 wheel 安装

在收到的文件所在目录校验 SHA-256。macOS 使用 `shasum -a 256`，Linux 使用 `sha256sum`，对照交付清单。继续前请注意 Web 和 TUI 均默认授予 Agent **Full Access**，只在可信环境中运行。

```sh
python3 -m venv "$HOME/.venvs/kokoro"
. "$HOME/.venvs/kokoro/bin/activate"
python -m pip install ./kokoro_proactive-0.13.0-py3-none-any.whl
python -m pip check
kokoro --version
P="$(mktemp -d)"
kokoro web start -C "$P" --port 0
kokoro web status -C "$P"
kokoro web stop -C "$P"
```

改用自己的项目时，将 `P` 设为它的绝对路径。用 `kokoro web open -C "$P"` 打开 Web，或在交互式终端执行 `kokoro tui -C "$P"`。安装包内置静态资源和三项技能，Python 依赖由 pip 安装，Codex CLI 另行安装和登录。下文源码命令中的 `./nightly.sh web` 和 `./nightly.sh tui` 可分别替换为 `kokoro web` 和 `kokoro tui`。

**本地定制**　默认从项目的 `.kokoro/code/` 运行。改动只影响本项目，启动或升级不会覆盖已有副本。改坏后可以停服，再用 `kokoro web open --global` 或 `./nightly.sh web open --global` 启动安装版。[修改、迁移和恢复](v0.13.0/README.md#每个项目运行自己的-kokoro)

**数据位置**　首次启动会在项目中创建 `.kokoro/`。用 `kokoro web path` 确认共享目录。移动前先停服，带上整个隐藏目录。跨项目偏好与登录配置留在本机。已设置 `KOKORO_SPACES` 的项目沿用原有外部布局。[目录与备份说明](v0.13.0/README.md)

## 第一次使用

> **先确认权限。** Web 和 TUI 默认让 Codex 使用 Full Access，可执行命令、联网、读写项目以外的文件。同一 Space 的 Agent 可以互读记录。新状态根只隔开 Space 数据，偏好、登录来源和系统权限仍可能共用。要限制访问，请在隔离账号或虚拟机中准备独立的 Codex 环境。不要将服务暴露到公网，避免分享含访问密钥的地址或截图。

### 用空项目试一轮

在同一个 shell 运行下面的命令。保留打印的试用目录路径，之后可找回记录。日常使用可直接设 `P="$PWD"`，也可以把 `P` 设为另一个已有项目的绝对路径。

```sh
D=$(mktemp -d)
P="${D:?临时目录创建失败}/demo project"
mkdir "$P"
unset KOKORO_SPACES
printf '%s\n' "$D"
./nightly.sh web start -C "$P" --port 0
```

1. 复制输出的完整本机地址。Linux 上包含 `#key=`，macOS 默认没有。左下角应显示 **v0.13.0 · Web**。点 **检查** 查看页面与后台是否同步。
2. 点 **新建 Agent**，填「向导」，点 **创建**。切到 **记录**，输入「请只回复『收到』。」点发送。看到 **已完成** 和答复，说明网页、后台与模型这条路径可用。只看到首页还不能确认模型可用。
3. 试着切到另一会话再回来，检查未发草稿和阅读位置。刷新或关页前先另存草稿。想继续试分工，先让「向导」了解你的取舍，再从 **会话操作 → 创建 KoKoRo** 开始。[普通分身](../README.md#怎么判断分身理解了你) · [Goal 示例](../README.md#试一次-goal)

### 在终端接着用

在同一个 shell 的交互式终端执行。也能跳过 Web 页面，从空 Space 直接启动 TUI。

```sh
./nightly.sh tui -C "$P" --port 0
```

- 已有「向导」时，选中它按 `Enter` 接入原生 Codex。空列表按 `n` 新建，输入名称并确认。接管前先确认其他窗口没有正在输入的内容。
- `Ctrl+Q` 从原生终端回到列表，`q` 退出列表，后台和任务仍在运行。需要在 SSH 上看网页时，只转发服务打印的本机端口，保留地址片段。[更多终端按键](v0.11.0/guide.md#在终端和-ssh-中工作)

### 找回服务和结束试用

```sh
./nightly.sh web status -C "$P"
./nightly.sh web agents -C "$P"
./nightly.sh web path -C "$P"
```

`status` 给出地址或「未运行」，`agents` 显示名称、任务与终端状态，`path` 给出共享目录。要显示进程摘要并尝试打开浏览器，可运行 `./nightly.sh web open -C "$P" --port 0`，这会启动或复用服务。

确认任务结束、队列与自动化已核对、草稿已另存后再停止。此操作影响整个 Space。两条命令应依次显示「已停止」「未运行」。

```sh
./nightly.sh web stop -C "$P"
./nightly.sh web status -C "$P"
```

临时目录可能被系统清理。需要留存的试用记录请先备份。日常使用可以进入自己的项目目录后运行 `kokoro`。若原先设置过外部状态根，试用后请恢复原 shell 环境。

## 升级与回退

以下针对从 v0.12.0 升级的本机源码服务。在原项目路径和原安装位置升级后首次启动，将自动复制旧 Space 并保留旧副本。再移动项目时按[新版备份步骤](v0.13.0/README.md#保护与备份)操作。只想看看新版时，优先用新源码副本和[空项目](#用空项目试一轮)。不要让两个版本同时写同一份数据。

### 先定位和停稳

1. 在旧源码目录、原启动环境里设置 `P` 为原项目绝对路径，执行上面的 `status`、`agents`、`path`。记下源码版本、项目路径、状态根、共享目录、Codex 配置来源和原解释器。确认还能取得同版旧源码及依赖。
2. 保存各窗口草稿和未提交的项目改动，记下会话详情中的 Session ID、Thread ID、Worker 关系、Goal 进度、待核对任务、定时器和触发器。先暂停可能自动派工的 Goal，处理排队和在途工作。备份恢复后过期任务可能再次触发。
3. 对备份涉及的每个 Space 确认可以停机，逐一执行 `./nightly.sh web stop -C "$P"`，再用 `status` 确认「未运行」。若仍在启停或有错误，先排障。不要在数据库正在写入时复制。

### 把数据备份到源码目录外

| 使用方式 | 需要一起备份和恢复的内容 |
| --- | --- |
| v0.12 源码默认布局 | `shared/state/spaces/` 和 `shared/spaces/`，分别放私有状态与共享材料 |
| 设置了非空 `KOKORO_SPACES` | 指定的整个专用根目录，包含私有目录和 `public/`。即使把变量设为默认私有目录，也会改变共享路径 |
| 两种布局都要另存 | 已有的 `shared/preferences/`、项目代码和本机配置。偏好跨 Space 共读，换状态根不会移走它 |

用同一份归档保留 SQLite 及其附属文件、原生会话、共享材料、硬链接和符号链接。不要跟随符号链接打包登录凭据。下面两种命令**只选一种**，在旧源码根目录执行。确认备份目录位于数据和源码之外，权限仅自己可读。每步出错即停止。

从旧版默认布局升级前可用以下命令。

```sh
umask 077
B=$(mktemp -d "$HOME/kokoro-backup.XXXXXX")
printf '%s\n' "$B"
tar -cf "${B:?备份目录创建失败}/before.tar" -C shared state/spaces spaces
tar -tf "$B/before.tar" >/dev/null
```

已使用独立状态根时，用以下命令。先核对变量指向专用目录。

```sh
umask 077
B=$(mktemp -d "$HOME/kokoro-backup.XXXXXX")
printf '%s\n' "$B"
tar -cf "${B:?备份目录创建失败}/before.tar" -C "${KOKORO_SPACES:?请先核对原状态根}" .
tar -tf "$B/before.tar" >/dev/null
```

若原来有偏好目录，另用 `tar -cf "$B/preferences.tar" -C shared preferences` 保存。记录 `B` 的路径。不要把备份、日志、数据库或完整地址上传到仓库。

### 启动新版并核对

在原位置更新到已核准的新版源码，保留本机数据及原项目路径。换到另一份源码时，先把上述数据按对应布局放好。沿用原环境变量，默认布局继续保持 `KOKORO_SPACES` 未设置。重新安装依赖，再启动。

```sh
./nightly/setup.sh
./nightly.sh web start -C "$P" --port 0
./nightly.sh web path -C "$P"
./nightly.sh web agents -C "$P"
```

按新地址重新打开所有页面，重进 TUI。检查版本、会话 ID、原生历史、置顶、Worker 归属、Goal 验收依据和巡检状态、定时器、触发器与 `workspace/` 成果。确认无重复执行风险后再恢复自动化。换端口可能重建浏览器已读标记。

### 核对旧委托和迁入的 Goal

- **旧委托未回信**　新版在任务完成时同时核对原发送方的会话 ID（`sender_sid`）和名称。旧委托若缺少发送方 SID，即使请求了自动回传且 Worker 已完成任务，也不会自动生成回信。同名新会话不能接收这份结果。
- **迁入 Goal**　同一个 Goal 的 `manifest.json` 中，`goal.accepted` 里的委托 ID（`id`）和成果名（`title`）必须各自唯一。任一重复都会阻止该会话导入，系统不会自动合并记录。

遇到这两种情况，先按[排障表](#排障)核对原始记录，再决定是否需要补做。

### 需要回退时

1. 停稳新版所有相关服务，按上面的范围另存升级后的状态与新增成果，保留升级前备份。换回原源码和兼容的依赖环境。**避免旧程序直接打开新版数据库。**
2. 将原状态和共享目录整体移到别处保留。默认布局在旧源码的 `shared/` 下恢复到空位置，用 `tar -xf "${B:?请先指定备份目录}/before.tar" -C shared`。独立状态根则在原路径建好空目录，用 `tar -xf "${B:?请先指定备份目录}/before.tar" -C "${KOKORO_SPACES:?请先核对原状态根}"`。不要覆盖合并两个版本。按需单独恢复偏好，注意其他 Space 的更新。
3. 在原始项目路径启动旧版，重新核对升级前清单。快照之后的新消息不会出现在旧快照里。项目文件修改和已经发生的外部操作需要另外核对。单独复制 `agents/` 无法恢复队列和定时器，详见[数据与迁移](../README.md#数据与迁移)。

## 排障

| 现象 | 先检查什么 | 下一步 |
| --- | --- | --- |
| 缺少 Python、venv、Textual 或找不到启动脚本 | 当前目录是否有 `nightly.sh`，解释器是否达到 3.11 | 补齐对应的 venv、pip，重跑安装和 `pip check`。TUI 需交互式终端 |
| 网页能打开，发送失败 | 在同一环境核对 `codex --version`、Codex 独立对话和模型配置 | 检查 `KOKORO_CODEX` 或 PATH。配置来源按 `KOKORO_NATIVE_HOME`、`CODEX_HOME`、`~/.codex` 选择。已有 Space 的配置副本不会自动覆盖，登录等文件可能是链接 |
| 地址失效或没有权限 | 在原环境运行 `status`，确认是正确项目和端口 | 使用最新完整地址。Linux 保留密钥片段。端口冲突时新服务可用 `--port 0` |
| 列表为空或后台版本不对 | 对照 `-C` 的真实路径、`KOKORO_SPACES` 和 `path` | 检查是否带上了隐藏目录 `.kokoro/`，或切换了外部状态根。只需更新页面时保存草稿再刷新。后台过旧时按升级步骤停稳并重启，重复 start 会复用已有后台 |
| 服务启动失败、锁被占用 | 等启停结束，查看报错指向的私有目录下的 `web.log` | 核对目录权限、端口和服务记录，不要直接删锁、删库或分享 `service.json` |
| 升级后旧委托没有自动回信 | 在原 Space 按消息 ID 查原委托的结果和关联回信。可让 Agent 用 [协作脚本](../shared/skills/kokoro-space/SKILL.md) 的 `status` 查询 | 对照 Worker 的原生记录与实际产物。已完成时向原负责人提供结果和证据。状态不明时先核实，勿因缺少回信重派任务 |
| 迁入时提示「同一委托或同名成果不能重复验收」 | 保留原目录和清单，按[唯一性要求](#核对旧委托和迁入的-goal)核对委托与验收依据 | 从来源端重新取得记录无重复的完整会话目录，停稳服务后再导入。不要改 ID 或换成果名绕过检查 |
| 断线后任务「待核对」 | 查看原生记录、实际产物、原委托与回信各自的状态 | 确认结果后再解除阻塞或补发，避免重复执行。HTTP 409 时刷新列表核对状态，[错误码说明](maintenance.md#从错误码判断下一步) |

更多入口见[验证说明](verification.md)、[版本记录](README.md)和[如何接管任务](../README.md#怎么跟进和接管任务)。
