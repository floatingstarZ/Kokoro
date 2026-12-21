"""Opt-in, single-user Feishu bridge to a running local KoKoRo Web service."""

import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import threading
import time
import tomllib

from kokoro.runtime import machine_dir, space_dir
from kokoro.tui.attach import ApiError, api_client
from kokoro.web.launcher import ServiceBusy, control

HELP = "发送「进度」查询固定 Agent，或「任务 具体要求」授权它执行。任务具有本机 Agent 的完整权限。"
UNKNOWN = "无法确认任务结果，不会自动重派。请先在 KoKoRo Web 核对。"
STATES = {
    "idle": "空闲", "queued": "排队中", "sending": "正在投递", "running": "运行中",
    "waiting": "等待本机审批", "closed": "已关闭", "unknown": "待本机核实",
    "failed": "执行失败", "interrupted": "已中断", "cancelled": "已取消",
}
# Even controls escaped in nested JSON fit comfortably below the 150 KB request limit.
PART = 10000


def digest(*values):
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


@dataclass(frozen=True, repr=False)
class Config:
    app_id: str
    app_secret: str
    open_id: str
    sid: str

    def __post_init__(self):
        for value, pattern in ((self.app_id, r"cli_[a-zA-Z0-9_-]{1,100}"), (self.app_secret, r"[!-~]{1,512}"),
                               (self.open_id, r"ou_[a-zA-Z0-9_-]{1,100}"), (self.sid, r"[0-9a-f]{32}")):
            if not isinstance(value, str) or not re.fullmatch(pattern, value):
                raise ValueError("配置项无效")


def private_file(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600):
        os.close(fd)
        raise ValueError("需要本人的独立 600 文件")
    return fd


@contextmanager
def settings():
    folder = Path.home().resolve() / ".config/kokoro/feishu"
    if folder.resolve() != folder:
        raise ValueError("配置目录不能使用链接")
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("需要本人的 700 目录")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with os.fdopen(private_file(folder / "config.toml", os.O_RDONLY), "rb") as f:
            config = Config(**tomllib.load(f))
        path = folder / "inbox.sqlite3"
        os.close(private_file(path, os.O_RDWR | os.O_CREAT))
        yield config, path
    finally:
        os.close(fd)


def local_api(cwd):
    root = space_dir(cwd)
    machine = machine_dir(root)

    def call(action, **fields):
        # Rediscover after a Web restart without following a replacement Space.
        if machine_dir(space_dir(cwd)) != machine:
            raise ValueError("Space 已变化")
        address, state = control(root)
        if not address or state.get("runner") is not True:
            raise ConnectionError("请先启动 Web")
        return api_client(address, cwd)(action, **fields)

    return str(machine), call


def command(config, data):
    """Only the SDK's authenticated receive-message event can enter the inbox."""
    try:
        header, sender, msg = data.header, data.event.sender, data.event.message
        if (data.schema != "2.0" or header.event_type != "im.message.receive_v1"
                or header.app_id != config.app_id or sender.sender_type != "user"
                or sender.sender_id.open_id != config.open_id or msg.chat_type != "p2p"
                or msg.message_type != "text" or not isinstance(msg.content, str)
                or getattr(msg, "lark_agent_context", None) is not None
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", header.tenant_key)
                or sender.tenant_key != header.tenant_key
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", header.event_id)
                or not re.fullmatch(r"om_[A-Za-z0-9_-]{1,128}", msg.message_id)
                or not re.fullmatch(r"oc_[A-Za-z0-9_-]{1,128}", msg.chat_id)):
            return
        # Reject ambiguous payloads such as two different "text" fields.
        fields = json.loads(msg.content, object_pairs_hook=tuple)
        if not isinstance(fields, tuple) or len(fields) != 1 or fields[0][0] != "text":
            return
        text = fields[0][1]
        if not isinstance(text, str) or not text.strip() or re.search(r"[\x00\ud800-\udfff]", text):
            return
    except (AttributeError, TypeError, ValueError, RecursionError):
        return
    # Duplicate pushes can have different event IDs. Never take routing fields from text.
    key = "feishu-" + digest(config.app_id, config.open_id, msg.message_id)
    if config.app_secret in text:
        return key, "reply", "检测到应用密钥，未派发。请在飞书后台轮换密钥。"
    words = text.strip().split(maxsplit=1)
    if words in (["进度"], ["/status"]):
        return key, "status", ""
    if len(words) == 2 and words[0] in ("任务", "/send"):
        if len(words[1]) > 40000:
            return key, "reply", "未派发。任务正文限 40000 个字符，请缩短后再发。"
        return key, "task", words[1]
    return key, "reply", HELP


class Bot:
    def __init__(self, config, db, machine, api):
        self.config, self.db, self.api = config, db, api
        self.scope = digest(config.app_id, config.open_id, config.sid, machine)
        self.lock = threading.Lock()
        db.row_factory = sqlite3.Row
        db.executescript("""
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, scope TEXT, stage TEXT, body TEXT, due REAL DEFAULT 0,
                part INTEGER DEFAULT 0, first_try REAL, attempts INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS pending ON jobs(scope,due) WHERE due IS NOT NULL;
        """)

    def sql(self, statement, *args):
        # Never hold this lock over HTTP or SDK work. Each transition is one commit.
        with self.lock, self.db:
            return self.db.execute(statement, args).fetchone()

    def receive(self, data):
        item = command(self.config, data)
        if item:
            # A storage error must propagate to the SDK so Feishu can redeliver.
            self.sql("INSERT OR IGNORE INTO jobs(scope,id,stage,body,due) VALUES(?,?,?,?,?)",
                     self.scope, *item, time.time())

    def status(self, key=None):
        info = self.api("status", sid=self.config.sid, id=key, final_only=True)
        if (not isinstance(info, dict) or info.get("target_sid") != self.config.sid or info.get("id") != key
                or not isinstance(info.get("state"), str)
                or (key is None and (type(info.get("queued")) is not int or info["state"] not in STATES))
                or (key is not None and ("answer" not in info or not isinstance(info["answer"], str | None)))):
            raise ValueError("无法核实任务归属或后台版本")
        return info

    def reply(self, key, text):
        safe = text.replace(self.config.app_secret, "[已隐藏应用密钥]")
        self.sql("UPDATE jobs SET stage='reply',body=?,due=? WHERE id=?", safe, time.time(), key)

    def submit(self, job, label, post):
        key = job["id"]
        # Commit intent before the HTTP call. Even after a lost response
        # or a crash we only look up this exact request ID, never resubmit.
        self.sql("UPDATE jobs SET stage='poll',body='',due=? WHERE id=?", time.time(), key)
        try:
            receipt = self.api("send", sid=self.config.sid, text=job["body"], request_id=key)
        except ApiError as exc:
            if exc.code in ("session_missing", "invalid_request", "conflict"):
                # In particular, never poll an ID explicitly rejected as a conflict.
                self.reply(key, label + UNKNOWN)
            return
        except Exception:
            print("提交未确认，将按原任务查询。", file=sys.stderr)
            return
        if not isinstance(receipt, dict) or receipt.get("id") != key:
            self.reply(key, label + UNKNOWN)
            return
        try:
            post(label + "已提交。发送「进度」可查状态。", digest(key, "ack")[:32])
        except Exception:
            print("回执未确认，仍会查询本次任务。", file=sys.stderr)

    def poll(self, key, label):
        try:
            result = self.status(key)
        except Exception as exc:
            if isinstance(exc, (OSError, ServiceBusy)) or (
                    isinstance(exc, ApiError) and exc.code in ("internal_error", "codex_rpc")):
                # A temporarily offline Web must not block other outgoing messages.
                self.sql("UPDATE jobs SET due=? WHERE id=?", time.time() + 10, key)
            else:
                self.reply(key, label + UNKNOWN)
            return
        state = result["state"]
        if state in ("queued", "sending", "running", "waiting"):
            self.sql("UPDATE jobs SET due=? WHERE id=?", time.time() + 2, key)
        elif state == "completed":
            answer = result["answer"] or "没有可回传的最终答复，请在 Web 核对。"
            self.reply(key, label + "已完成\n" + answer)
        elif state in ("failed", "interrupted", "cancelled"):
            self.reply(key, label + STATES[state])
        else:
            self.reply(key, label + UNKNOWN)

    def step(self, post):
        job = self.sql("SELECT * FROM jobs WHERE scope=? AND due<=? ORDER BY due,rowid LIMIT 1",
                       self.scope, time.time())
        if job is None:
            return False
        key, stage = job["id"], job["stage"]
        label = "#" + key[-8:] + " "
        if stage == "reply":
            self.deliver(job, post)
        elif stage == "poll":
            self.poll(key, label)
        else:
            try:
                info = self.status()
            except Exception:
                self.reply(key, "本机 Web 或固定会话不可用。" + ("本次未派发。" if stage == "task" else ""))
                return True
            if stage == "status":
                self.reply(key, f"固定 Agent {STATES[info['state']]}，排队 {info['queued']} 条。")
            elif stage == "task" and info["state"] != "closed":
                self.submit(job, label, post)
            else:
                self.reply(key, "固定会话已关闭，本次未派发。")
        return True

    def deliver(self, job, post):
        key, body, part = job["id"], job["body"], job["part"]
        count = (len(body) + PART - 1) // PART
        prefix = f"#{key[-8:]} [{part+1}/{count}]\n" if count > 1 else ""
        now = time.time()
        # Feishu deduplicates a UUID for one hour. Persist the first attempt
        # before sending and stop short of the window even across a restart.
        if job["first_try"] is not None and not 0 <= now - job["first_try"] < 3000:
            self.sql("UPDATE jobs SET stage='uncertain',body='',due=NULL WHERE id=?", key)
            print("飞书回传未确认，已停止重试。请在 Web 查看结果。", file=sys.stderr)
            return
        self.sql("UPDATE jobs SET first_try=coalesce(first_try,?),attempts=attempts+1 WHERE id=?", now, key)
        piece = body[part*PART:(part+1)*PART]
        if prefix and part == 0:
            piece = piece.removeprefix(f"#{key[-8:]} ")
        try:
            post(prefix + piece, digest(key, part)[:32])
        except Exception:
            delay = min(300, 5 * 2**min(job["attempts"], 6))
            self.sql("UPDATE jobs SET due=? WHERE id=?", time.time() + delay, key)
            if not job["attempts"]:
                print("飞书回传未确认，将用同一 UUID 重试。", file=sys.stderr)
            return
        if part + 1 < count:
            self.sql("UPDATE jobs SET part=part+1,attempts=0,first_try=NULL,due=? WHERE id=?", time.time(), key)
        else:
            self.sql("UPDATE jobs SET stage='done',body='',due=NULL WHERE id=?", key)

    def work(self, post, stop):
        while not stop.is_set():
            try:
                if not self.step(post):
                    stop.wait(0.5)
            except Exception:
                print("本机任务查询或存储暂不可用，请检查 Web 和本地权限。", file=sys.stderr)
                stop.wait(5)


def sdk(config, receive):
    import lark_oapi as lark
    from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody

    handler = lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(receive).build()
    ws = lark.ws.Client(config.app_id, config.app_secret, event_handler=handler, log_level=lark.LogLevel.CRITICAL)
    ws.on_reconnecting = lambda: print("飞书连接中断，SDK 正在重连。", file=sys.stderr)
    ws.on_reconnected = lambda: print("飞书连接已恢复。", file=sys.stderr)
    client = (lark.Client.builder().app_id(config.app_id).app_secret(config.app_secret)
              .timeout(10).log_level(lark.LogLevel.CRITICAL).build())
    next_send = 0

    def post(text, token):
        nonlocal next_send
        time.sleep(max(0, next_send - time.monotonic()))
        next_send = time.monotonic() + 0.25
        body = (CreateMessageRequestBody.builder().receive_id(config.open_id).msg_type("text")
                .content(json.dumps({"text": text}, ensure_ascii=False)).uuid(token).build())
        request = CreateMessageRequest.builder().receive_id_type("open_id").request_body(body).build()
        response = client.im.v1.message.create(request)
        if not response.success() or response.raw.status_code != 200:
            raise ConnectionError("飞书未确认发送")

    return ws, post


def main():
    p = argparse.ArgumentParser(description="自用飞书机器人，仅读取 ~/.config/kokoro/feishu/config.toml")
    p.add_argument("-C", required=True, type=Path, help="已启动 KoKoRo Web 的可信项目目录")
    p.add_argument("--check", action="store_true", help="只校验本地配置和会话，不连接飞书")
    args = p.parse_args()
    os.umask(0o077)
    # This is a standalone process. SDK diagnostics can contain a signed URL or event body.
    logging.disable(logging.CRITICAL)
    failure = "请核对 ~/.config/kokoro/feishu 下的配置和权限，目录需 700，文件需 600。"
    try:
        with settings() as (config, path), closing(sqlite3.connect(path, timeout=0.5, check_same_thread=False)) as db:
            failure = "请检查本机待办库、项目目录、Web 版本和固定会话 SID，确保 Web 正在运行。"
            bot = Bot(config, db, *local_api(args.C.resolve(strict=True)))
            if bot.status()["state"] == "closed":
                raise SystemExit("固定会话已关闭，请先在本机核对。")
            if args.check:
                print("本地配置和会话检查通过，未连接飞书。")
                return
            failure = "飞书长连接启动失败，请核对应用凭据、SDK 版本和网络。"
            ws, post = sdk(config, bot.receive)
            stop = threading.Event()
            worker = threading.Thread(target=bot.work, args=(post, stop), daemon=True)
            worker.start()
            try:
                print("正在启动飞书长连接。授权账号可使用 Agent 全部权限，按 Ctrl+C 停止。", flush=True)
                ws.start()
            finally:
                stop.set()
                worker.join()
    except KeyboardInterrupt:
        pass
    except ImportError:
        raise SystemExit("缺少飞书 SDK 或依赖不兼容，请在独立环境安装 .[feishu]。") from None
    except BlockingIOError:
        raise SystemExit("已有机器人占用此配置目录。") from None
    except Exception:
        raise SystemExit(failure) from None


if __name__ == "__main__":
    main()
