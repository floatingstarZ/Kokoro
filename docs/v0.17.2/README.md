# v0.17.2 · 第一次使用 KoKoRo

2026-12-29 · [交给 Agent 安装](../../INSTALL.md) · [90 秒互动教程](tour.html) · [自动播放预览](tour.webp)

新用户可以把仓库链接交给能运行命令的 Agent。安装助手先确认程序放在哪里、在哪个目录做项目，再运行安装脚本并返回本机地址。

## 试一次

在装好依赖的源码目录运行，换成你信任的工作目录。

```sh
work="$HOME/KoKoRo-Playground"
mkdir -p "$work"
./nightly.sh web start --tutorial -C "$work" --port 0
```

空工作区会出现 Tutorial。它可以回答「怎么让两个人帮我做一个摄影主页？」。示例问题只填入草稿，用户发送后才会请求模型。它能沿用本次会话的对话内容，工具、个人偏好、外部服务插件和长期记忆关闭。普通 Agent 默认仍有 Full Access。

`web open` 同样支持 `--tutorial`。已有 Agent 时不会创建或覆盖会话，不传该参数时保留原启动流程。使用旧工作区时先查看[升级与回退](../guide.md#升级与回退)。本次更新保留 Web 和 Python 包原有的版本标识。

## 预览与验证

将 `tour.html` 保存到本机后用浏览器打开。用空格暂停、方向键换章，点击截图放大。演示采用 Web 界面和合成会话，摄影主页是效果示意。图片为 BorealFox 的 [Sunshine over Schoodic](https://commons.wikimedia.org/wiki/File:Sunshine_over_Schoodic.jpg)，使用 [CC0](https://creativecommons.org/publicdomain/zero/1.0/) 许可。

- macOS 和 Linux ARM64 各通过 28 套、289 项快速回归。另在 macOS 的全新临时目录运行依赖安装，验证含空格和中文的工作目录、重复启动、唯一空闲 Tutorial、刷新保留草稿和新建普通 Agent 的入口。
- 实际 Codex CLI 连接本地模拟 Responses 端点，核对两轮输入、历史沿用和工具关闭。没有用真实云模型评估答疑质量。
- 浏览器验证覆盖桌面和窄屏欢迎页。互动教程在六种窗口尺寸检查八章布局、暂停、换章、弹窗、播完和重播。未做完整系统回归。
