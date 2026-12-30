# KoKoRo · Android 0.18.0

首次连接请看[扫码上手](../../android/README.md#扫码连接电脑)。以下按开发时间保留试验记录，扫码功能见末节。

## 2026-12-30 · 安卓 iroh 试验通道

新增 [5G 连接入口](../../android/README.md#手机在外用-5g)。电脑使用 `kokoro-phone --iroh --adb` 初始化地址，之后使用 `--iroh`。手机保留用户名和密码登录，取消早期扫码原型及其相机依赖。ADB 只配置公开地址。设备授权、只读、暂停、撤销和消息编号沿用旧接口。登录密钥由密码派生，手机凭据沿用系统锁屏策略。手机端每次收到回包都根据 iroh 实际选中的路径更新设备管理标题。

真机验证使用独立包名和模拟会话，手机保持 5G。电脑和手机进程重启后，沿用原账号和设备授权登录，不重复配置地址。授权发送一次，电脑收到一条并回传测试响应。观察到中继，未在运营商网络下证实直连，未跑全天候测试或真实模型任务。验证不覆盖生产服务切换。

```sh
PYTHONPATH=src python -B tests/iroh_link.py
```

协议测试使用真实 QUIC 回环连接，关闭公共发现与中继。覆盖账号轮换、设备与密钥恢复、USB 设置内容、读写授权、暂停恢复及撤销。运行前安装 `.[phone-iroh]`。

### 2026-12-30 · Android 自用版与 5G 实机切换

增加 [personal 构建及已有 SSH 授权切换说明](../../android/README.md#018-自用版与已有-ssh-手机)。未设锁屏的自用手机可保留加密的 SSH 或 iroh 设备授权。正式版未放宽自动登录策略。个人版沿用本机调试签名，禁止将该包作为公开安装包发布。

实机原位更新后，在 Wi-Fi 关闭、默认网络为 5G、无 ADB 转发的情况下，原配对切换至 iroh。重启电脑端手机服务及冷启动 Android App 后，电脑端收到已授权的访问，手机显示已有会话。设备管理显示 iroh 中继。未在真实会话发测试消息，未验证长期在线、运营商直连或跨日切网。最初从后台服务初始化时其 PATH 找不到 adb，补充 SDK platform-tools 后完成单次设置，正常运行无需 adb。

macOS 和 Ubuntu 24.04 ARM64 分别执行以下 28 项用例，均通过。新增用例验证显式复用、权限保持、去除旧路由参数和原配对恢复。macOS 快速检查 30 套 310 项通过。personal 和 release 构建通过，personal lint 0 错误、10 警告。

```sh
for suite in iroh_link android_link phone_link ssh_link; do
    PYTHONPATH=src python -B "tests/$suite.py" || exit 1
done
gradle -p android :app:assemblePersonal :app:assembleRelease :app:lintPersonal
```

### 2026-12-30 · 手机扫码配对

[扫码上手](../../android/README.md#扫码连接电脑) · Android 版本码 5。电脑使用 `kokoro-phone --iroh -C .`。打开本机手机管理页，按需生成配对码。手机识别后使用现有的加密登录协议。有效期两分钟，首次配对只读。电脑端每次只保留一个有效码，取消、换码、生成密码账号、完成配对或服务重启均使旧码失效。每个工作区只绑定一台手机。已绑定时不会显示配对码。

本轮实机覆盖安装后，再经授权解除旧配对并清除应用数据，使用手机相机重新扫码。Wi-Fi 关闭，5G 网络，无 USB 端口转发。电脑从未绑定切换到只读且收到已认证请求，旧码失效。没有代用户开启写权限，也未通过真实会话发送测试指令。

隔离验证覆盖两个客户端竞争同一码、过期、暂停、重启、撤销和原密码登录。另用 Chromium 在浅色和窄屏深色下渲染真实配对码，经 ZXing 和 Android 客户端的 Kotlin 解析器读取，在回环 QUIC 下完成配对、验证只读并解除。未测长期在线或不同厂商摄像头适配情况。

### 2026-12-30 · 手机离线记录

[Android 离线使用](../../android/README.md#离线看消息) · 版本码 6。沿用已配对的只读设备权限。电脑的手机服务通过现有 Web 历史接口分页，只投影会话列表和消息展示所需字段。手机先读取本地记录，连接后更新最近一页。每个可见会话先取近页，随后轮流补齐缺口。切到后台仍会关闭连接，下次打开继续同步。仅 Android App 使用持久缓存，浏览器不保存对话副本。

按会话和记录标识更新同一条回复，保留重复发送的相同文本。分叉的继承记录按距继承末尾的距离编号。同轮追加输入与主消息一起取回，避免翻页时跳过主消息。缓存正文和会话列表使用 Android Keystore 密钥加密，存放在本机无备份目录。退出账号清理缓存。已认证的暂停响应锁定读取，恢复授权后解锁。离线手机无法保证收到解绑通知，电脑解除授权不能当作远程擦除。

复验使用安装了手机服务依赖的 Python 环境、Android SDK 和带 Chromium 的 Playwright。测试数据为合成会话。

```sh
export PYTHONPATH=src
python -B -m unittest discover -s tests -p test_phone.py
for suite in iroh_link android_link phone_link ssh_link direct_link; do
    python -B "tests/$suite.py" || exit 1
done
node --test tests/network/phone_app_checks.cjs tests/network/mobile_offline_checks.cjs
gradle -p android :app:testDebugUnitTest :app:lintDebug :app:assemblePersonal :app:assembleRelease
```

### 2026-12-30 · 手机配对后的发送权限

更新电脑端手机服务后，新绑定的设备默认可以发送消息和修改 Goal。适用于扫码、账号登录及本机配对。此前记录中的首次只读行为适用于旧版。已经绑定的设备仍使用保存的权限，重启、重连或重新登录不覆盖手动选择。可在电脑端「管理手机」关闭「允许发送消息和修改 Goal」。暂停访问、解除设备与手机离线只读的行为保持不变。
