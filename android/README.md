# KoKoRo Android · 试用版

手机查看和指挥电脑上运行的 Agent。复用已有的对话、并排看、协作星图和 Goal 页面。支持 Android 10 及以上，电脑端支持 macOS 和 Linux 的本地 Web。一个项目同时授权一台手机。仅前台收发，没有后台推送。

## 手机在外用 5G

### 扫码连接电脑

手机装好当前版本的 [Android App](#构建与启动) 后，首次配对无需 USB、VPN、同一 Wi-Fi 或额外注册。先启动项目 Web，再在电脑源码根目录的虚拟环境里运行以下命令。把 `-C .` 中的点替换成运行 Web 的工作目录。

```sh
python -m pip install '.[phone-iroh]'
kokoro-phone --iroh -C .
```

1. 在电脑上打开终端打印的本机「手机管理」链接，点「生成配对码」。不要转发管理链接、二维码或截图。拿到有效码的人可以抢先配对并查看会话。
2. 手机打开 KoKoRo，点「扫码连接电脑」，允许使用相机，对准电脑上的二维码。App 在本机识别，不用输入用户名和密码。
3. 电脑显示已登录后，核对手机名称。配对后默认允许发送消息和修改 Goal。若只需阅读，可在电脑关闭「允许发送消息和修改 Goal」。设备不对请立即点「解除设备」。
4. 手机按返回键可查看上次请求走「iroh 直连」还是「iroh 中继」。电脑必须保持唤醒并运行项目 Web 和手机服务。重启手机服务时沿用同一工作目录和 `--iroh`，保留电脑的 `iroh.key` 和 `devices.sqlite`。

**扫码失败时**　配对码 2 分钟有效，只能用一次。取消、重新生成、重置账号或重启手机服务都会使旧码失效。切到其他标签页只会隐藏配对码，需要时点「取消配对码」或重新生成。若电脑已绑定而手机没收到结果，先在电脑解除设备，再生成新码。电脑同一工作区只能绑定一台手机，已登录和暂停时不显示配对码。

**再次打开时**　已保存设备授权的手机可直接恢复。无锁屏的普通版本只在内存短暂保留授权。需要重登时，在电脑管理页生成账号，用原安装登录即可。手机主动退出、清除数据或更换手机后，若要重扫，先在电脑解除原设备。解除也会废止旧账号。

[iroh](https://docs.iroh.computer/concepts/nat-traversal) 尝试直连，必要时转发加密数据。外部服务能看到网络地址和通信时间等元数据。5G 下可能一直走中继。命令行服务不自带开机启动，也不能唤醒休眠电脑。

### 备用方式与旧版升级

- 无法使用相机时，可在首次启动时运行 `kokoro-phone --iroh --adb -C .`，用 USB 给已授权调试的手机写入电脑公开地址和中继提示，随后使用下方的账号登录。普通启动无需 `--adb`。
- 未配置电脑地址又无法扫码时，可另装 `.[phone]` 后显式选择 `--iroh --login-via-trial`。公共 MQTT 测试服务会参与首次登录，正常会话仍走 iroh。
- 已有 SSH 配对可参考[复用 SSH 授权](#018-自用版与已有-ssh-手机)。其他方式切换前，先在原管理页解除设备，停掉旧手机服务，并在手机退出原账号，再按上文配对。

## 用户名和密码登录

1. 电脑先启动项目 Web 和下方的手机服务，打开终端打印的本机「手机管理」链接。
2. 点「生成登录账号」，在 App 输入用户名和密码。密码只在生成时显示，请保存到密码管理器。登录完成后，手机用本机密钥保存设备凭据，下次打开会自动连接。
3. 新设备首次登录后，可在「对话」底部输入消息，点右侧箭头发送。电脑端可关闭「允许发送消息和修改 Goal」，切换为只读。已授权的旧版手机可直接覆盖升级，原有读写权限不变。升级后可在管理页为原手机生成登录账号。
4. 「暂停访问」可恢复。「解除设备」同时废止账号和设备凭据。更换手机、清除应用数据或丢失已绑定账号的密码时，在电脑解除设备后重新生成账号。尚未绑定时可直接重置账号。手机「退出账号」删除本机保存的连接信息和离线消息，电脑上的记录保留。

## 离线看消息

Android 版本码 6 和新版电脑端手机服务配合使用。已配对的手机覆盖升级即可。首次连接请让 App 留在前台，先显示最近的对话，再自动补齐各个可见会话的历史。会使用当前网络，包括移动数据。中途退出，下次连接会继续补。

没网时，手机可以打开已保存的会话，点「查看更早消息」向前翻。顶部显示上次同步时间，点「重连」可以立即再试。离线时不能发消息、改 Goal 或查看实时状态。没有同步过的内容需要等下次连上电脑。

消息和会话列表加密保存在 App 内，不进系统备份。请为手机设置锁屏密码。手机下一次收到会话列表时，会清理已从列表移除的会话。电脑暂停访问后，手机收到暂停通知才会锁住缓存。电脑解除配对会阻止新连接，无法保证远程擦除已经离线的副本。交出手机前请在手机上「退出账号」。

登录仅需用户名、密码。电脑端可用 `--username` 指定 4–32 位小写字母、数字、下划线或短横线组成的用户名。初次创建时，命令行在交互终端显示一次随机生成的 24 位密码。已有账号不会因重启重新生成。请勿把终端输出或管理页链接分享给别人。

## 需要什么

- 电脑保持唤醒并运行当前项目的 KoKoRo Web。不要公开 Web、终端或手机管理端口。
- 同一 Wi-Fi 或私网内，手机能访问电脑时，推荐 **App 内 SSH**。不用打开手机浏览器，不用开启 Mac 远程登录。跨网还可选择带可信证书的 WSS 入口或私有 MQTT 中继。
- 有锁屏密码时，授权信息用 Android Keystore 密钥加密保存，重新打开需要系统认证。无锁手机默认只在内存保留授权 30 分钟，主动断开、退出或进程被回收后需重新登录。
- **无锁手机的调试版有一个例外**。SSH 授权会加密保存在手机上，进程被回收后也会自动恢复。拿到手机的人可以直接打开 App，请只在可信测试机上使用。正式版和其他连接方式沿用原来的策略。所有方式切后台都会断开连接，未发送草稿不会保留。

如果不采用 iroh，手机走 5G 时，电脑的内网地址通常不可达。SSH 需要能到达电脑的网络路径。请先接入可互访的私网，或使用下文的 WSS / MQTT 方案。不要把桌面 Web 或设备管理页暴露到公网。

## 构建与启动

在源码根目录操作。选择 `.[phone-iroh]` 用于扫码，选择 `.[phone]` 用于旧协议，两者均会安装 `kokoro-phone` 命令，可代替 `python -m kokoro.web.android`。构建验证使用 JDK 21、Gradle 9.5、Android SDK 36 和 Android Gradle Plugin 9.2.1。安装调试包时，仅连接一台已授权的 Android 测试机。

```sh
gradle -p android :app:assembleDebug :app:lintDebug
adb -d install -r android/app/build/outputs/apk/debug/app-debug.apk
python3 -m venv .venv
.venv/bin/python -m pip install '.[phone,phone-iroh]'
```

### App 内 SSH 隧道

```text
Android 本地界面 → 内置 SSH 客户端 → 电脑的 KoKoRo 手机服务 → 本机项目
                              TCP 18782
```

先运行当前项目的 Web。手机和电脑接入同一个可互访的 Wi-Fi，再从项目根目录运行以下命令。示例使用 Mac 的 en0 网络接口，其他环境请替换成实际局域网 IP。

```sh
IP=$(ipconfig getifaddr en0)
.venv/bin/python -Bu -m kokoro.web.android --ssh "$IP" --bind "$IP" --login-via-trial
```

手机登录时需要访问 [EMQX 公共测试中继](https://www.emqx.com/zh/mqtt/public-mqtt5-broker)。`--login-via-trial` 显式启用这条登录通道。它转发加密的登录请求与设备配置，能看到时间、IP、流量和主题。登录成功后，已保存的设备无需再走账号验证，后续数据按选定的 SSH、WSS 或 MQTT 路径传输。已有设备可省略该选项。网络不允许访问公共中继时，新手机目前无法完成首次登录。

`--ssh` 是手机可达的主机名或 IP，`--bind` 指定监听 IP，默认只监听本机回环，端口默认 18782。App 校验已保存的 SSH 主机公钥。每条 SSH 连接只允许一条专用通道，不开启终端、系统登录或通用 TCP 转发。常用电脑建议在路由器固定地址，更换地址或主机密钥前请解除旧设备。

### Wi-Fi 与蜂窝网络自动切换

如果希望在家和出门时都用同一个账号，可在 SSH 启动命令后加 `--fallback` 指定备用 MQTT 配置。配置文件格式见下方「已有私有 MQTT 中继」。已有单路径设备需要先解除，再按新配置登录一次。

```sh
IP=$(ipconfig getifaddr en0)
.venv/bin/python -Bu -m kokoro.web.android --ssh "$IP" --bind "$IP" --fallback ~/.config/kokoro/mobile.json --login-via-trial
```

- Wi-Fi 下优先尝试 SSH，握手不通时换用中继。在蜂窝网络上优先走中继，避免等待不可达的内网地址。在 App 内按系统返回键可查看当前路径。
- 前台网络变化时，App 在没有待处理请求的情况下，随下一次请求重新选路。握手丢失可以重试，消息发送和 Goal 操作不会自动重发。如果写入时掉线，先到电脑端核对记录。
- 路径共用一份设备授权和请求去重记录。电脑端暂停或撤销会同时影响两条路径。中继主题与 SSH 凭据分开，主机私钥不会传给手机。项目 Web 更换端口后，手机服务会在下一次调用前重新发现它。
- 仅做非敏感试验时可将配置文件路径替换为 `trial`，显式使用 [EMQX 公共测试中继](https://www.emqx.com/en/mqtt/public-mqtt5-broker)。手机请求和回复仍使用独立方向的密钥加密，公共订阅者能获得密文，中继可见 IP、时间和流量。此入口没有长期可用性保证。与单独的 `--trial` 不同，`--ssh … --fallback trial` 自动开启登录通道并保留设备授权。需要退出即失效时加 `--temporary`。
- Mac 需要保持唤醒，项目 Web 和手机服务需要运行。自动选路不负责唤醒电脑，也无法保证网络或中继故障时持续在线。

### 方式一 · KoKoRo 直连

```text
手机 App ── WSS /link ──▶ HTTPS 入口 ──▶ 电脑 127.0.0.1:18781 ──▶ 本机 KoKoRo
   │                                      │
   └──── 登录获取设备通道及双向加密密钥 ────────┘
```

电脑端和 App 直接收发二进制密文。设备配置含随机通道，App 在握手时提交通道凭证。入口能看到凭证、时间和流量大小，无法仅凭通道凭证发出有效指令。消息密钥保留在已授权的两端。请关闭入口对请求头的记录。

1. 将入口的 `/link` 路径指向 `http://127.0.0.1:18781`，保留路径和 WebSocket 升级头。只转发手机服务端口。不要转发桌面 Web、管理页或终端。
2. 将示例域名换成自己的地址，运行下面的命令。若 18781 已占用，加 `--port` 并同步修改入口。
3. 回到[第一次登录](#第一次登录)。保持地址、项目和设备授权不变，重启服务后可以恢复。临时测试可加 `--temporary`。

```sh
.venv/bin/python -Bu -m kokoro.web.android --direct wss://phone.example.org/link --login-via-trial
```

**短暂断线时**，已授权的 App 在前台收到断线通知，或等待状态超过 5 秒无响应，会在只有这一笔状态查询时重连、验证设备并补读一次。补读最多再等 15 秒。发送消息和控制 Goal 不会自动重发。若发送后没有收到回执，先查看会话记录，避免重复提交。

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

SSH 退出后入口会离线。重新运行同一条命令并核对域名，原授权仍有效时无需重新登录。需要自动拉起隧道时，可按[服务方的常驻配置](https://docs.srv.us/#staying-up)管理 SSH 进程。停用时先关闭隧道，再停止手机服务，避免端口被其他程序复用。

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
.venv/bin/python -Bu -m kokoro.web.android --relay "$HOME/kokoro-relay.json" --login-via-trial
```

### 账号与权限

- 登录密码由电脑使用 18 字节安全随机数生成。两端以用户名和协议标识为盐，用 PBKDF2-HMAC-SHA256（60 万轮）派生双向登录密钥，通过 AES-GCM 验证登录请求并加密返回独立的设备配置。密码不会交给 MQTT 服务。不要把随机密码替换为短口令。
- 电脑本地 `devices.sqlite` 的 `account` 表保留用户名和派生密钥，`device` 表保留设备授权和通信密钥。派生密钥具有认证能力，数据库与备份均需保密。手机用 Android Keystore 保护保存的配置。每次启动时重新执行设备握手。
- 写权限覆盖本项目多个会话，可向有本机执行权限的 Agent 下达指令。撤销授权无法终止已提交的任务，也不能远程抹除手机已显示的内容。
- 电脑重启后启动项目 Web 和相同参数的手机服务。加 `--temporary` 或单独使用 `--trial` 时，账号和设备凭据仅存内存，8 小时后或停止服务时失效。公共中继仅用于非敏感测试。

### 真机调试

调试包在登录页和已连接时按系统返回键打开的「设备管理」中提供「调试模式」。默认关闭。切换开关不需要重新登录，重启 App 后恢复关闭。正式包不含调试面板。

开启后，页面顶部和 Android 日志显示系统当前默认网络、连接阶段、最近请求耗时与重连次数。网络表示采样时的默认路由，切网后已有连接可能仍走原路。耗时从创建请求到收到答复，首次请求可能包含连接和授权时间。重连次数按当前前台会话的重试次数计，首次连接为 0，重新进入对话后重新计数。

```sh
adb -d logcat --pid="$(adb -d shell pidof -s io.kokoro.mobile | tr -d '\r')" -s KoKoRoLink:D
```

手机上关闭调试模式后停止新增诊断日志。已写入的记录会留在系统日志缓冲区，直到系统轮换。该标签不记录服务器地址、密钥、会话名或消息正文。调试时仍需保护屏幕上的对话内容。

## 信任边界与验证

电脑使用 [Segno](https://github.com/heuer/segno) 在内存编码二维码，管理页在本地画布显示。Android 使用 [ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) 和 [ZXing](https://github.com/zxing/zxing) 离线识别。二维码携带电脑公开地址、中继提示和一次性登录凭据，不包含长期设备密钥。配对成功后电脑保存设备授权，扫码不会创建长期密码账号。相机只在点扫码时申请，离开扫码页即关闭。

APK 内置界面，WebView 仅允许加载指定本地资源。原生层负责通信，双向消息使用独立的 AES-GCM 密钥，在进入中继前完成加密。中继能观察连接、主题、时间和流量大小。若使用第三方隧道终止 TLS，运营方也可能看到中继口令。电脑持久化记录包含本机密钥，按系统用户隔离，不进入项目仓库。手机无终端、删除或审批入口。尚未经过独立安全审计。

```sh
.venv/bin/python -B tests/iroh_link.py
.venv/bin/python -B tests/phone_link.py
.venv/bin/python -B tests/android_link.py
.venv/bin/python -B tests/direct_link.py
.venv/bin/python -B tests/ssh_link.py
```

电脑端管理页测试随 [完整回归](../docs/verification.md) 运行。真机复测先移除 USB 转发。同网 SSH 保持 Wi-Fi 连接，跨网测试另关 Wi-Fi 验证蜂窝网络。用新配对向隔离会话发一条有唯一标记的消息并检查仅执行一次。切换为只读，重连后检查仍不能发送，再恢复写权限。随后依次验证暂停、恢复、切后台、重新打开与撤销。检查 Web 和管理页仅监听本机，SSH 仅监听指定接口，测试后清理测试授权。

## 0.18 自用版与已有 SSH 手机

`gradle -p android :app:assemblePersonal` 构建同包名自用版。它采用本机调试签名，便于原位更新同签名的旧安装，关闭调试功能。仅限本人使用。**不要分发 personal APK 或签名密钥。**

- 无锁屏时，personal 版用 Android Keystore 加密保存 iroh 和 SSH 的设备授权，切后台仍断开网络。重新打开时自动恢复，进程被回收也无需再次输入密码。它也识别旧调试版的无锁 SSH 授权。持有手机的人可以使用现有访问权限，丢机后应立即从电脑端解除设备。
- 有锁屏时仍执行系统身份验证。原先在锁屏下保存的授权不能靠移除锁屏来自动恢复。普通 release 版的无锁策略不变。
- 已有 SSH 配对可保留设备身份、暂停状态和读写权限。先停止原手机连接服务，在同一工作区用下列命令启动手机端服务。只在原手机和原电脑之间操作。

```sh
# 首次连接 USB，须能从当前进程的 PATH 找到 adb
kokoro-phone --iroh --reuse-ssh --adb -C .
# 以后启动，无需 USB
kokoro-phone --iroh --reuse-ssh -C .
```

首次配置会在原有公开地址之外附带随机通道名的 SHA-256 摘要。手机只在与本地配对匹配时切换路由。摘要本身不授予访问权限。重新打开手机 App 生效。电脑不改写原 SSH 配对，运行中只启用 iroh，不会自动降级到原 MQTT 测试中继。手机生效后如需回退，两端都要切换。可以在手机端退出账号清除配置，在电脑端以原 SSH 参数启动，解除原设备后重新配对。新配对默认允许发送消息和修改 Goal。
