"""Clipboard and drop uploads. Only an absolute local path enters a draft."""

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote

from kokoro.runtime import space_dir

MAX_SIZE = 32 * 1024 * 1024


def save_attachment(cwd, headers, stream):
    if unquote(headers.get("X-KoKoRo-Cwd", "")) != str(cwd):
        raise ValueError("工作目录已切换，请重新打开对应 Space")
    length = headers.get("Content-Length", "")
    if not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_SIZE or headers.get("Transfer-Encoding"):
        raise ValueError("单个文件最大 32 MiB")
    # Use a private, unique directory so identical names cannot overwrite one another.
    name = unquote(headers.get("X-KoKoRo-Name", ""), errors="strict")
    if not name or name in (".", "..") or re.search(r"[/\\\x00-\x1f\x7f]", name) or len(os.fsencode(name)) > 255:
        raise ValueError("文件名无效或过长")
    root = space_dir(cwd) / "attachments"
    root.mkdir(mode=0o700, exist_ok=True)
    if root.resolve() != root:
        raise ValueError("附件目录不能是符号链接")
    folder = Path(tempfile.mkdtemp(dir=root, prefix="paste-"))
    path = folder / name
    try:
        with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as dest:
            left = int(length)
            while left:
                chunk = stream.read(min(left, 128 * 1024))
                if not chunk:
                    raise ValueError("文件接收不完整，请重新粘贴")
                dest.write(chunk)
                left -= len(chunk)
    except Exception:
        path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return str(path)
