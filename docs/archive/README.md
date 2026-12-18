# 早期设计、交接与研究

这里保存 KoKoRo 早期的技术取舍和当时的试验结果。当前操作见[项目首页](../../README.md)，源码入口见[维护说明](../maintenance.md)，各版本记录见[版本索引](../README.md)。

## 从原型查实现

- [001 至 005r 架构图](architecture.html)可配合[实验索引](../../exps/README.md)阅读。点选图中组件可查看职责和源码路径。
- [早期开发交接](HANDOFF.md)原在仓库根目录，记录迁移过程和当时的待办。后续阶段见 [0.2.1-nightly 交接](../../nightly/HANDOFF.md)。
- [基础设施迁移](HAI_INFRA_MIGRATION.md)和 [app-server 会话控制](SESSION_CONTROL.md)对应 [infra 原型](../../src/kokoro/infra/)。
- [Supervisor 与 Worker 方案](IMPLEMENTATION_PLAN_CN_supervisor.html)保留早期原型的设计、图示和结果。原项目的脚本、原始请求和本机运行记录未随本仓库分发，正文保留其文件名供追溯。

## 查研究来源

从[长期目标](../goal/Kokoro.md)可回到主动介入问题。下列材料按调研当时的版本和数据阅读。

| 材料 | 阅读入口 |
| --- | --- |
| 研究综述与实验设计 | [Markdown](review.md) · [HTML](review.html) |
| 补充论文与基准 | [Markdown](source-atlas.md) · [HTML](source-atlas.html) |
| 工程实现对照 | [工程实践](engineering-practices.md) · [上游仓库与核对版本](../../repos/README.md) |

论文表保留公开来源，第三方源码按清单中的提交查找。论文 PDF 和本地克隆未纳入仓库。

## 旧路径与离线阅读

除根目录的 `HANDOFF.md` 外，本目录中的资料原在 `docs/` 下，文件名保持不变。早期实验从 `exps/001_*` 移至 `exps/archive/001_*`。历史命令中的示例路径需要按本机环境替换。

在本地浏览器中直接打开 HTML。复制页面时请保留同目录的 [Mermaid 脚本](mermaid.bundle.js)和[样式表](styles.css)。两份研究页面的 [Pandoc 模板](template.html)也保留在这里。
