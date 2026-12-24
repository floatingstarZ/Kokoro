"""Dedicated SSH tunnel for the Android companion. Never dial a client-supplied address."""
import asyncio
import hmac
import ipaddress
import os
import re
import threading

import asyncssh


def ssh_config(host, port, key_path):
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
            raise ValueError("SSH 地址只需填写手机可达的主机名或 IP") from None
    else:
        if address.is_unspecified or "%" in host:
            raise ValueError("SSH 地址需要具体的 IP")
        host = f"[{address}]" if address.version == 6 else str(address)
    if not 1 <= port <= 65535:
        raise ValueError("SSH 端口无效")
    if key_path and key_path.exists():
        if key_path.is_symlink() or key_path.stat().st_mode & 0o077:
            raise ValueError("SSH 主机密钥请设为仅本人可读写")
        key = asyncssh.read_private_key(key_path)
    else:
        key = asyncssh.generate_private_key("ecdsa-sha2-nistp256")
        if key_path:
            with os.fdopen(os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(key.export_private_key())
    pin = key.export_public_key().split()[1].decode()
    return {"endpoint": f"ssh://{host}:{port}/link", "hostKey": pin}, key


class PhoneSSH(asyncssh.SSHServer):
    def __init__(self, manager, clients):
        self.manager = manager
        self.clients = clients
        self.link = None
        self.opened = False

    def connection_made(self, conn):
        self.conn = conn
        self.open_timeout = asyncio.get_running_loop().call_later(20, conn.abort)
        if len(self.clients) >= 16:
            conn.abort()
        else:
            self.clients.add(conn)

    def connection_lost(self, exc):
        self.open_timeout.cancel()
        self.clients.discard(self.conn)

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        link = self.manager.current_link()
        if username != "kokoro" or not link or not hmac.compare_digest(password.encode(), link.channel.encode()):
            return False
        self.link = link
        return True

    def connection_requested(self, dest_host, dest_port, orig_host, orig_port):
        # A virtual direct-tcpip destination. Returning True would enable actual forwarding.
        if (self.opened or not self.link or self.manager.current_link() is not self.link
                or (dest_host, dest_port) != ("127.0.0.1", 18781)):
            return False
        self.open_timeout.cancel()
        self.opened = True
        return self.frames

    async def frames(self, reader, writer):
        try:
            while self.link is self.manager.current_link():
                header = await asyncio.wait_for(reader.readexactly(4), 90)
                size = int.from_bytes(header, "big")
                if not 28 <= size <= 100_000:
                    break
                packet = await asyncio.wait_for(reader.readexactly(size), 15)
                answer = await asyncio.to_thread(self.link.exchange, packet)
                if answer is None or self.manager.current_link() is not self.link:
                    break
                response = packet[:12] + answer
                writer.write(len(response).to_bytes(4, "big") + response)
                await asyncio.wait_for(writer.drain(), 15)
        except (EOFError, OSError, asyncssh.Error):
            pass
        finally:
            self.conn.close()


class Tunnel:
    def __init__(self, manager, key, bind, port):
        address = str(ipaddress.ip_address(bind))
        self.clients = set()
        self.loop = asyncio.new_event_loop()
        try:
            self.server = self.loop.run_until_complete(asyncssh.create_server(
                lambda: PhoneSSH(manager, self.clients), address, port,
                server_host_keys=[key], login_timeout=10, kbdint_auth=False,
                public_key_auth=False, host_based_auth=False, agent_forwarding=False,
                x11_forwarding=False, config=None))
        except Exception:
            self.loop.close()
            raise
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

    def shutdown(self):
        async def stop():
            self.server.close()
            clients = list(self.clients)
            for conn in clients:
                conn.abort()
            await self.server.wait_closed()
            await asyncio.gather(*(conn.wait_closed() for conn in clients))
            await self.loop.shutdown_default_executor()

        try:
            asyncio.run_coroutine_threadsafe(stop(), self.loop).result()
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join()
            self.loop.close()
