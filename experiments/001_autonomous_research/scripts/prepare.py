"""Materialise the R5 engine and a new private run without starting a model."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
REPO = LAB.parents[1]
SCENE = LAB / "scenarios/opensta"
STA = "f2b40e9b06403c02b8b22eaf7a9de2a540cd990c"
CUDD = "f54f533303640afd5dbe47a05ebeabb3066f2a25"
CUDD_SHA = "c5ccd1e7bad3a4a9148032ed1495d1791c5a98c84edc06a8c4fe67c6f3ccb168"
BASE = "7469dc80305a27fdc26b74a28aac855471247807"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(cwd, *args):
    subprocess.run(["git", *args], check=True, cwd=cwd)


def engine(path):
    # Only tracked KoKoRo files, never the operator's installed Space or skills.
    path.mkdir()
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "base.tar"
        git(REPO, "archive", "-o", archive, BASE, "src", "shared/skills/kokoro-space")
        subprocess.run(["tar", "-xf", archive, "-C", path], check=True)
    # patch(1) applies inside the isolated tree even when it lives under another checkout.
    subprocess.run(["patch", "-p1", "-s", "-i", LAB / "scripts/engine.patch"], cwd=path, check=True)
    (path / "src/kokoro/web/static/chat-usage.js").unlink()
    shutil.copy2(LAB / "scripts/pilot.py", path / "src/kokoro/core")
    shutil.copy2(LAB / "roles/common.md", path / "shared/AGENTS.md")


def reference(src, dest):
    data = json.loads(src.read_bytes())
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict) or not isinstance(data.get("conversations"), list):
        raise ValueError("Expected a single ShareGPT conversation")
    roles = {"human": "user", "gpt": "agent", "user": "user", "agent": "agent"}
    lines = ['[{"id":' + json.dumps(data.get("id", "local")) + ',"conversations":[']
    messages = data["conversations"]
    if not messages:
        raise ValueError("Empty conversation")
    for n, item in enumerate(messages, 1):
        if not isinstance(item.get("value"), str) or item.get("from") not in roles:
            raise ValueError(f"Unsupported message {n}")
        row = {"from": roles[item["from"]], "value": item["value"]}
        lines.append(
            json.dumps(row, ensure_ascii=False, separators=(",", ":")) + ("," if n < len(messages) else "")
        )
    lines.append("]}]")
    chunks = []
    start, size = 1, 0
    for i, line in enumerate(lines, 1):
        length = len(line.encode()) + 1
        if length > 30500:
            raise ValueError(f"Line {i} exceeds the reading budget, no text was truncated")
        if size + length > 30500:
            chunks.append([start, i - 1])
            start, size = i, 0
        size += length
    chunks.append([start, len(lines)])
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    dest.chmod(0o400)
    return chunks


def checkout(path, url, rev, bundle=None):
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    if bundle:
        # The original offline fixture contains just the pinned shallow commit.
        (path / ".git/shallow").write_text(rev + "\n")
        git(path, "bundle", "unbundle", bundle.resolve())
    else:
        git(path, "fetch", "--depth=1", url, rev)
    git(path, "checkout", "-q", "-B", "main", rev)
    git(path, "config", "user.name", "OpenSTA Experiment")
    git(path, "config", "user.email", "opensta@localhost")


def inputs(root, args):
    path = root / "inputs/cudd.tar.gz"
    if args.cudd:
        shutil.copyfile(args.cudd, path)
    else:
        with tempfile.TemporaryDirectory() as temp:
            checkout(Path(temp) / "cudd", "https://github.com/cuddorg/cudd.git", CUDD)
            with path.open("wb") as f:
                subprocess.run(
                    ["gzip", "-n"],
                    input=subprocess.check_output(["git", "archive", CUDD], cwd=Path(temp) / "cudd"),
                    stdout=f,
                    check=True,
                )
    if digest(path) != CUDD_SHA:
        raise ValueError("CUDD checksum mismatch")
    if args.debs:
        shutil.copytree(args.debs, root / "inputs/debs")
    if args.image:
        template = (SCENE / "sta.yaml.in").read_text()
        for k, v in {
            "IMAGE": args.image.resolve(strict=True),
            "INPUTS": root / "inputs",
            "WORKSPACE": root / "workspace",
        }.items():
            template = template.replace("@" + k + "@", json.dumps(str(v)))
        (root / "desk/sta.yaml").write_text(template)


def prepare(args):
    os.umask(0o077)
    root = args.output.resolve()
    if root.is_relative_to(REPO) and not root.is_relative_to(REPO / ".kokoro"):
        raise ValueError("Use .kokoro/experiments/ or a new directory outside the checkout")
    if root.exists():
        raise FileExistsError(f"Refusing to reuse {root}")
    if not args.engine_only and not args.reference:
        raise ValueError("Supply --reference, or use --engine-only for an offline check")
    root.mkdir(parents=True)
    for d in (
        "room",
        "home",
        "private/native",
        "private/preferences",
        "private/reference",
        "workspace",
        "workspace/replay",
        "inputs",
        "desk",
        "docs",
        ".lima",
    ):
        (root / d).mkdir(parents=True)
    engine(root / "engine")
    shutil.copytree(LAB / "roles", root / "roles")
    for src in (LAB / "scripts/lab", SCENE / "linux"):
        shutil.copy2(src, root)
    for name in (
        "control.py",
        "guide.py",
        "roles-check.py",
        "context-summary.py",
        "audit.py",
        "board.py",
        "check-first.sh",
    ):
        shutil.copy2(LAB / "scripts" / name, root / "desk")
    for p in (LAB / "tests").glob("*.*"):
        if p.name in {"webcheck.cjs", "fork_test.py"}:
            shutil.copy2(p, root / "desk")
    shutil.copy2(LAB / "scripts/config.toml", root / "private/native")
    shutil.copy2(SCENE / "AGENTS.md", root / "workspace")
    shutil.copy2(SCENE / "provision.sh", root / "desk")
    shutil.copy2(SCENE / "power-corners.sh", root / "workspace/replay")
    shutil.copy2(LAB / "docs/DESIGN.html", root / "docs")
    (root / "desk/roles.json").write_text(
        json.dumps({p.stem: digest(p) for p in (root / "roles").glob("*.md")})
    )
    (root / "desk/python").write_text(sys.executable + "\n")
    (root / "desk/port").write_text(str(args.port) + "\n")
    if args.engine_only:
        (root / "desk/OFFLINE").touch()
        return
    chunks = reference(args.reference, root / "private/reference/opensta-v40.user-agent.json")
    (root / "desk/ranges.json").write_text(json.dumps(chunks))
    checkout(root / "workspace/code", "https://github.com/The-OpenROAD-Project/OpenSTA.git", STA, args.bundle)
    inputs(root, args)
    if args.auth:
        (root / "private/native/auth.json").symlink_to(args.auth.resolve(strict=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--engine-only", action="store_true", help="no private inputs, network or models")
    for name in ("reference", "bundle", "cudd", "image", "debs", "auth"):
        p.add_argument("--" + name, type=Path)
    p.add_argument("--port", type=int, default=0, help="loopback port, 0 selects a free port")
    args = p.parse_args()
    if not 0 <= args.port <= 65535:
        p.error("Invalid port")
    prepare(args)
    print(args.output.resolve())
