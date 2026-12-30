"""Optional iroh transport. A bidirectional QUIC stream carries one existing phone RPC."""
import asyncio
import concurrent.futures
import re
import secrets
import subprocess
import threading

import iroh

LOGIN = b"kokoro/phone/login/1"
LINK = b"kokoro/phone/link/1"
MAX_REQUEST = 512 * 1024


class IrohServer:
    def __init__(self, key_path):
        if key_path is None:
            self.key = secrets.token_bytes(32)
        else:
            if not key_path.exists():
                with key_path.open("xb") as f:
                    key_path.chmod(0o600)
                    f.write(secrets.token_bytes(32))
            if key_path.stat().st_mode & 0o077:
                raise ValueError("请将 iroh.key 权限设置为 600")
            self.key = key_path.read_bytes()
        if len(self.key) != 32:
            raise ValueError("iroh.key 无效，请恢复原密钥")
        self.identity = str(iroh.SecretKey.from_bytes(self.key).public())
        self.endpoint = f"iroh://{self.identity}/link"
        self.ready = concurrent.futures.Future()
        self.thread = threading.Thread(target=self._run, daemon=True, name="kokoro-iroh")

    def start(self, manager):
        self.manager = manager
        self.thread.start()
        self.ready.result()

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception:
            if self.ready.done():
                raise
            self.ready.set_exception(ValueError("无法启动 iroh 手机连接"))

    async def _serve(self):
        self.loop = asyncio.get_running_loop()
        self.stop = asyncio.Event()
        self.ep = await iroh.Endpoint.bind(iroh.EndpointOptions(secret_key=self.key, alpns=[LOGIN, LINK]))
        self.ready.set_result(None)
        listener = asyncio.create_task(self._listen())
        try:
            await self.stop.wait()
        finally:
            listener.cancel()
            await asyncio.gather(listener, return_exceptions=True)
            await self.ep.close()

    async def _listen(self):
        clients = set()
        try:
            while (incoming := await self.ep.accept_next()) is not None:
                if len(clients) >= 16:
                    await incoming.refuse()
                    continue
                task = asyncio.create_task(self._client(incoming))
                clients.add(task)
                task.add_done_callback(clients.discard)
        finally:
            for task in clients:
                task.cancel()
            await asyncio.gather(*clients, return_exceptions=True)

    async def _client(self, incoming):
        conn = None
        try:
            accepted = await incoming.accept()
            conn = await asyncio.wait_for(accepted.connect(), 10)
            login = conn.alpn() == LOGIN
            # Only authenticated frames reach the desktop API. Do not let a slow
            # or idle stream occupy the device lock or the network event loop.
            while True:
                stream = await asyncio.wait_for(conn.accept_bi(), 30)
                packet = await asyncio.wait_for(stream.recv().read_to_end(MAX_REQUEST), 10)
                if login:
                    exchange = self.manager.exchange_login
                elif link := self.manager.link:
                    exchange = link.exchange
                else:
                    return
                reply = await asyncio.to_thread(exchange, packet)
                if reply is None:
                    return
                tx = stream.send()
                await asyncio.wait_for(tx.write_all(packet[:12] + reply), 15)
                await tx.finish()
        except (iroh.IrohError, asyncio.TimeoutError):
            pass
        finally:
            if conn is not None:
                conn.close(0, b"")

    def relay_url(self):
        url = self.ep.addr().relay_url()
        if not url:
            raise ValueError("iroh 正在连接中继，请稍后登录")
        if not re.fullmatch(r"https://[a-z0-9.-]+\.relay\.n0\.iroh\.link\.?/", url):
            raise ValueError("无法识别 iroh 中继地址")
        return url

    def configure_android(self, ssh_binding=None):
        # No password, account keys or device token in shell history, logs or intents.
        online = asyncio.run_coroutine_threadsafe(self.ep.online(), self.loop)
        try:
            online.result(timeout=25)
            url = self.relay_url()
            command = ["adb", "-d", "shell", "am", "broadcast", "--include-stopped-packages",
                       "-n", "io.kokoro.mobile/.IrohSetup", "-a", "io.kokoro.mobile.IROH_SETUP",
                       "--es", "endpoint", self.endpoint, "--es", "hint", url]
            if ssh_binding is not None:
                command.extend(["--es", "ssh_binding", ssh_binding])
            result = subprocess.run(command, capture_output=True, timeout=15, text=True)
        except (OSError, subprocess.TimeoutExpired, concurrent.futures.TimeoutError) as exc:
            online.cancel()
            raise ValueError("无法设置手机，请检查 iroh 网络和 USB 调试授权") from exc
        if result.returncode or "result=-1" not in result.stdout:
            raise ValueError("未写入电脑地址，请确认只连接了一台已授权并安装新版 KoKoRo 的手机")

    def shutdown(self):
        self.loop.call_soon_threadsafe(self.stop.set)
        self.thread.join()
