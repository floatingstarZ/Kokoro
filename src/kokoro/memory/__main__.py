"""Local-only workspace maintenance. Never accept a project or owner path via MCP."""

import argparse
import json
import os
from contextlib import closing
from pathlib import Path

from . import tune
from . import workspace as ws


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path, help="owner directory containing graph.db")
    p.add_argument(
        "action", choices=["status", "verify", "promote", "rollback", "reviews", "propose", "replay"]
    )
    p.add_argument("--home", type=Path, help="local Codex home, for explicit propose only")
    p.add_argument("--proposal", action="store_true", help="read proposal.json instead of draft.json")
    p.add_argument("--hash")
    p.add_argument("--why")
    a = p.parse_args()
    file = ws.draft(a.folder)
    if a.proposal:
        if a.action not in ("verify", "replay", "promote"):
            p.error("invalid --proposal action")
        file = file.with_name("proposal.json")
        if file.is_symlink():
            p.error("invalid proposal path")
    with closing(ws.connect(a.folder, readonly=a.action not in ("promote", "rollback", "propose"))) as db:
        if a.action == "propose":
            if not a.home or not a.home.is_dir():
                p.error("--home is required")
            from kokoro.codex.memory_io import ask

            print(json.dumps(tune.propose(db, a.folder, a.home, ask), ensure_ascii=False))
            return
        if a.action == "status":
            print(
                json.dumps(
                    dict(
                        mode=ws.meta(db, "luna_mode", "classic"),
                        current=ws.meta(db, "luna_release"),
                        draft=str(file),
                    ),
                    ensure_ascii=False,
                )
            )
            return
        if a.action == "reviews":
            for row in db.execute(
                "SELECT event,revision,phase,slot,rating,note FROM luna_review ORDER BY id DESC LIMIT 50"
            ):
                print(json.dumps(row, ensure_ascii=False))
            return
        if a.action == "rollback":
            if not a.hash:
                p.error("--hash is required")
            program = ws.release(db, a.hash)[1]
        else:
            if file.stat().st_size > 4096:
                p.error("draft too large")
            program = json.loads(file.read_text())
        if a.action == "replay":
            cases = tune.observed(db)
            print(
                json.dumps(
                    dict(current=tune.replay(cases, ws.release(db)[1]), candidate=tune.replay(cases, program))
                )
            )
            return
        if a.action == "verify":
            print(ws.verify(program))
            return
        print(ws.publish(db, program, a.hash, a.action, a.why))


if __name__ == "__main__":
    main()
