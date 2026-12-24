"""Transport for one local Codex app-server and its terminal connections."""

import json
import os
import queue
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import unix_connect

from kokoro.errors import RequestError
from kokoro.infra.app_server import AppServerRpcError
from kokoro.runtime import WEB_VERSION, public_dir

# Local App Server replies may include history for older clients and terminals.
APP_SERVER_MAX_SIZE = 128 * 1024 * 1024


class Codex:
    """Space serializes RPCs. Native clients connect to the same private Unix socket."""

    def __init__(self, cwd, home, port):
        self.binary = os.getenv("KOKORO_CODEX") or shutil.which("codex")
        if not self.binary:
            raise RequestError("找不到 codex 命令")
        self.cwd = cwd
        self.env = dict(
            os.environ, CODEX_HOME=str(home), KOKORO_PORT=str(port), KOKORO_SPACE=str(public_dir(cwd))
        )
        self.directory = tempfile.TemporaryDirectory(prefix="kokoro-", dir="/tmp")
        self.path = Path(self.directory.name) / "app.sock"
        self.url = "unix://" + str(self.path)
        self.process = self.ws = None
        self.events = queue.SimpleQueue()
        self.seq = 0
        self.flags = []
        self.terminal_server = None

    def connect(self):
        self.process = subprocess.Popen(
            [self.binary, *self.flags, "app-server", "--listen", self.url],
            cwd=self.cwd,
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        end = time.monotonic() + 8
        while not self.path.is_socket():
            if self.process.poll() is not None or time.monotonic() > end:
                raise RuntimeError("Codex App Server 启动失败")
            time.sleep(0.025)
        self.ws = unix_connect(str(self.path), open_timeout=4, close_timeout=1, max_size=APP_SERVER_MAX_SIZE)
        self.request(
            "initialize",
            dict(
                clientInfo=dict(name="kokoro", title="KoKoRo", version=WEB_VERSION),
                capabilities=dict(experimentalApi=True),
            ),
        )
        self._send_raw(dict(method="initialized", params={}))

    @property
    def connected(self):
        return self.ws is not None and self.ws.close_code is None and self.process.poll() is None

    def disconnect(self):
        if self.terminal_server:
            self.terminal_server.shutdown()
        if self.ws:
            self.ws.close()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.directory.cleanup()

    def _send_raw(self, message):
        self.ws.send(json.dumps(message, ensure_ascii=False))

    def request(self, method, params):
        self.seq += 1
        self._send_raw(dict(id=self.seq, method=method, params=params))
        end = time.monotonic() + 12
        while True:
            msg = json.loads(self.ws.recv(timeout=max(0, end - time.monotonic())))
            if "method" in msg:
                self._handle_server_message(msg)
            elif msg.get("id") == self.seq:
                if "error" in msg:
                    error = msg["error"]
                    raise AppServerRpcError(method, error.get("code"), error["message"])
                return msg["result"]

    def drain(self):
        for _ in range(1024):
            try:
                msg = json.loads(self.ws.recv(timeout=0))
            except (TimeoutError, ConnectionClosed):
                break
            if "method" in msg:
                self._handle_server_message(msg)

    def _handle_server_message(self, message):
        if "id" in message or message["method"] in (
            "thread/name/updated",
            "turn/started",
            "turn/completed",
            "item/agentMessage/delta",
            "item/started",
            "item/completed",
            "serverRequest/resolved",
        ):
            self.events.put(message)

    def answer(self, key, result):
        self._send_raw({"id": key, "result": result, "jsonrpc": "2.0"})
