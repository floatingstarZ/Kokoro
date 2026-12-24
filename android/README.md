# KoKoRo Android · 试用版

手机查看和指挥电脑上运行的 Agent。复用已有的对话、并排看、协作星图和 Goal 页面。支持 Android 10 及以上，电脑端支持 macOS 和 Linux 的本地 Web。一次配对一台手机。仅前台收发，没有后台推送。

## 需要什么

- 电脑保持唤醒并运行当前项目的 KoKoRo Web。不要公开 Web、终端或手机管理端口。
- 同一 Wi-Fi 或私网内，手机能访问电脑时，推荐 **App 内 SSH**。不用打开手机浏览器，不用开启 Mac 远程登录。跨网还可选择带可信证书的 WSS 入口或私有 MQTT 中继。
- 有锁屏密码时，配对信息用 Android Keystore 密钥加密保存，重新打开需要系统认证。无锁手机默认只在内存保留配对 30 分钟，主动断开、退出或进程被回收后需重配。
- **无锁手机的调试版有一个例外**。SSH 配对会加密保存在手机上，进程被回收后也会自动恢复。拿到手机的人可以直接打开 App，请只在可信测试机上使用。正式版和其他连接方式沿用原来的策略。所有方式切后台都会断开连接，未发送草稿不会保留。

手机走 5G 时，电脑的内网地址通常不可达。SSH 需要能到达电脑的网络路径。请先接入可互访的私网，或使用下文的 WSS / MQTT 方案。不要把桌面 Web 或设备管理页暴露到公网。

## 构建与启动

在源码根目录操作。构建验证使用 JDK 21、Gradle 9.5、Android SDK 36 和 Android Gradle Plugin 9.2.1。安装调试包时，仅连接一台已授权的 Android 测试机。

```sh
gradle -p android :app:assembleDebug :app:lintDebug
adb -d install -r android/app/build/outputs/apk/debug/app-debug.apk
python3 -m venv .venv
.venv/bin/python -m pip install '.[phone]'
```

### App 内 SSH 隧道

```text
Android 本地界面 → 内置 SSH 客户端 → 电脑的 KoKoRo 手机服务 → 本机项目
                              TCP 18782
```

先运行当前项目的 Web。手机和电脑接入同一个可互访的 Wi-Fi，再从项目根目录运行以下命令。示例使用 Mac 的 en0 网络接口，其他环境请替换成实际局域网 IP。

```sh
IP=$(ipconfig getifaddr en0)
.venv/bin/python -Bu -m kokoro.web.android --ssh "$IP" --bind "$IP"
```

1. 在电脑上打开命令打印的本机管理链接，点击「配对手机」。手机用 KoKoRo App 扫码，自动识别 SSH。调试包也可在上述命令末尾加 `--usb`，首次通过已授权的 USB 导入，之后拔线即可。已有绑定时直接启动原命令，省略 `--usb`。
2. 首次连接只读。在手机上按系统返回键，设备管理标题显示「SSH 隧道」。授权、暂停和解除见下方「扫码和权限」。
3. 电脑重启后先启动项目 Web，再运行同一命令。主机密钥和设备授权保存在本机，二维码的两分钟有效期只影响首次握手。地址、端口或主机密钥要更换时，先在原管理页解除，再在手机上忘记配对并重新配对。常用电脑建议在路由器上固定地址。
4. 连不上时，先确认手机可访问该 IP、Wi-Fi 未开启客户端隔离、电脑防火墙允许所选端口。不要在未知主机密钥提示下盲目重配。临时测试可加 `--temporary`，退出后配对和临时主机密钥一并失效。

`--ssh` 指定写入配对码的主机名或 IP。`--bind` 指定实际监听的 IP，默认只接受本机回环连接。`--port` 默认 18782。SSH 只接受 KoKoRo 自己生成的随机通道凭据，App 用配对时的主机公钥确认电脑身份。每条 SSH 连接只允许一条专用通道。电脑直接处理加密手机消息，不开启系统登录、终端或通用 TCP 转发。手机仍按原协议验证设备、检查权限，断线不会自动重发写操作。

### Wi-Fi 与蜂窝网络自动切换

如果希望在家和出门时都用同一个配对，可在 SSH 启动命令后加 `--fallback` 指定备用 MQTT 配置。配置文件格式见下方「已有私有 MQTT 中继」。已有单路径配对需要先解除，再按新配置配对一次。

```sh
IP=$(ipconfig getifaddr en0)
.venv/bin/python -Bu -m kokoro.web.android --ssh "$IP" --bind "$IP" --fallback ~/.config/kokoro/mobile.json
```

- Wi-Fi 下优先尝试 SSH，握手不通时换用中继。在蜂窝网络上优先走中继，避免等待不可达的内网地址。在 App 内按系统返回键可查看当前路径。
- 前台网络变化时，App 在没有待处理请求的情况下，随下一次请求重新选路。握手丢失可以重试，消息发送和 Goal 操作不会自动重发。如果写入时掉线，先到电脑端核对记录。
- 路径共用一份设备授权和请求去重记录。电脑端暂停或撤销会同时影响两条路径。中继主题与 SSH 凭据分开，主机私钥不会传给手机。项目 Web 更换端口后，手机服务会在下一次调用前重新发现它。
- 仅做非敏感试验时可将配置文件路径替换为 `trial`，显式使用 [EMQX 公共测试中继](https://www.emqx.com/en/mqtt/public-mqtt5-broker)。手机请求和回复仍使用独立方向的密钥加密，公共订阅者能获得密文，中继可见 IP、时间和流量。此入口没有长期可用性保证。与单独的 `--trial` 不同，`--ssh … --fallback trial` 默认保留设备配对。需要退出即失效时加 `--temporary`。
- Mac 需要保持唤醒，项目 Web 和手机服务需要运行。自动选路不负责唤醒电脑，也无法保证网络或中继故障时持续在线。

### 方式一 · KoKoRo 直连

```text
手机 App ── WSS /link ──▶ HTTPS 入口 ──▶ 电脑 127.0.0.1:18781 ──▶ 本机 KoKoRo
   │                                      │
   └──── 扫码获取设备通道及双向加密密钥 ────────┘
```

电脑端和 App 直接收发二进制密文。配对码含随机通道，App 在握手时提交通道凭证。入口能看到凭证、时间和流量大小，无法仅凭通道凭证发出有效指令。消息密钥保留在已配对的两端。请关闭入口对请求头的记录。

1. 将入口的 `/link` 路径指向 `http://127.0.0.1:18781`，保留路径和 WebSocket 升级头。只转发手机服务端口。不要转发桌面 Web、管理页或终端。
2. 将示例域名换成自己的地址，运行下面的命令。若 18781 已占用，加 `--port` 并同步修改入口。
3. 跳到[扫码和权限](#扫码和权限)。保持地址、项目和设备配对不变，重启服务后可以恢复。临时测试可加 `--temporary`。

```sh
.venv/bin/python -Bu -m kokoro.web.android --direct wss://phone.example.org/link
```

**短暂断线时**，已配对的 App 在前台收到断线通知，或等待状态超过 5 秒无响应，会在只有这一笔状态查询时重连、验证设备并补读一次。补读最多再等 15 秒。发送消息和控制 Goal 不会自动重发。若发送后没有收到回执，先查看会话记录，避免重复提交。

<details>
<summary>没有公网服务器时，使用 srv.us 固定入口</summary>

[srv.us](https://docs.srv.us/) 用 SSH 公钥和转发编号确定地址。它是第三方单实例服务，能看到通道凭证和连接元数据，服务中断期间手机无法访问。使用前先确认本机 18781 端口空闲，仅供 KoKoRo 手机服务使用。

首次使用时，为手机入口单独创建密钥。若已创建，跳过这一步。保留私钥，不要提交到仓库。

```sh
mkdir -p "$HOME/.ssh"
ssh-keygen -t ed25519 -f "$HOME/.ssh/kokoro-phone"
```

在单独的终端中运行下列命令。首次连接先核实主机身份。记下输出的 HTTPS 域名，在上面的 `--direct` 命令中替换 `phone.example.org`，保留 `wss://` 和 `/link`。

```sh
ssh -T -i "$HOME/.ssh/kokoro-phone" -o IdentitiesOnly=yes \
  -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
  -R 1:127.0.0.1:18781 nomatch@srv.us
```

SSH 退出后入口会离线。重新运行同一条命令并核对域名，原配对仍有效时无需重新扫码。需要自动拉起隧道时，可按[服务方的常驻配置](https://docs.srv.us/#staying-up)管理 SSH 进程。停用时先关闭隧道，再停止手机服务，避免端口被其他程序复用。

</details>

<details>
<summary>已有公网服务器时，如何固定入口</summary>

在公网服务器配置带证书的 HTTPS 反向代理。以下示例使用 [Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)，域名需指向这台服务器。

```caddyfile
phone.example.org {
    handle /link {
        reverse_proxy 127.0.0.1:18781
    }
    handle {
        respond 404
    }
}
```

如果 KoKoRo 在内网电脑上，可从这台电脑建立 [SSH 反向转发](https://man.openbsd.org/ssh.1)。先核验服务器身份，确保服务器不会把远端监听扩展到所有网卡。让 SSH 和手机服务同时保持运行。

```sh
ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  -R 127.0.0.1:18781:127.0.0.1:18781 user@phone.example.org
```

在服务器核对 18781 只绑定回环地址。SSH 断线后需要恢复转发。若 KoKoRo 和 Caddy 在同一台服务器，省略 SSH。

</details>

### 方式二 · 已有私有 MQTT 中继

使用支持 WSS 的 MQTT 3.1.1 服务，路径为 `/mqtt`。为本项目单建账号，禁止匿名访问，限制到 `kokoro/+/in` 和 `kokoro/+/out` 的订阅与发布。在仓库外新建仅本人可读的 JSON 文件，替换以下占位符。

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

### 扫码和权限

1. 在电脑浏览器打开命令打印的「手机管理」本地链接。它具有管理权限，不要转发或录屏。关闭页面后可用终端里的原链接重新打开。
2. 点击「配对」，在手机 App 中点「扫码连接」。请在 120 秒内完成首次握手。二维码含连接凭据和加密密钥，只能给自己的设备扫描，不能截图分享。
3. 首次连接为只读。核对设备后再允许发送消息和控制 Goal。放开写入意味着手机可以向有本机执行权限的 Agent 下达指令。该权限覆盖本项目多个会话。
4. 暂停访问会拒绝新请求，恢复后手机可继续连接。解除配对后原设备无法再访问，已发送的任务仍可能继续。离线手机已显示的数据无法远程抹除。丢失设备或泄露配对码时，请解除配对并轮换中继口令。
5. Ctrl+C 停止电脑端进程。固定中继默认保留本机配对和权限记录，重启同一项目的连接进程即可恢复。更换入口前请先解除原绑定。临时中继建议加 `--temporary`，8 小时或进程退出即失效，隧道本身可能更早到期。

仅调试包支持启动时加 `--usb` 由 adb 向应用私有目录导入一次性配对文件。此操作会重新启动手机 App。安装正式包应由维护者签名并使用扫码配对。调试包仅供可信设备与电脑联调。请勿在真实项目启用 `--trial`，它使用公共测试中继，仅用于合成数据。

### 真机调试

调试包在扫码页和已连接时按系统返回键打开的「设备管理」中提供「调试模式」。默认关闭。切换开关不需要重新配对，重启 App 后恢复关闭。正式包不含调试面板。

开启后，页面顶部和 Android 日志显示系统当前默认网络、连接阶段、最近请求耗时与重连次数。网络表示采样时的默认路由，切网后已有连接可能仍走原路。耗时从创建请求到收到答复，首次请求可能包含连接和配对时间。重连次数按当前前台会话的重试次数计，首次连接为 0，重新进入对话后重新计数。

```sh
adb -d logcat --pid="$(adb -d shell pidof -s io.kokoro.mobile | tr -d '\r')" -s KoKoRoLink:D
```

手机上关闭调试模式后停止新增诊断日志。已写入的记录会留在系统日志缓冲区，直到系统轮换。该标签不记录服务器地址、密钥、会话名或消息正文。调试时仍需保护屏幕上的对话内容。

## 信任边界与验证

APK 内置界面，WebView 仅允许加载指定本地资源。原生层负责通信，双向消息使用独立的 AES-GCM 密钥，在进入中继前完成加密。中继能观察连接、主题、时间和流量大小。若使用第三方隧道终止 TLS，运营方也可能看到中继口令。电脑持久化记录包含本机密钥，按系统用户隔离，不进入项目仓库。手机无终端、删除或审批入口。尚未经过独立安全审计。

```sh
.venv/bin/python -B tests/phone_link.py
.venv/bin/python -B tests/android_link.py
.venv/bin/python -B tests/direct_link.py
.venv/bin/python -B tests/ssh_link.py
```

电脑端管理页测试随 [完整回归](../docs/verification.md) 运行。真机复测先移除 USB 转发。同网 SSH 保持 Wi-Fi 连接，跨网测试另关 Wi-Fi 验证蜂窝网络。先核对只读，再开启写权限，向隔离会话发一条有唯一标记的消息并检查仅执行一次。随后依次验证暂停、恢复、切后台、重新打开与撤销。检查 Web 和管理页仅监听本机，SSH 仅监听指定接口，测试后清理测试配对。
