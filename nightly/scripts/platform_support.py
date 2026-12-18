"""PID reuse checks and Unix socket credentials for macOS and Linux."""

import socket
import struct
import sys

import psutil


def peer_identity(sock):
    if sys.platform == "darwin":
        # Darwin SOL_LOCAL=0, LOCAL_PEERPID=2, LOCAL_PEERCRED returns xucred.
        pid = sock.getsockopt(0, 2)
        version, uid = struct.unpack_from("=II", sock.getsockopt(0, socket.LOCAL_PEERCRED, 80))
        if version or pid <= 0:
            raise ValueError("Cannot identify local client")
        return pid, uid
    pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return pid, uid


def process_identity(pid):
    try:
        process = psutil.Process(pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            raise ProcessLookupError(pid)
        return {"pid": pid, "created": process.create_time()}
    except psutil.NoSuchProcess:
        raise ProcessLookupError(pid) from None
    except psutil.AccessDenied:
        raise PermissionError(pid) from None


def process_state(saved):
    if not saved:
        return "unknown"
    try:
        return "alive" if process_identity(saved["pid"]) == saved else "exited"
    except ProcessLookupError:
        return "exited"
    except (OSError, KeyError, TypeError, ValueError):
        return "unknown"


def process_tree(root):
    try:
        process = psutil.Process(root)
        children = process.children(recursive=True)
    except psutil.NoSuchProcess:
        return {}
    except psutil.AccessDenied:
        children = []
    result = {}
    for item in [process, *children]:
        try:
            result[item.pid] = item.create_time()
        except psutil.Error:
            continue
    return result


def same_process(pid, start):
    return process_state({"pid": pid, "created": start}) == "alive"


def acquire_terminal():
    """Acquire the PTY after exec, keeping Python out of the fork/exec gap."""
    import fcntl
    import os
    import termios

    parent = os.environ.pop("KOKORO_CTTY", None)
    if not parent:
        return
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    if sys.platform.startswith("linux"):
        import ctypes
        import signal

        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGHUP, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "Unable to set native parent death signal")
        if os.getppid() != int(parent):
            raise SystemExit(129)
