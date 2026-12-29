"""Service discovery, lifecycle commands and the startup summary."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from kokoro.runtime import MODULES, machine_dir, prepare_workspace, public_dir, space_dir
from kokoro.web.server import browser_url, serve


def show_and_open(cwd, url, state, reused):
    print(f"KoKoRo  ·  {cwd}")
    print(f"  Space        {public_dir(cwd)}")
    if state.get("code"):
        print(f"  Code         {state['code']}")
    print(f"  Web          {'已复用' if reused else '已启动'}  PID {state.get('pid', '未知')}")
    worker = {True: "运行中（Web 进程内）", False: "已停止", None: "旧版服务未报告"}
    print(f"  Runner       {worker[state.get('runner')]}")
    app = f"运行中  PID {state['app']}" if state.get("app") else "按需启动"
    if "pid" not in state:
        app = "未知"
    print(f"  App Server   {app}")
    print(f"  Codex CLI    {state.get('terminals', '未知')} 个终端")
    print(f"\n  {url}\n", flush=True)
    open_browser(url)


def open_browser(url):
    if sys.platform != "darwin" or os.environ.get("SSH_CONNECTION") or os.getenv("KOKORO_NO_BROWSER") == "1":
        return
    try:
        subprocess.run(["open", "-a", "Google Chrome", url], check=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Chrome 未能打开（{type(exc).__name__}），请使用上面的地址。", file=sys.stderr)


class ServiceBusy(RuntimeError):
    """The lock is held, but the control endpoint isn't ready."""


def offline(root):
    try:
        lock = (root / "lock").open("rb")
    except FileNotFoundError:
        return None, {}
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ServiceBusy("服务正在启动或停止，控制接口暂不可用") from exc
    return None, {}


def control(root, stop=False):
    record = machine_dir(root) / "service.json"
    try:
        info = json.loads(record.read_text())
    except FileNotFoundError:
        return offline(root)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{record}: {exc}") from exc
    if not isinstance(info, dict):
        raise ValueError(f"{record}: 应为 JSON 对象")
    port, key = info.get("port"), info.get("key")
    if type(port) is not int or not 0 < port <= 65535:
        raise ValueError(f"{record}: 缺少有效 port")
    if not isinstance(key, str) or not key or not key.isprintable() or not key.isascii():
        raise ValueError(f"{record}: 缺少有效 key")
    url = f"http://127.0.0.1:{port}"
    req = Request(url + "/control", b"{}", {
        "X-KoKoRo": "1", "Content-Type": "application/json",
        "X-Key": key, "X-Stop": "yes" if stop else "no",
    })
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=1) as reply:
            state = json.load(reply)
    except URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            return offline(root)
        raise
    if not isinstance(state, dict) or state.get("ok") is not True:
        raise ValueError(f"{url}/control: 控制接口未确认请求")
    return browser_url(url, state.get("access")), state


def wait_ready(root, child=None):
    # Large Spaces rebuild their archive index before publishing service.json.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.05)
        try:
            url, state = control(root)
        except ServiceBusy:
            continue
        if url or child is None or child.poll() is not None:
            return url, state
    raise TimeoutError(f"等待 Web 服务就绪超时，请检查 {machine_dir(root) / 'web.log'}")


def start_service(root, cwd, args):
    root.mkdir(parents=True, exist_ok=True)
    log = machine_dir(root) / "web.log"
    log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with log.open("ab") as out:
        cmd = [sys.executable, "-B", str(MODULES / "kokoro_web.py"), "serve", "-C", str(cwd)]
        if args.global_code:
            cmd.append("--global")
        if args.capture:
            cmd.append("--capture")
        if args.port is not None:
            cmd += ["--port", str(args.port)]
        child = subprocess.Popen(
            cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True
        )
    url, state = wait_ready(root, child)
    if not url:
        raise SystemExit(f"Web 启动失败（退出码 {child.returncode}），查看 {log}")
    return url, state, state.get("pid", child.pid) != child.pid


def run_command(argv):
    os.umask(0o077)
    p = argparse.ArgumentParser(prog="kokoro web")
    p.add_argument(
        "command",
        nargs="?",
        choices=("start", "open", "stop", "status", "serve", "path", "agents", "attach", "tui"),
        default="start",
    )
    p.add_argument("name", nargs="?", help="attach 要创建或接入的 Agent 名称，Ctrl+Q 断开")
    p.add_argument("-C", "--cd", type=Path, default=Path.cwd())
    p.add_argument("--port", type=int)
    p.add_argument("--tutorial", action="store_true", help="start 或 open 时仅为空 Space 创建 Tutorial 答疑会话")
    p.add_argument("--capture", action="store_true", help="启动本机 Responses 采集，保存请求和响应正文")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--local", action="store_true", help="信任并启用本项目已有的 KoKoRo 副本")
    source.add_argument("--global", dest="global_code", action="store_true", help="本次使用安装版，保留项目副本")
    args = p.parse_args(argv)
    if args.tutorial and args.command not in ("start", "open"):
        p.error("--tutorial 仅适用于 start 或 open")
    if args.port is not None and not 0 <= args.port <= 65535:
        p.error("端口应为 0–65535")
    if (args.command == "attach") != bool(args.name):
        p.error("仅 attach 需要 Agent 名称，例如 kokoro web attach dev")
    if args.command in ("attach", "tui") and not (os.isatty(0) and os.isatty(1)):
        p.error(f"请在交互式终端中运行 {args.command}")
    cwd = args.cd.expanduser().resolve()
    if not cwd.is_dir():
        p.error("工作目录不存在")
    if args.command == "path":
        print(public_dir(cwd))
        return
    root = space_dir(cwd)
    try:
        url, state = (None, {}) if args.command == "serve" else control(root, args.command == "stop")
    except ServiceBusy:
        if args.command not in ("start", "open", "attach", "tui"):
            raise
        url, state = wait_ready(root)
    if args.command in ("start", "open", "attach", "tui", "serve"):
        if not url:
            root = prepare_workspace(cwd)
        code = cwd / ".kokoro/code"
        local = root == code.parent / "state" and not args.global_code
        use_client = args.command in ("attach", "tui") and state.get("code") == str(code)
        if local and MODULES != code / "src" and (not url or use_client):
            from kokoro.web.local import launch

            launch(code, sys.argv[1:] if argv is None else argv, args.local)
    if args.command == "serve":
        root.mkdir(parents=True, exist_ok=True)
        return serve(cwd, args.port, root, args.capture)
    if args.command == "tui":
        try:
            from kokoro.tui.dashboard import Dashboard
        except ModuleNotFoundError as exc:
            if exc.name != "textual":
                raise
            p.error("请安装 Textual，源码目录可运行 ./nightly/setup.sh")
    reused = bool(url)
    if url and args.capture and args.command in ("start", "open"):
        print("复用正在运行的服务，采集模式不变。切换模式需要重启。", file=sys.stderr)
    if args.command == "stop":
        if url:
            # The service record disappears before the CLI children exit.
            with (root / "lock").open("a") as lock:
                deadline = time.monotonic() + 20
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() > deadline:
                            raise SystemExit("服务正在关闭，尚未释放目录锁")
                        time.sleep(0.05)
        print("已停止" if url else "未运行")
        return
    if not url and args.command == "agents":
        print("未运行")
        return
    if not url and args.command in ("start", "open", "attach", "tui"):
        url, state, reused = start_service(root, cwd, args)
    if args.tutorial:
        from kokoro.tui.attach import api_client

        if not state.get("supports_tutorial"):
            raise ValueError("当前服务不支持 --tutorial。保存草稿并等任务结束后，停服并用 --global --tutorial 启动新版。")
        try:
            result = api_client(url, cwd)("tutorial")
        except (OSError, HTTPException, ValueError, TypeError):
            # Never echo a failed response or the Linux access key.
            raise SystemExit("Tutorial 初始化请求失败，请核对服务和本机 web.log。") from None
        if not isinstance(result, dict) or result.get("tutorial") not in ("created", "skipped"):
            raise ValueError("服务未确认 Tutorial 初始化结果")
        print(url, flush=True)
        if args.command == "open":
            open_browser(url)
        return
    if args.command == "tui":
        Dashboard(url, cwd, reconnect=lambda: control(root)[0]).run()
        return
    if args.command == "open":
        return show_and_open(cwd, url, state, reused)
    if args.command in ("agents", "attach"):
        from kokoro.tui.attach import run

        return run(url, cwd, args.name)
    print(url or "未运行")


def main(argv=None):
    try:
        return run_command(argv)
    except (OSError, ValueError, ServiceBusy) as exc:
        raise SystemExit(str(exc)) from exc
