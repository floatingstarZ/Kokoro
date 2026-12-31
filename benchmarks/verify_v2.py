"""Check the pinned V2 paper export and replay two local answer receipts."""

import argparse
import tempfile
import urllib.request
from pathlib import Path

from check import HERE, LOCK, digest, download, read, require
from v2_mini import ARMS, DATA, OUT, SCORER, TRAJ, evaluate, panel

REPO = {
    "source": "github",
    "repo": "xiaowu0162/LongMemEval-V2",
    "revision": "2cc8c540bdb87fe6761629b585e727e1c4704520",
}
URL = "https://xiaowu0162.github.io/longmemeval-v2/static/data/leaderboard.json"


def inputs(fetch):
    for source, key, sha in (
        (LOCK[DATA], "trajectories.jsonl", TRAJ),
        (REPO, "evaluation/qa_eval_metrics.py", SCORER),
    ):
        path = OUT / Path(key).name
        if fetch and not path.exists():
            download(source, key, path, sha)
        require(digest(path) == sha, key)
    path = OUT.parent / "v2papers/leaderboard.json"
    locked = read(HERE / "v2-paper.lock.json")
    if fetch and not path.exists():
        path.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
            with urllib.request.urlopen(URL, timeout=60) as src:
                tmp.write(src.read())
            tmp.flush()
            require(
                digest(Path(tmp.name)) == locked["sha256"],
                "official table revised, retain original export",
            )
            path.write_bytes(Path(tmp.name).read_bytes())
    require(digest(path) == locked["sha256"], "table changed")
    results = {r["id"]: r["results"] for r in read(path)["systems"]}
    for name, entries in locked["scores"].items():
        for tier in ("small", "medium"):
            (p,) = results[name][tier]["operatingPoints"]
            require(
                p["name"] == "paper"
                and p["accuracy"] == entries["v2" + tier][0]
                and p["latency"] == entries["v2" + tier + "Sec"][0],
                "wrong official results",
            )
    print("6 paper baselines verified")


def compare(first, second):
    require(
        first.isalnum() and second.isalnum() and first != second,
        "need independent run names",
    )
    selection, gold = panel()
    lock = read(HERE / "v2-mc10.lock.json")
    for source, sha in lock["config"]["retrieval"].items():
        require(digest(HERE.parent / source) == sha, "retriever changed")
    for name in (first, second):
        require(evaluate(OUT / name, selection, gold) == lock, "run drift")
    for arm in ARMS:
        for key in selection:
            file = arm + "-" + key + ".json"
            require(
                read(OUT / first / file) == read(OUT / second / file), "response drift"
            )
    print("30 paired receipts identical")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--compare", nargs=2)
    args = parser.parse_args()
    inputs(args.fetch)
    if args.compare:
        compare(*args.compare)
