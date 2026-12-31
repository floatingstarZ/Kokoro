"""Fetch only explicitly pinned public inputs. All outputs stay in the local cache."""

import argparse
import json
import os
import socket
import sys
from functools import lru_cache

from check import CACHE, HERE, digest, download, read, require

BASE = CACHE.parents[1] / "lab"
LOCK = read(HERE / "extensions.lock.json")
P1 = ("memory-benchmarks", "graphiti", "A-mem", "LightMem")
P2 = ("SimpleMem", "hindsight", "MemOS", "RAW-RAG")
KIN = "kinmem-benchmark"
DSH = "dsh-twin-memory-retrieval-eval"
SHARE = "memory-sharing-benchmark"


def offline():
    os.environ.update(
        MEM0_TELEMETRY="false", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )

    def guard(event, args):
        if event == "socket.connect" and args[0].family in (
            socket.AF_INET,
            socket.AF_INET6,
        ):
            raise PermissionError("offline evaluation")

    sys.addaudithook(guard)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


@lru_cache(None)
def source(key, fetch=False):
    info = LOCK[key]
    folder = (BASE if info["source"] == "github" else BASE / "assets") / key
    for rel, expected in info["files"].items():
        path = folder / rel
        require(
            path.resolve() == path and path.is_relative_to(folder), "unsafe input path"
        )
        if fetch and not path.exists():
            download(info, rel, path, expected)
        require(
            path.is_file() and digest(path) == expected, f"Verify or fetch {key}/{rel}"
        )
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    if args.fetch and not args.names:
        parser.error("specify inputs or all")
    for name in LOCK if args.names in ([], ["all"]) else args.names:
        source(name, args.fetch)
        print(name, len(LOCK[name]["files"]), "OK")
