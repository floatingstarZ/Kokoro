# 让 Agent 帮你安装 KoKoRo

把下面这句话发给能在你电脑上运行命令的 Agent。macOS 和 Linux 均可。

> 请按 https://github.com/floatingstarZ/Kokoro 的 INSTALL.md 帮我安装 KoKoRo。先和我确认源码目录与工作目录，再启动带 Tutorial 的 Web 工作区。完成后给我打开方式和停止命令。

## 给安装 Agent

### 1. 先问清两个位置

先检查系统、Git、Python 3.11+（含 venv、pip）和 Codex CLI。先看是否已经下载了仓库。若用户已指定路径，直接沿用。缺信息时合并成一次确认，例如下面这样。

> KoKoRo 程序放到 `~/Apps/KoKoRo`，第一次试用在空目录 `~/KoKoRo-Playground`，可以吗？也可以选一个你信任的现有项目。普通 Agent 默认有 Full Access，能联网、执行命令和读写工作目录外的文件。使用模型可能产生费用。

工作目录决定 Agent 在哪里干活。`.kokoro/` 保存该项目的运行代码、会话和状态。机器相关数据在 `~/.local/share/kokoro/`。空目录方便试用，不能限制系统权限。不要把用户主目录或磁盘根目录当作默认工作区。

若环境缺软件，告诉用户缺哪项，再选取适合其系统的安装方式。请用户亲自在本机完成 [Codex CLI](https://github.com/openai/codex) 登录，已有可用配置就复用。不要索取密钥、复制登录凭据或修改全局代理。

### 2. 获取源码，配置运行环境

把以下示例中的两个路径替换成用户确认的绝对路径。路径有空格时保留引号。全新安装可运行以下命令。

```sh
APP="$HOME/Apps/KoKoRo"
WORK="$HOME/KoKoRo-Playground"
git clone --branch main https://github.com/floatingstarZ/Kokoro.git "$APP"
cd "$APP"
./nightly/setup.sh
mkdir -p "$WORK"
./nightly.sh web start --tutorial -C "$WORK" --port 0
```

逐步检查退出状态，失败立即停在出错的步骤。依赖只装进源码下的 `nightly/.venv`。系统 python3 太旧时，可指定 `PYTHON=python3.12 ./nightly/setup.sh`。

- 已经在正确的仓库里就跳过 clone。需要更新时先核对远端、分支和工作树，只在干净的官方 main 上使用 `git pull --ff-only`。遇到非仓库的同名目录、未提交的改动或其他分支，保留原状，与用户另选路径。
- 工作目录内已有 `.kokoro/` 时先看 [升级与回退](docs/guide.md#升级与回退)。不要替换项目的运行副本、强制信任来源不明的本地代码或重启现有服务。旧版无法使用 Tutorial 时，可与用户另选一个空工作目录试用。
- 新手入口用 `--tutorial`，普通启动命令继续可用。`--port 0` 为新服务选可用端口，已运行的服务复用原地址。

### 3. 检查后交给用户

在源码目录运行 `./nightly.sh web status -C "$WORK"`，核对工作区地址。打开完整地址，核查左侧是否有 Tutorial 和可输入的「记录」页。无图形界面时通过本地接口只读核对 Agent 列表。只验证实际检查过的项目。不要代用户发出第一条模型消息。

告诉用户源码和工作目录、如何重新打开、如何停止。只给本人返回本机链接，保留 Linux 地址的 `#key=` 片段，不把链接贴到群聊、公开日志或截图。远程机器需使用 SSH 转发回环端口。不要改成对公网监听。

```sh
# 下次在源码目录重新打开，WORK 为同一个工作目录
./nightly.sh web open -C "$WORK" --port 0
# 确认任务结束、终端输入已保存后才执行
./nightly.sh web stop -C "$WORK"
```

## 第一条可以问什么？

在 Tutorial 的「记录」里问「怎么创建 Alice，让她带两个 Worker 做一个摄影主页？」。Tutorial 专门讲操作，不执行命令。要做真正的项目，点左侧 Agents 旁的「＋」，新建普通 Agent。已有其他 Agent 的工作区不会自动插入 Tutorial。
