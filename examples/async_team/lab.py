"""One-shot team launch and local project snapshots. No scheduling loop."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack, redirect_stdout
from pathlib import Path


def start(api, prompts):
    """Only initialize a fresh team. Master creates its own Worker after alignment."""
    status = api("list")
    if not status.get("supports_team_scope"):
        raise ValueError("请先升级此 Space 的 KoKoRo 后台")
    if status["agents"]:
        raise ValueError("请使用独立空白 Space，不在现有会话中重复投递")
    team = {name: api("create", name=name)["sid"] for name in prompts}
    api("team-scope", lead=team["Master"], observer=team["Steward"])
    room = api("chat-create", title="实验讨论", members=list(team.values()))["room"]
    for name, sid in team.items():
        api("send", sid=sid, text=f"实验群 {room}\n{prompts[name]}", request_id="start-" + sid)
    return {"room": room, "agents": team}


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root)


def source(root, name):
    p = root / name
    if not p.is_relative_to(root) or p.resolve() != p or ".." in p.parts:
        raise ValueError(f"只支持工程内的普通文件，拒绝链接或越界路径 {name}")
    if {".kokoro", ".git"} & set(p.relative_to(root).parts) or not p.is_file():
        raise ValueError(f"不能备份 {name}")
    return p


def fingerprint(p):
    with p.open("rb") as f:
        return [hashlib.file_digest(f, "sha256").hexdigest(), p.stat().st_mode & 0o777]


def check(tree, script, log):
    source(tree, script)
    with log.open("wb") as f:
        rc = subprocess.run(["sh", script], cwd=tree, stdout=f, stderr=subprocess.STDOUT, check=False).returncode
    return {"exit_code": rc, "log_sha256": fingerprint(log)[0]}


def tracked_files(root):
    return {os.fsdecode(n) for n in git(root, "ls-files", "--cached", "-z").split(b"\0") if n}


RESERVE = 256 * 1024**2


def budget(folder, needed):
    free = shutil.disk_usage(folder).free
    if free < needed + RESERVE:
        raise ValueError(f"剩余 {free} 字节，写入预计需要 {needed} 字节，需另留 {RESERVE} 字节")
    return free


def materialize(files, objects, work, legacy=None):
    for name, (digest, mode) in files.items():
        if Path(name).is_absolute() or ".." in Path(name).parts or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("快照路径或摘要不合法")
        src = source(legacy, name) if legacy else source(objects, digest)
        dest = work / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Never hard-link a writable run to the shared store.
        shutil.copyfile(src, dest)
        if fingerprint(dest)[0] != digest:
            raise ValueError(f"快照校验失败 {name}")
        dest.chmod(mode & 0o777)


def checkpoint(root, dest, script, extra):
    """Publish immutable content once, then commit one small receipt per run."""
    if dest.exists() or dest.is_symlink() or dest.parent.is_symlink():
        raise ValueError("快照已存在或路径不可用")
    if git(root, "rev-parse", "--show-prefix").strip():
        raise ValueError("请从 Git 工程根目录运行")
    head = git(root, "rev-parse", "HEAD").decode().strip()
    tracked = tracked_files(root)
    names = {n for n in tracked if os.path.lexists(root / n)}
    for value in [script, *extra]:
        if Path(value).is_absolute():
            raise ValueError("请输入相对路径")
        names.add(str(source(root, value).relative_to(root)))
    script = str(Path(script))
    if script.startswith("-"):
        raise ValueError("检查脚本名称不可用")
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    objects = dest.parent / "objects"
    if objects.is_symlink():
        raise ValueError("对象目录不能是链接")
    objects.mkdir(exist_ok=True, mode=0o700)
    files = {name: fingerprint(source(root, name)) for name in sorted(names)}
    missing = {h: root / n for n, (h, _) in files.items() if not (objects / h).exists()}
    new_bytes = sum(p.stat().st_size for p in missing.values())
    work_bytes = sum((root / n).stat().st_size for n in files)
    free = budget(objects, new_bytes + work_bytes)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)
        for digest, p in missing.items():
            tmpfile = stage / "blob"
            shutil.copyfile(p, tmpfile)
            if fingerprint(tmpfile)[0] != digest:
                raise ValueError("保存期间文件发生变化")
            tmpfile.chmod(0o400)
            try:
                os.link(tmpfile, objects / digest)
            except FileExistsError:
                new_bytes -= tmpfile.stat().st_size
            tmpfile.unlink()
        if (
            head != git(root, "rev-parse", "HEAD").decode().strip()
            or any(fingerprint(source(root, n)) != v for n, v in files.items())
            or tracked != tracked_files(root)
            or any(os.path.lexists(root / n) for n in tracked - names)
        ):
            raise ValueError("保存期间工程有变化，请在写入结束后重试")
        with tempfile.TemporaryDirectory(dir=stage) as scratch:
            materialize(files, objects, Path(scratch))
            result = check(Path(scratch), script, stage / "check.log")
        stats = {
            "new_object_bytes": new_bytes,
            "replay_bytes": work_bytes,
            "free_before": free,
            "free_after": shutil.disk_usage(objects).free,
        }
        receipt = {
            "format": 2,
            "commit": head,
            "platform": platform.platform(),
            "python": platform.python_version(),
            "files": files,
            "check": script,
            "result": result,
            "storage": stats,
        }
        (stage / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
        stage.rename(dest)
        return dict(result, storage=stats)


def storage(folder):
    if folder.is_symlink():
        raise ValueError("快照目录不能是链接")
    recent = []
    for p in sorted(folder.glob("*/receipt.json"), key=lambda p: p.stat().st_mtime)[-5:]:
        if p.parent.name.isdigit():
            stats = json.loads(source(p.parent, p.name).read_text()).get("storage", {})
            metadata = p.stat().st_size + source(p.parent, "check.log").stat().st_size
            recent.append(dict(number=p.parent.name, receipt_and_log_bytes=metadata, **stats))
    return {
        "free_bytes": shutil.disk_usage(folder.parent).free,
        "replay_free_bytes": shutil.disk_usage(tempfile.gettempdir()).free,
        "reserve_bytes": RESERVE,
        "recent": recent,
    }


def replay(snapshot, run=False, discard=False):
    if snapshot.is_symlink():
        raise ValueError("快照不能是链接")
    receipt = json.loads(source(snapshot, "receipt.json").read_text())
    if fingerprint(source(snapshot, "check.log"))[0] != receipt["result"]["log_sha256"]:
        raise ValueError("原始检查日志不匹配")
    with ExitStack() as cleanup:
        work = Path(tempfile.mkdtemp(prefix="kokoro-replay-")).resolve()
        cleanup.callback(shutil.rmtree, work)
        budget(work, receipt.get("storage", {}).get("replay_bytes", 0))
        legacy = None if receipt.get("format") == 2 else snapshot / "source"
        materialize(receipt["files"], snapshot.parent / "objects", work, legacy)
        result = {"restored": str(work), "commit": receipt["commit"], "check": receipt["check"]}
        if run:
            if receipt["check"] not in receipt["files"] or receipt["check"].startswith("-"):
                raise ValueError("未找到有效检查脚本")
            log = work.with_suffix(".log")
            cleanup.callback(log.unlink, missing_ok=True)
            current = check(work, receipt["check"], log)
            result.update(log=str(log), result=current, matches=current == receipt["result"])
        if discard:
            result.pop("restored")
            result.pop("log", None)
        else:
            cleanup.pop_all()
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("prompts", type=Path)
    save = commands.add_parser("checkpoint")
    save.add_argument("number", type=int)
    save.add_argument("--check", required=True, help="工程内可在副本中运行的 sh 脚本")
    save.add_argument("--include", action="append", default=[], help="额外输入文件，可重复")
    commands.add_parser("storage")
    restore = commands.add_parser("replay")
    restore.add_argument("--discard", action="store_true", help="验证后清理本次回放副本与日志")
    restore.add_argument("number", type=int)
    restore.add_argument("--run", action="store_true", help="在恢复副本中执行可信的检查脚本")
    args = parser.parse_args()
    root = Path.cwd()
    if args.command == "start":
        code = Path(__file__).resolve().parents[2]
        os.environ["KOKORO_CODE"] = str(code)
        sys.path.insert(0, str(code / "src"))
        from kokoro.runtime import space_dir
        from kokoro.tui.attach import api_client
        from kokoro.web.launcher import control, run_command

        prompts = {n: (args.prompts / f"{n}.md").read_text().strip() for n in ("Master", "Steward", "MasterPlus")}
        if not all(0 < len(v) < 49000 for v in prompts.values()):
            parser.error("请为三个角色分别填写提示词")
        url, _ = control(space_dir(root))
        if not url:
            with redirect_stdout(None):
                run_command(["start", "--global"])
            url, _ = control(space_dir(root))
        result = start(api_client(url, root), prompts)
        result["web"] = url.partition("/#")[0]
    else:
        folder = root.parent / (root.name + "-checkpoints")
        if args.command == "storage":
            print(json.dumps(storage(folder)))
            return 0
        if args.number < 1:
            parser.error("编号应为正整数")
        dest = folder / f"{args.number:04d}"
        if args.command == "checkpoint":
            result = checkpoint(root, dest, args.check, args.include)
        else:
            result = replay(dest, args.run, args.discard)
    print(json.dumps(result, ensure_ascii=False))
    return int(
        result.get("exit_code", 0) != 0
        or result.get("result", {}).get("exit_code", 0) != 0
        or result.get("matches") is False
    )


if __name__ == "__main__":
    sys.exit(main())
