# 用三个角色启动一次异步协作

在独立的 Git 项目中写一份 `GOAL.md`，描述目的、可修改范围、验收条件和停止条件，写明允许执行的检查脚本。先读 [三个角色的提示词](prompts/)，按项目调整。启动会实际创建会话并投递任务，使用当前项目的 KoKoRo 后台，未运行时用本仓库代码启动。

```sh
# 在目标工程根目录运行，K 指向 KoKoRo 源码目录
K=/path/to/kokoro
lab() { "$K/nightly/.venv/bin/python" -B "$K/examples/async_team/lab.py" "$@"; }
lab start "$K/examples/async_team/prompts"
```

MasterPlus 在群里出题，Master 回答。双方对齐后 MasterPlus 发出结论并退出，Master 创建群外的持久 Worker Servant。Steward 独立观察群聊和备份。Master 和 Steward 各自管理心跳，Servant 只被动接单，启动脚本发完三封消息就结束。用 Web 定时列表可随时取消心跳。若已有同名角色或中途启动失败，先检查现有会话，避免重复创建。

## 保存并验证一个检查点

无需先启动团队即可使用这两条命令。将脚本路径与输入文件写入任务说明，让 Servant 也能执行。

```sh
lab checkpoint 1 --check verify.sh --include data/input.txt
lab replay 1
lab replay 1 --run
```

- 在工程同级的 `<项目名>-checkpoints/0001/` 保存 Git 跟踪的工作文件、检查脚本和逐个指定的额外文件。保留当前编辑，略过已删除文件，拒绝链接和同号覆盖。不要包含密钥或私人数据。
- 保存时在副本执行 `sh verify.sh`，保存日志、退出码、提交号、Python 与平台版本、文件校验值和权限。检查失败仍保存证据，命令返回非零。
- 回放默认只校验并恢复到新临时目录。`--run` 会在该目录重跑，逐字比较日志摘要和退出码。含时间戳的日志可能不一致。查看后自行清理输出的目录和日志。
- 仅使用可信脚本和可信快照。副本没有沙箱隔离，脚本仍能访问主机。快照不打包解释器、外部服务和未指定的未跟踪文件。

## 消息边界与存储成本

启动器要求独立空白 Space。Master、Steward 自设心跳，MasterPlus 对齐后退出。Servant 不入群，无心跳，也不能主动派工。Master 建立 Worker 后用 `peers.py observe Servant Steward` 授权，派工带 `--worker --return-result`。Steward 用 `peers.py watch Servant` 按需看双方任务和回传，Master 加 `--off` 撤销。这是同伴接口的消息边界，主机文件权限和主人 Web 管理权限不变。

```sh
lab storage
lab checkpoint 2 --check verify.sh --include data/input.txt
lab replay 2 --run --discard
```

每种文件内容在同级快照目录的 `objects/` 保存一次。每个编号保存引用清单和检查日志，不重复保存相同输入。不要单独移动编号目录或手动删除对象。回放兼容旧版目录。验证用独立的可写临时副本，`--discard` 在结束时清理本次回放副本和日志，保留快照。

Master 在保存前、Steward 在心跳时运行 `storage`，核对当前磁盘与回放盘余量、最近五轮的新增对象字节、清单与日志大小、回放预估。数值按文件长度计算，实际分配受文件系统影响。新版写入前估算新增对象及完整工作副本，至少另留 256 MiB。检查脚本自己的额外输出需要另算。中途失败可能留下可复用的未引用对象，工具不会自动清理历史数据。
