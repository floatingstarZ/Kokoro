# 实验与兼容入口

当前 Web、TUI 和协作实现见 [src/kokoro](../src/kokoro/)，专项测试见 [tests/network](../tests/network/)。从[维护说明](../docs/maintenance.md)可按原文件名查找现有模块。

[002_agent_network](002_agent_network/README.md) 保留 v0.3.0 的实验记录和两条兼容命令入口 [web.py](002_agent_network/web.py) 与 [web_checks.py](002_agent_network/web_checks.py)。旧记录中的其他检查脚本已移至 [tests/network](../tests/network/)。

## 001 系列原型

旧目录 `exps/001_*` 已移至 `exps/archive/001_*`，原编号和目录名不变。各 README 中的命令从仓库根目录执行。设计与来源见[历史材料](../docs/archive/README.md)。

| 实验 | 重点 |
| --- | --- |
| [001 原生终端](archive/001_native_codex_tui_wrapper/README.md) | Textual 外壳、原生 PTY 和浏览器终端 |
| [002r 工作区](archive/001_002r_web_session_workspace/README.md) | 会话选择、恢复、分叉和工作区信息 |
| [003r Agent Fleet](archive/001_003r_agent_fleet/README.md) | 多会话概览、谱系树与卡片 |
| [004r 存储](archive/001_004r_session_storage_capture/README.md) | 存储目录、备份恢复、SQLite 索引与终端录制 |
| [005r 控制面](archive/001_005r_grok_control_plane/README.md) | 角色、记忆、重定向与审批草稿 |

这五个原型从 [vendor](../src/kokoro/web/static/vendor/) 读取 xterm.js、样式和插件。原 `web_assets/` 中相同的副本已合并，MIT 许可见 [xterm.css](../src/kokoro/web/static/vendor/xterm.css)。复现时请保留完整源码目录。004r 和 005r 还引用 [infra](../src/kokoro/infra/)。

原型脚本默认使用 001 下的虚拟环境，也可用 `KOKORO_PYTHON` 指定解释器的绝对路径。旧脚本会设置本地代理，Web 原型会用 `codex --yolo` 启动原生终端。请在隔离环境中使用临时 HOME、CODEX_HOME 和工作区，避免接入日常会话和服务。只查看参数可在脚本后传 `--help`。
