"""One Markdown file per KoKoRo SID, shared across this installation's Spaces."""

import argparse
from datetime import date
import fcntl
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / "kokoro-space/scripts"))
from peers import call  # noqa: E402

ROOT = SKILLS.parent / "preferences"
if os.getenv("KOKORO_CODE") == str(SKILLS.parent.parent) and os.getenv("KOKORO_PREFERENCES"):
    ROOT = Path(os.environ["KOKORO_PREFERENCES"])
elif SKILLS.parent.name == "_defaults":
    ROOT = Path.home() / ".local/share/kokoro/preferences"


def line(value):
    if not value.strip() or len(value.splitlines()) != 1 or value != value.strip():
        raise argparse.ArgumentTypeError("请输入非空单行文本，首尾不留空白")
    return value


def main():
    parser = argparse.ArgumentParser(description="查阅共享取舍，按主题维护自己的笔记")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("mine")
    commands.add_parser("find").add_argument("term", type=line)
    update = commands.add_parser("set")
    update.add_argument("topic", type=line)
    update.add_argument("text", type=line)
    commands.add_parser("forget").add_argument("topic", type=line)
    args = parser.parse_args()
    if hasattr(args, "topic") and "*" in args.topic:
        parser.error("主题不能包含星号")

    space = call("list")
    name = space["self"]
    sid = next(a["sid"] for a in space["agents"] if a["name"] == name)
    if ROOT.is_symlink():
        raise SystemExit("偏好目录不能是符号链接")
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if args.action == "find":
        for path in sorted(ROOT.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                for entry in path.read_text(encoding="utf-8").splitlines():
                    if args.term.casefold() in entry.casefold():
                        print(f"{path.name}  {entry}")
        return

    # Tool calls from a single turn can run in parallel. Lock across atomic replacements.
    fd = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        note(args, name, sid)
    finally:
        os.close(fd)


def note(args, name, sid):
    # Keep the original file name across renames. Never use a caller-supplied author.
    matches = list(ROOT.glob(f"*--{sid}.md"))
    path = matches[0] if matches else ROOT / f"{name}--{sid}.md"
    if len(matches) > 1 or path.is_symlink():
        raise SystemExit("偏好文件重复或为符号链接，请先核对")
    rows = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    if args.action == "mine":
        print(path, *rows, sep="\n")
        return

    prefix = f"- **{args.topic}** "
    updated = [row for row in rows if not row.startswith(prefix)]
    if args.action == "set":
        updated.append(f"{prefix}{args.text} （{date.today()}）")
    elif updated == rows:
        raise SystemExit("未找到该主题，请先用 mine 核对")
    with NamedTemporaryFile("w", encoding="utf-8", dir=ROOT, delete=False) as tmp:
        tmp.write("".join(row + "\n" for row in updated))
    Path(tmp.name).replace(path)
    print(path)


if __name__ == "__main__":
    main()
