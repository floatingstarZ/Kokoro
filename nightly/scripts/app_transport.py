"""One private Codex app-server per native TUI. No network listener or web UI."""

from contextlib import contextmanager
import json
import subprocess
import time

from runner_protocol import private_socket_directory, socket_path


def endpoint(session):
    return socket_path(session.root).with_suffix(".app.sock")


@contextmanager
def local_server(session, binary, env):
    path = endpoint(session)
    private_socket_directory(path)
    # Session and home locks are already held by managed_launch.
    path.unlink(missing_ok=True)
    url = "unix://" + str(path)
    server = subprocess.Popen(
        [binary, "app-server", "--listen", url],
        env=env,
        cwd=session.manifest["workspace"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 5
        while not path.is_socket():
            if server.poll() is not None or time.monotonic() > deadline:
                raise ValueError("Local Codex app-server did not start")
            time.sleep(0.025)
        yield url, server
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=2)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        path.unlink(missing_ok=True)


def start_turn(worker, message):
    """Submit to the very thread loaded by the TUI, including its first turn."""
    from websockets.sync.client import unix_connect

    with unix_connect(str(endpoint(worker.managed)), open_timeout=3, close_timeout=1) as ws:

        def call(seq, method, params):
            ws.send(json.dumps(dict(id=seq, method=method, params=params)))
            deadline = time.monotonic() + 5
            while True:
                reply = json.loads(ws.recv(timeout=max(0, deadline - time.monotonic())))
                if reply.get("id") != seq or "method" in reply:
                    continue
                if "error" in reply:
                    raise ValueError(method + " rejected")
                return reply["result"]

        call(
            1,
            "initialize",
            {"clientInfo": {"name": "kokoro_runner", "title": "KoKoRo Runner", "version": "0.2.1"}},
        )
        ws.send(json.dumps({"method": "initialized", "params": {}}))
        ids = call(2, "thread/loaded/list", {})["data"]
        thread = worker.observer.turns.native_id
        if not thread and len(ids) == 1:
            thread = ids[0]
        if not thread or thread not in ids:
            raise ValueError("No unique loaded thread")
        result = call(
            3,
            "turn/start",
            {"threadId": thread, "input": [{"type": "text", "text": message, "text_elements": []}]},
        )
        return result["turn"]["id"]
