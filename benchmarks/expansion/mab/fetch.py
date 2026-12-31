"""Explicit preparation only. Download public, pinned files. Never imported by replay."""

from __future__ import annotations

import argparse
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path
from zipfile import ZipFile

from .data import (
    BASE_GROUPS,
    EXTRA_GROUPS,
    LOCK,
    check,
    file_sha,
    source_file,
    verified,
)


def fetch(group, name, spec):
    target = source_file(group, name)
    if target.exists():
        verified(group, name)
        return
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        part = Path(tmp) / "download"
        with part.open("xb") as out:
            if "member" in spec:
                with ZipFile(verified("tokenizers", "punkt_tab.zip")) as archive:
                    out.write(archive.read(spec["member"]))
            else:
                url = spec.get("url") or LOCK[group]["url"] + spec.get("remote", name)
                check(url.startswith("https://"), "HTTPS required")
                with urllib.request.urlopen(url, timeout=120) as stream:
                    shutil.copyfileobj(stream, out)
        check(
            part.stat().st_size == spec["bytes"] and file_sha(part) == spec["sha256"],
            f"download checksum mismatch: {group}/{name}",
        )
        os.link(part, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--research", action="store_true", help="also retrieve papers, comparison code and MQuAKE"
    )
    args = parser.parse_args()
    os.umask(0o077)
    for group in BASE_GROUPS + (EXTRA_GROUPS if args.research else ()):
        for name, spec in LOCK[group]["files"].items():
            fetch(group, name, spec)
        print(f"{group} verified")


if __name__ == "__main__":
    main()
