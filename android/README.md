# KoKoRo Android · 试用版

手机查看和指挥电脑上运行的 Agent。复用已有的对话、并排看、协作星图和 Goal 页面。支持 Android 10 及以上，电脑端支持 macOS 和 Linux 的本地 Web。一次配对一台手机。仅前台收发，没有后台推送。

## 需要什么

- 电脑保持唤醒并运行当前项目的 KoKoRo Web。不要公开 Web、终端或手机管理端口。
- 手机和电脑都能到达的私有 MQTT 3.1.1 中继，支持 WSS 和 `/mqtt` 路径，使用受信任的 TLS 证书。为本项目单建账号，禁止匿名访问，限制到 `kokoro/+/in` 和 `kokoro/+/out` 的订阅与发布。不要复用管理员账号。
- 手机开启锁屏密码后，连接配置使用 Android Keystore 中的密钥加密保存。重新打开需要系统认证。无锁手机只在内存中保留本次配对，退到后台超过 5 分钟、主动断开或系统回收后需重新配对。离开前请发出或另存草稿。

手机走 5G 时，不能直接访问电脑的回环地址。固定入口可以用托管私有中继，也可将支持 WebSocket 的 [Mosquitto](https://mosquitto.org/man/mosquitto-conf-5.html) 留在电脑回环地址，用 [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) 在自己的设备网络内提供 HTTPS 入口。后者需要两端加入同一私有网络。只转发专用中继，保留账号验证。此组网方案尚未实测。短期隧道更换地址后需重新配对。

## 构建与启动

在源码根目录操作。构建验证使用 JDK 21、Gradle 9.5、Android SDK 36 和 Android Gradle Plugin 9.2.1。安装调试包时，仅连接一台已授权的 Android 测试机。

```sh
gradle -p android :app:assembleDebug :app:lintDebug
adb -d install -r android/app/build/outputs/apk/debug/app-debug.apk
python3 -m venv .venv
.venv/bin/python -m pip install '.[phone]'
```

在仓库外新建仅本人可读的 JSON 文件。把占位符替换为该项目的中继配置。

```json
{
  "endpoint": "wss://relay.example.org/mqtt",
  "user": "project-device",
  "password": "replace-with-dedicated-relay-password"
}
```

当中继本身运行在这台电脑的回环地址时，可额外添加数字字段 `loopback_port`，填写本机 MQTT WebSocket 监听端口。此时电脑只通过本机回环访问中继，手机仍使用 WSS。远程中继请省略该字段。

```sh
chmod 600 "$HOME/kokoro-relay.json"
.venv/bin/python -Bu -m kokoro.web.android --relay "$HOME/kokoro-relay.json"
```

1. 在电脑浏览器打开命令打印的「手机管理」本地链接。它具有管理权限，不要转发或录屏。关闭页面后可用终端里的原链接重新打开。
2. 点击「配对」，在手机 App 中点「扫码连接」。请在 120 秒内完成首次握手。二维码含连接凭据和加密密钥，只能给自己的设备扫描，不能截图分享。
3. 首次连接为只读。核对设备后再允许发送消息和控制 Goal。放开写入意味着手机可以向有本机执行权限的 Agent 下达指令。该权限覆盖本项目多个会话。
4. 暂停访问会拒绝新请求，恢复后手机可继续连接。解除配对后原设备无法再访问，已发送的任务仍可能继续。离线手机已显示的数据无法远程抹除。丢失设备或泄露配对码时，请解除配对并轮换中继口令。
5. Ctrl+C 停止电脑端进程。固定中继默认保留本机配对和权限记录，重启同一项目的连接进程即可恢复。更换入口前请先解除原绑定。临时中继建议加 `--temporary`，8 小时或进程退出即失效，隧道本身可能更早到期。

仅调试包支持启动时加 `--usb` 由 adb 向应用私有目录导入一次性配对文件。此操作会重新启动手机 App。安装正式包应由维护者签名并使用扫码配对。调试包仅供可信设备与电脑联调。请勿在真实项目启用 `--trial`，它使用公共测试中继，仅用于合成数据。

## 信任边界与验证

APK 内置界面，WebView 仅允许加载指定本地资源。原生层负责通信，双向消息使用独立的 AES-GCM 密钥，在进入中继前完成加密。中继能观察连接、主题、时间和流量大小。若使用第三方隧道终止 TLS，运营方也可能看到中继口令。电脑持久化记录包含本机密钥，按系统用户隔离，不进入项目仓库。手机无终端、删除或审批入口。尚未经过独立安全审计。

```sh
.venv/bin/python -B tests/phone_link.py
.venv/bin/python -B tests/android_link.py
```

电脑端管理页测试随 [完整回归](../docs/verification.md) 运行。真机复测时请关闭 Wi-Fi、移除 USB 转发后再验证。先核对只读，再开启写权限，向隔离会话发一条有唯一标记的消息并检查仅执行一次。随后依次验证暂停、恢复、切后台、重新打开与撤销。检查电脑端口仅监听本机，测试后清理测试配对。
