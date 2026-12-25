"""Replay identical model-written queries against both private indexes, offline."""

import argparse
import json
import tempfile
from pathlib import Path

from luna_trial import CASES, Memory, setup
from native_paraphrase import expand


def compare(aliases, queries):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = setup(root)
        for expanded in (False, True):
            if expanded:
                expand(root, docs, aliases)
            with Memory(root, "b" * 32, "书稿") as mem:
                hits = []
                for n, query in queries:
                    keys = mem.candidates(query)
                    hits.append((n, set(CASES[n - 1][3]) <= set(keys)))
                yield hits


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("aliases", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    aliases = json.loads(args.aliases.read_text())["aliases"]
    for folder in args.runs:
        queries = []
        for n, case in enumerate(CASES, 1):
            if case[0] == "转述":
                row = json.loads((folder / f"{n}.json").read_text())
                (query,) = row["queries"]
                queries.append((n, query["query"]))
        baseline, expanded = compare(aliases, queries)
        print(folder.name, "original", baseline, "expanded", expanded)


if __name__ == "__main__":
    main()
