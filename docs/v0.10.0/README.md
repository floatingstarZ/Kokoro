# v0.10.0 · 六版集成

从本地 `main` 的 `02c8e98` 建立 `version/v0.10.0`。按表中顺序逐个合并指定提交并保留双亲历史。本版仅在本地集成，未合入 main。

| 交付点 | 功能与入口 |
| --- | --- |
| [0.4.0](../v0.4.0/README.md) · `6d63a72` | 持久 Worker 与团队星图。TUI 在会话页按 / 搜索，连续输入后按 ↓ 和 Enter 可选第二项。原会话消失后即使出现同名结果也要重新选择。 |
| [0.5.0](../v0.5.0/README.md) · `3e97802` | 普通委派最多三层。用户直接轮次中可用 rework-start 授权 1–8 次派工，负责人依据回信继续或停止。 |
| [0.6.0](../v0.6.0/README.md) · `19a0ba9` | Web 会话记录中的「决策对齐试验」只用所选发言前的完整直接对话。先预览，再确认试答。 |
| [0.7.0](../v0.7.0/README.md) · `fa31294` | 从会话菜单打开 Fork 方案对照，将答复连同来源带回输入框，手动确认发送。 |
| [0.8.0](../v0.8.0/README.md) · `f6e89f6` | Web 协作星图选中 Agent 后展开「原生子代理」。只显示当前服务已收到、能确认归属的原生事件。 |
| [0.9.0](../v0.9.0/README.md) · `8977cc8` | TUI 在负责人上按 w。用 ← / → 跳转委托与回信，s / g 定位发送方或接收方。只有带双方 SID 的组内消息可见。 |

## 在本机进入集成版

用新终端从独立工作树启动。此工作树已有 nightly 虚拟环境，全新检出时先运行 `./nightly/setup.sh`。在同一终端执行以下命令。

```sh
cd "$HOME/kokoro-versions/v0.10.0"
export KOKORO_SPACES="$PWD/shared/state/v0.10.0/spaces"
./nightly.sh web open --port 0 -C "$PWD"
./nightly.sh tui -C "$PWD"
```

Web 使用系统分配的回环端口，按本次命令打印的完整地址进入，连接后页脚应为 **v0.10.0 · Web**。请保密该地址。TUI 与 Web 通过同一状态目录和工作目录找到同一服务。不要沿用旧标签页或全局启动命令。按 q 退出 TUI 后，若要关闭本次服务，在同一终端执行 `./nightly.sh web stop -C "$PWD"`。再次打开时保持相同的目录和环境变量。新 Space 不自动导入日常会话。

## 适用范围和验收

- 远端试答须有独立 API 授权，仅有 Codex 登录时会提示未配置试答密钥，仍可预览。其他入口可继续用。试答鉴权沿用 0.6.0。本次使用回环模拟模型核对截断、发送、揭晓和反馈，未调用远端试答。
- SSH 终端按 Esc 退出搜索后等到会话树恢复，再按 w。慢连接上过早按 w 可能把字符送入搜索框。旧消息缺少双方 SID 时不按同名会话猜测归属。重启后原生子代理事件不回放。
- 代码候选 `9ead429` 在 macOS ARM64 和 Debian 13 ARM64 分别通过 89 项隔离回归，含 Web 38、协作 15、返工 7、对齐 5、原生事件 9、观察台与 PTY 15。新增断言将三次返工派单及三条回信与团队观察台中的身份、顺序和结果逐一比对。
- macOS 另通过 16 项 Chromium 测试、20 项仓库单测和 63 项 nightly 测试。同页切换无密钥预览、Fork 草稿和星图后草稿仍在。另用临时 Space 做了一次真实模型冒烟，星图接口观察到原生子代理运行和完成。Linux 通过 SSH 实际操作 TUI，使用新建的合成委派与回信。未覆盖 Linux x86_64、Linux 图形浏览器或 VS Code Remote-SSH。

### 复验命令

从仓库根目录执行。需 Codex CLI、nightly 依赖、测试用 pyte、Node.js、Playwright 和 Chromium。每个脚本创建独立测试数据。

```sh
N=exps/002_agent_network
P="$PWD/nightly/.venv/bin/python"
for name in web peer rework alignment subagent compare; do
  "$P" -Bu "$N/${name}_checks.py" || exit 1
done
"$P" -Bu "$N/alignment_checks.py" test_browser
(cd "$N" && "$P" -Bm unittest -v team_checks tui_pty_checks)
node --test "$N/flow_checks.cjs" "$N/network_checks.cjs" "$N/subagent_checks.cjs"
```
