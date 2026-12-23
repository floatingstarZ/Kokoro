"""Preserve local lab sources without copying credentials, conversations or VM images."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path


def preserve(root, target):
    root = root.resolve(strict=True)
    # Keep the original notebooks and templates local. They can contain private examples.
    files = [root / name for name in ("lab", "linux", "review-stop.sh", "workspace/AGENTS.md")]
    for folder in ("roles", "docs", "engine", "workspace/replay", "workspace/docs"):
        files.extend((root / folder).rglob("*"))
    for path in (root / "desk").glob("*"):
        if path.is_symlink() or path.name.startswith("replay-"):
            continue  # Old replay directories contain full source checkouts.
        if path.is_dir():
            files.extend(path.rglob("*"))
        else:
            files.append(path)
    for folder in ("workspace/runs", "workspace/steward", "workspace/research", "workspace/shared"):
        files.extend(
            p for p in (root / folder).rglob("*") if p.suffix in {".py", ".sh", ".tcl", ".cjs", ".md"}
        )
    target.mkdir(mode=0o700)
    manifest = {}
    for p in sorted(set(files)):
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
            continue
        if p.name not in {"lab", "linux", "roles.json", "ranges.json"} and p.suffix not in {
            ".py",
            ".sh",
            ".js",
            ".css",
            ".cjs",
            ".mjs",
            ".tcl",
            ".html",
            ".md",
            ".yaml",
            ".toml",
        }:
            continue
        rel = p.relative_to(root)
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
        if dest.read_bytes() != p.read_bytes():
            raise ValueError(rel)
        manifest[str(rel)] = hashlib.sha256(dest.read_bytes()).hexdigest()
    (target / "SHA256.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(root.name, len(manifest), "files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    roots = [p.resolve(strict=True) for p in args.sources]
    if any(args.output.resolve().is_relative_to(p) for p in roots):
        parser.error("output must be outside all source labs")
    args.output.mkdir(mode=0o700, parents=True)
    for src in roots:
        preserve(src, args.output / src.name)
