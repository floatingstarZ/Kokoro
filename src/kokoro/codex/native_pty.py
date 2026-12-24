"""One native Codex terminal per opened agent. Only the current viewer owns input."""

import json
import os
import pty
import secrets
import signal
import subprocess
import termios
import threading
from collections import deque

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import unix_connect
from websockets.sync.server import serve, unix_serve

from kokoro.codex.client import APP_SERVER_MAX_SIZE

REPLAY_LIMIT = 8 * 1024 * 1024


def size(data):
    return max(20, min(500, int(data["cols"]))), max(6, min(250, int(data["rows"])))


def terminal_socket(client, start):
    """Route only turn/start through the same admission lock as queued work."""
    path = client.path.with_name("terminal.sock")
    options = dict(compression=None, close_timeout=1)

    def connect(cli):
        with unix_connect(str(client.path), max_size=APP_SERVER_MAX_SIZE, **options) as upstream:
            def receive():
                try:
                    for frame in upstream:
                        cli.send(frame)
                except ConnectionClosed:
                    pass
                finally:
                    cli.close()

            threading.Thread(target=receive, daemon=True).start()
            try:
                for frame in cli:
                    req = json.loads(frame)
                    if req.get("method") != "turn/start":
                        upstream.send(frame)
                        continue
                    reply = {"id": req["id"]}
                    try:
                        reply["result"] = start(client, req["params"])
                    except Exception as exc:
                        reply["error"] = {"code": getattr(exc, "code", None) or -32000, "message": str(exc)}
                    cli.send(json.dumps(reply, ensure_ascii=False))
            except ConnectionClosed:
                pass

    server = unix_serve(connect, str(path), max_size=32 * 1024 * 1024, **options)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "unix://" + str(path)


class TerminalBusy(Exception):
    pass


class NativePTY:
    def __init__(self, client, tid, cols, rows):
        self.lock = threading.Lock()
        self.viewer = None
        self.output = deque()
        self.length = 0
        self.clipped = False
        self.cols, self.rows = cols, rows
        self.first = True
        self.fd, slave = pty.openpty()
        env = dict(client.env, TERM="xterm-256color", COLORTERM="truecolor")
        for key in ("COLUMNS", "LINES", "NO_COLOR", "TERM_PROGRAM", "TERM_PROGRAM_VERSION"):
            env.pop(key, None)
        try:
            termios.tcsetwinsize(slave, (rows, cols))
            self.process = subprocess.Popen(
                [client.binary, "--remote", client.terminal_url, "resume", tid],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                env=env,
                cwd=client.cwd,
                start_new_session=True,
            )
        except Exception:
            os.close(self.fd)
            raise
        finally:
            os.close(slave)
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            while chunk := os.read(self.fd, 65536):
                with self.lock:
                    self.output.append(chunk)
                    self.length += len(chunk)
                    while self.length > REPLAY_LIMIT:
                        self.clipped = True
                        self.length -= len(self.output.popleft())
                    if self.viewer:
                        try:
                            self.viewer.send(chunk)
                        except ConnectionClosed:
                            self.viewer = None
        except OSError:
            pass
        finally:
            with self.lock:
                os.close(self.fd)
                self.fd = None
                viewer, self.viewer = self.viewer, None
            self.process.wait()
            if viewer:
                viewer.close(4001, "Codex CLI exited")

    def attach(self, ws, *, if_free=False):
        with self.lock:
            if self.fd is None:
                raise ValueError("原生 CLI 已退出")
            # Two tabs can both have seen an idle terminal in the state snapshot.
            if if_free and self.viewer is not None:
                raise TerminalBusy
            header = {"cols": self.cols, "rows": self.rows, "replay": not self.first, "clipped": self.clipped}
            ws.send(json.dumps(header))
            # Bound temporary copies and stay below the TUI's WebSocket message limit.
            batch = bytearray()
            for chunk in self.output:
                if len(batch) + len(chunk) > 1024 * 1024:
                    ws.send(batch)
                    batch.clear()
                batch.extend(chunk)
            if batch:
                ws.send(batch)
            self.first = False
            ws.send('{"ready":true}')
            old, self.viewer = self.viewer, ws
        if old:
            old.close(4002, "Attached in another view")
        try:
            for frame in ws:
                with self.lock:
                    if ws is not self.viewer or self.fd is None:
                        break
                    if isinstance(frame, str):
                        self.cols, self.rows = size(json.loads(frame))
                        termios.tcsetwinsize(self.fd, (self.rows, self.cols))
                        self.process.send_signal(signal.SIGWINCH)
                        continue
                    # A large paste can block until Codex has flushed its own output.
                    # Allow the PTY reader to drain output while writing the paste.
                    fd = os.dup(self.fd)
                try:
                    buf = memoryview(frame)
                    while buf:
                        buf = buf[os.write(fd, buf) :]
                finally:
                    os.close(fd)
        finally:
            with self.lock:
                if self.viewer is ws:
                    self.viewer = None

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def terminal_server(http):
    """Only pages loaded from the current local Space can present its random nonce."""
    nonce = secrets.token_urlsafe(32)

    def connect(ws):
        try:
            hello = json.loads(ws.recv(timeout=5))
            if not secrets.compare_digest(hello["token"], nonce) or http.stopping.is_set():
                ws.close(1008, "Invalid terminal token")
                return
            tty = http.space.terminal(hello["sid"], *size(hello))
            tty.attach(ws, if_free=hello.get("if_free", False))
        except TerminalBusy:
            ws.close(4004, "Terminal in use")
        except ConnectionClosed:
            pass
        except Exception as exc:
            try:
                ws.send(json.dumps(dict(error=str(exc))))
                ws.close(4003, "Terminal unavailable")
            except ConnectionClosed:
                pass

    server = serve(
        connect,
        sock=http.socket,
        origins=[f"http://127.0.0.1:{http.server_port}"],
        open_timeout=5,
        close_timeout=1,
        max_size=4 * 1024 * 1024,
        compression=None,
    )
    http.bridge = {"url": f"ws://127.0.0.1:{http.server_port}/terminal", "token": nonce}
    return server
