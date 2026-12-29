# KoKoRo for macOS

把本机 KoKoRo 工作区放进独立窗口。关窗后可以从菜单栏或程序坞回到工作区。任务完成时，程序坞图标上的红色数字会显示未读回复数。

## 从源码启动

需要 macOS 图形桌面、Xcode Command Line Tools、Python 3.11 或更新版本，以及已完成登录的 Codex CLI。在可信的 KoKoRo 仓库根目录运行以下命令。已有 `nightly/.venv` 时可跳过第一行。

```sh
./nightly/setup.sh
./macos/build.sh
open macos/build/KoKoRo.app
```

首次打开时，App 通过项目的 `nightly.sh web start` 复用或启动本机服务，默认端口为 8771。没有 Agent 时可以在窗口内创建。⌘R 重新连接窗口，⌘B 在浏览器打开，⌘Q 退出桌面端并保留后台服务。

可以把构建好的 App 复制到个人「应用程序」目录。它使用本机临时签名，并在 Info.plist 中保存项目绝对路径。请勿分发构建产物。移动仓库后需要重新构建。

### 可选设置

- `./macos/build.sh /path/to/kokoro` 指定另一个已完成安装的源码目录。再加一个 32 位小写十六进制的 Agent SID，可指定首次打开的会话。以后优先恢复上次查看的位置。
- 默认沿用启动环境里的代理变量。使用 `KOKORO_DESKTOP_PROXY=1 ./macos/build.sh` 构建时，App 会在新启动服务时为未设置的代理变量补上本机 7890 端口。回环地址直连。已运行的服务保留原有环境。
- 「工作区 → 用本机代理重启后台」会检查代理、项目和任务状态，并要求确认。重启会断开所有终端，未发送的终端输入可能丢失。请先保存输入，重启期间避免提交新任务。

## 角标如何计数

首次加载取当前「最新回复」作为起点。此后只统计列表中最近 50 条最终回复里的未读项。生成中的片段、失败和中断都不计入。

- 在前台查看会话，最新答复末尾进入可见区域后，该会话的未读数清零。终端需要已连接到对应会话并滚动到底部。
- 「最新回复 → 全部标为已读」可以一次清空。独立浏览器和 App 分别保存已读状态。
- 最小化、隐藏或关窗后，App 仍会约每两秒查询一次本机服务。⌘Q 退出后停止检查。网络中断时保留上一次的计数。

## 复验

构建后在仓库根目录执行以下命令。Node.js 测试只用标准库。第二项需要已登录的 macOS 图形桌面，会短暂打开测试窗口并切换焦点，使用临时 Space 与模拟回复。

```sh
node macos/check_badge.cjs
nightly/.venv/bin/python -B macos/check_badge.py
```

[DockBadge.js](DockBadge.js) 负责读取回复和已读标记。[main.swift](main.swift) 检查消息来源并更新原生 Dock 图标。[BadgeProbe.swift](BadgeProbe.swift) 仅在测试构建中启用。
