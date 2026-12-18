"""Relay original PTY bytes to a native terminal; Runner owns the Codex process."""

import argparse
import base64
import os
import select
import signal
import sys
import termios
import time
import tty

from kokoro_config import Config, extract_config
from runner_protocol import Endpoint, RunnerSettings


def main():
    from platform_support import acquire_terminal

    acquire_terminal()
    path, args = extract_config(sys.argv[1:])
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-root", required=True)
    parser.add_argument("--sid", required=True)
    parser.add_argument("--runner-config", required=True)
    parser.add_argument("native", nargs=argparse.REMAINDER)
    selected = parser.parse_args(args)
    os.environ["KOKORO_SESSION_ROOT"] = selected.session_root
    endpoint = Endpoint(Config(path), RunnerSettings(selected.runner_config))
    endpoint.ensure()
    original = termios.tcgetattr(0)
    stopped = []
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda signum, _: stopped.append(signum))
    dirty = [True]
    signal.signal(signal.SIGWINCH, lambda *_: dirty.__setitem__(0, True))
    lease = None
    epoch = None
    cursor = 0
    try:
        tty.setraw(0)
        width, rows = os.get_terminal_size(0)
        native = selected.native[1:] if selected.native[:1] == ["--"] else selected.native
        opened = endpoint.call(
            "open", timeout=8, sid=selected.sid, arguments=native, width=width, rows=rows, frontend="native"
        )
        lease = opened["lease"]
        epoch = opened["snapshot"]["epoch"]
        cursor = opened["snapshot"]["raw_start"]
        while not stopped:
            if dirty[0]:
                width, rows = os.get_terminal_size(0)
                endpoint.call("resize", sid=selected.sid, epoch=epoch, lease=lease, width=width, rows=rows)
                dirty[0] = False
            result = endpoint.call("raw_poll", sid=selected.sid, epoch=epoch, raw_seq=cursor)
            if result["closed"] and result["gap"]:
                return 0
            if result["gap"]:
                try:
                    redraw = endpoint.call("native_redraw", sid=selected.sid, epoch=epoch, lease=lease)
                    cursor = redraw["raw_seq"]
                except ValueError:
                    # Preserve the live process and wait for an idle redraw;
                    # never replay a partial escape stream or cancel a turn.
                    time.sleep(0.1)
                continue
            data = base64.b64decode(result["data"])
            while data:
                count = os.write(1, data)
                data = data[count:]
            cursor = result["raw_seq"]
            if result["closed"]:
                return 0
            ready, _, _ = select.select([0], [], [], 0.03)
            if ready:
                data = os.read(0, 65536)
                if not data:
                    break
                endpoint.call(
                    "input", sid=selected.sid, epoch=epoch, lease=lease, data=base64.b64encode(data).decode()
                )
        return 0
    finally:
        if lease:
            try:
                endpoint.call("detach", sid=selected.sid, epoch=epoch, lease=lease)
            except ValueError:
                pass
        termios.tcsetattr(0, termios.TCSANOW, original)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print("Native Runner: " + str(error), file=sys.stderr)
        raise SystemExit(2)
