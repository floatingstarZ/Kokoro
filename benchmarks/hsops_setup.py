"""Download only public, pinned inputs. Reuse local Git blobs where possible."""

import concurrent.futures as f
import hashlib
import json
import os
import subprocess
import urllib.request as req
from pathlib import Path

os.umask(0o077)
D = Path(__file__).resolve().parents[1] / ".kokoro/benchmarks/hsops"
D.mkdir(exist_ok=True, parents=True)
os.chdir(D)
refs = {
    "hs": ("hindsight", "7b46a07c82f997903230f0fb33deafe9dfd2e22b"),
    "sde": ("hindsight-datasets", "afcce15c1f608242e28e48832c301f39c5aed708"),
    "amb": ("agent-memory-benchmark", "28b644bd4dd653c0207c7507280439390c829155"),
    "board": ("hindsight-benchmarks", "9d57668098cd50ced573de108d3218f6641ae752"),
}


def load(url):
    for i in range(3):
        try:
            with req.urlopen(url, timeout=45) as r:
                return r.read()
        except OSError:
            if i == 2:
                raise


def get(t):
    name, row = t
    k = row["path"]
    if name == "sde":
        loc = Path("amb/sdebench/datasets") / k
    elif name == "board":
        loc = Path(k).name
        loc = Path(loc)
    else:
        loc = Path(name) / k
    loc.parent.mkdir(exist_ok=True, parents=True)

    def check(b):
        return (
            hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()
            == row["sha"]
        )

    if loc.exists():
        if not check(loc.read_bytes()):
            raise ValueError("Changed input " + str(loc))
        return
    if k.startswith("outputs/sdebench/"):
        old = Path("../hindsight-review") / (k.split("/")[2] + ".gz")
        if old.is_file() and check(old.read_bytes()):
            loc.write_bytes(old.read_bytes())
            return
    repo, ref = refs[name]
    b = load(
        "https://raw.githubusercontent.com/hindsightai/" + repo + "/" + ref + "/" + k
    )
    if not check(b):
        raise ValueError(k)
    loc.write_bytes(b)


targets = []
for k, (repo, ref) in refs.items():
    path = Path(k + ".json")
    if not path.exists():
        path.write_bytes(
            load(
                "https://api.github.com/repos/hindsightai/"
                + repo
                + "/git/trees/"
                + ref
                + "?recursive=1"
            )
        )
    tree = json.loads(path.read_bytes())
    assert tree["sha"] == ref and not tree["truncated"]
    for r in tree["tree"]:
        p = r["path"]
        if r["type"] != "blob":
            continue
        if (
            k == "sde"
            or (
                k == "board"
                and p.startswith("visualizer/lib/")
                and p.split("/")[-1]
                in (
                    "results.json",
                    "eval-structure.json",
                    "coding-agents.json",
                    "conversations.json",
                )
            )
            or p.startswith(
                (
                    "hindsight-system-evals/",
                    ".gitmodules",
                    "sdebench/",
                    "outputs/locomo-fixed/",
                )
            )
            or (
                p.startswith("outputs/sdebench/")
                and "codex-" in p
                and p.endswith(".gz")
            )
        ):
            targets.append((k, r))
with f.ThreadPoolExecutor(8) as ex:
    list(ex.map(get, targets))
Path("board.commit").write_text(refs["board"][1])
if not Path("boltons").exists():
    subprocess.run(
        ["git", "clone", "https://github.com/vectorize-io/boltons.git", "boltons"],
        check=True,
    )
subprocess.run(
    [
        "git",
        "-C",
        "boltons",
        "cat-file",
        "-e",
        "979fa9b613fa8c0a455ae16ea6f2ec91c11ecafe^{commit}",
    ],
    check=True,
)
print("Verified", len(targets), "Git blobs")
