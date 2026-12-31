"""Bind this worktree's research catalogue to its Memory owner, without changing agent mode."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("enable", "disable", "status"))
    parser.add_argument("--retire", type=int, nargs="+", default=[])
    parser.add_argument("--restore", type=int, nargs="+", default=[])
    args = parser.parse_args()
    if args.action != "enable" and (args.retire or args.restore):
        parser.error("retire/restore require enable")
    space = ROOT / ".kokoro"
    manifest = json.loads((space / "shared/agents/Memory/manifest.json").read_text())
    sid = manifest["sid"]
    if manifest["name"] != "Memory" or not re.fullmatch("[a-f0-9]{32}", sid):
        raise SystemExit("Unexpected owner")
    folder = space / "state/memory" / sid
    file = folder / "research.json"
    graph = folder / "graph.db"
    if file.resolve() != file or graph.resolve() != graph:
        raise SystemExit("Unexpected path")
    config = {"sid": sid, "space": (space / "id").read_text().strip(), "retired": {}}
    if file.exists():
        saved = json.loads(file.read_text())
        if any(config[key] != saved[key] for key in ("sid", "space")):
            raise SystemExit("Profile belongs to another Space")
        config = saved
    with closing(sqlite3.connect(graph.as_uri() + "?mode=ro", uri=True)) as db:
        mode = db.execute("SELECT value FROM meta WHERE key='luna_mode'").fetchone()
        for key in args.retire:
            row = db.execute(
                "SELECT kind,source,substr(body,1,6000) FROM node WHERE id=?", (key,)
            ).fetchone()
            if not row or not (
                row[0] in ("B", "I") or row[1] in ("本体终答", "历史答复")
            ):
                raise SystemExit(f"Cannot retire #{key}")
            config["retired"][str(key)] = hashlib.sha256(row[2].encode()).hexdigest()
        for key in args.restore:
            config["retired"].pop(str(key), None)
    if args.action == "enable":
        if not (ROOT / "research/memory/Notes/ToolMemory/decisions.jsonl").is_file():
            raise SystemExit("Missing local journal")
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as f:
            json.dump(config, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, file)
    if args.action == "disable":
        file.unlink(missing_ok=True)
    print(
        "Mode",
        mode[0] if mode else "classic",
        "· library",
        file.exists(),
        "· retired",
        len(config["retired"]) if file.exists() else 0,
    )


if __name__ == "__main__":
    main()
