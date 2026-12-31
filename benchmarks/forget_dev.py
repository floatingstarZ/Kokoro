"""Opt-in rerun of pinned AgentForgetBench synthetic dev programs (CPU, symbolic)."""

import os
import runpy
import sys
import tarfile
import tempfile
from pathlib import Path

from check import LOCK, read, require
from lab_sources import BASE, offline
from mini import fingerprint
from panels import load

WORLDS = ("api", "factual", "remap")


def main():
    offline()
    out = BASE / "lifecycle/replay"
    out.mkdir(parents=True, exist_ok=True)
    prefix = "agentforgetbench-" + LOCK["forget"]["revision"]
    with (
        tempfile.TemporaryDirectory() as tmp,
        tarfile.open(load("forget") / "release.tar.gz") as arc,
    ):
        for f in arc:
            if not f.isfile():
                continue
            rel = Path(f.name).relative_to(prefix)
            require(
                not rel.is_absolute() and ".." not in rel.parts, "unsafe archive member"
            )
            if not (
                rel.parts[0] == "agentforgetbench"
                and rel.suffix == ".py"
                or str(rel) == "scripts/run_eval.py"
                or rel.parent == Path("benchmarks/synthetic")
                and rel.name.endswith("_dev.json")
            ):
                continue
            dest = Path(tmp) / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(arc.extractfile(f).read())
        os.chdir(tmp)
        os.environ.clear()
        for world in WORLDS:
            p = out / (world + ".json")
            config = Path("benchmarks/synthetic") / (world + "_dev.json")
            inputs = read(config)
            sys.argv = [
                "scripts/run_eval.py",
                "--config",
                str(config),
                "--answerer",
                "symbolic",
                "--out",
                str(p),
            ]
            p.unlink(missing_ok=True)
            try:
                runpy.run_path(sys.argv[0], run_name="__main__")
            except SystemExit as exc:
                require(not exc.code, "upstream error")
            rows = read(p)
            require(
                len(rows) == 15
                and {(r["seed"], r["policy"]) for r in rows}
                == {(s, m) for s in inputs["seeds"] for m in inputs["policies"]},
                "world coverage",
            )
            require(
                all(
                    r["action_space_version"] == 1 and r["granularity"] == "token"
                    for r in rows
                ),
                "version drift",
            )
            print(world, len(rows), fingerprint([r["metrics"] for r in rows]))


if __name__ == "__main__":
    main()
