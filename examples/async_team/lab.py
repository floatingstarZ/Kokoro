"""One-shot team launch and local project snapshots. No scheduling loop."""

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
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
    return dict(room=room, agents=team)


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
        rc = subprocess.run(["sh", script], cwd=tree, stdout=f, stderr=subprocess.STDOUT).returncode
    return dict(exit_code=rc, log_sha256=fingerprint(log)[0])


def tracked_files(root):
    return {os.fsdecode(n) for n in git(root, "ls-files", "--cached", "-z").split(b"\0") if n}


def checkpoint(root, dest, script, extra):
    """Save tracked working files (including edits and deletions) and explicit inputs."""
    if dest.exists() or dest.is_symlink() or dest.parent.is_symlink():
        raise ValueError("快照已存在，请使用新编号")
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
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)
        tree = stage / "source"
        files = {}
        for name in sorted(names):
            p = source(root, name)
            target = tree / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            files[name] = fingerprint(target)
        if (
            head != git(root, "rev-parse", "HEAD").decode().strip()
            or any(fingerprint(source(root, n)) != v for n, v in files.items())
            or tracked != tracked_files(root)
            or any(os.path.lexists(root / n) for n in tracked - names)
        ):
            raise ValueError("保存期间工程有变化，请在写入结束后重试")
        run = shutil.copytree(tree, stage / "work")
        result = check(run, script, stage / "check.log")
        shutil.rmtree(run)
        receipt = dict(
            commit=head,
            platform=platform.platform(),
            python=platform.python_version(),
            files=files,
            check=script,
            result=result,
        )
        (stage / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
        stage.rename(dest)
        return result


def replay(snapshot, run=False):
    if snapshot.is_symlink():
        raise ValueError("快照不能是链接")
    receipt = json.loads(source(snapshot, "receipt.json").read_text())
    if fingerprint(source(snapshot, "check.log"))[0] != receipt["result"]["log_sha256"]:
        raise ValueError("原始检查日志不匹配")
    with ExitStack() as cleanup:
        work = Path(tempfile.mkdtemp(prefix="kokoro-replay-")).resolve()
        cleanup.callback(shutil.rmtree, work)
        for name, expected in receipt["files"].items():
            if Path(name).is_absolute():
                raise ValueError("快照路径不合法")
            src = source(snapshot / "source", name)
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            if fingerprint(dest) != expected:
                raise ValueError(f"快照校验失败 {name}")
        result = dict(restored=str(work), commit=receipt["commit"], check=receipt["check"])
        if run:
            if receipt["check"] not in receipt["files"] or receipt["check"].startswith("-"):
                raise ValueError("未找到有效检查脚本")
            log = work.with_suffix(".log")
            current = check(work, receipt["check"], log)
            result.update(log=str(log), result=current, matches=current == receipt["result"])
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
    restore = commands.add_parser("replay")
    restore.add_argument("number", type=int)
    restore.add_argument("--run", action="store_true", help="在恢复副本中执行可信的检查脚本")
    args = parser.parse_args()
    root = Path.cwd()
    if args.command == "start":
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
        from kokoro.runtime import space_dir
        from kokoro.tui.attach import api_client
        from kokoro.web.launcher import control, run_command

        prompts = {n: (args.prompts / f"{n}.md").read_text().strip() for n in ("Master", "Steward", "MasterPlus")}
        if not all(0 < len(v) < 49000 for v in prompts.values()):
            parser.error("请为三个角色分别填写提示词")
        url, _ = control(space_dir(root))
        if not url:
            run_command(["start", "--global"])
            url, _ = control(space_dir(root))
        result = start(api_client(url, root), prompts)
    else:
        dest = root.parent / (root.name + "-checkpoints") / f"{args.number:04d}"
        if args.command == "checkpoint":
            result = checkpoint(root, dest, args.check, args.include)
        else:
            result = replay(dest, args.run)
    print(json.dumps(result, ensure_ascii=False))
    return int(
        result.get("exit_code", 0) != 0
        or result.get("result", {}).get("exit_code", 0) != 0
        or result.get("matches") is False
    )


if __name__ == "__main__":
    sys.exit(main())
