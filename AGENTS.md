# KoKoRo 开发约定

- main 是稳定分支。每个版本从 main 创建一个 version/vX.Y.Z 分支，同版持续使用该分支，按功能提交并验证，版本稳定后通过公开仓库 [floatingstarZ/Kokoro](https://github.com/floatingstarZ/Kokoro) 的 Pull Request 合入 main。Web 优先，Linux 共用源码，在阶段检查点和合入前同步验证。实验检查点使用带说明的 ckpt/<名称> 标签，正式发布使用 vX.Y.Z。
- 版本文档采用追加方式。新版本建立 docs/vX.Y.Z/，在 docs/README.md 末尾追加索引。同版进展和更正追加在原文之后，保留历史记录。
- 只提交源码、配置模板和脱敏验证记录。会话、凭据、数据库、录制、工作产物和旧快照保留在本机。

## 给用户安装 KoKoRo

用户发来仓库链接并希望安装、启动或首次体验时，先阅读 [INSTALL.md](INSTALL.md)。与用户确认源码和工作目录，使用项目内虚拟环境和带 `--tutorial` 的首次启动命令。保留已有工作区。只向用户本人交付完整本机地址，不代发测试消息。
