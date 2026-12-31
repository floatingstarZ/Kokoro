"""Freeze/recheck the incremental Mini900 sample. No network or model calls."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from .mab import replay as mab
from .mab.data import read
from .meme import adapter as meme
from .meme.scoring import reader_requests
from .meme.sources import audit_items, encode, episodes, require, save, sha

HERE = Path(__file__).resolve().parent
LOCK = HERE / "mini900.lock.json"
ROOT = meme.CACHE / "mini900-v1"
MAB = "mini900-v1"
SEED = MAB + "/meme/"


class Probe:
    """Exercise the blind data boundary with a deterministic local word lookup."""

    def reset(self):
        self.rows = []

    def add(self, text):
        self.rows.append((set(re.findall(r"\w+", text.casefold())), text))

    def ingest_session(self, session):
        for msg in session["conversation"]:
            self.add(msg["content"])

    def finalize_ingest(self):
        require(self.rows, "empty store")

    def retrieve(self, query):
        wanted = set(re.findall(r"\w+", query.casefold()))
        return max(self.rows, key=lambda r: len(wanted & r[0]))[1]


def prepare_meme(verify):
    excluded = {r["episode"] for r in audit_items()}
    eligible = [e for e in episodes() if e["episode_id"] not in excluded]
    chosen = []
    for domain, quotas in (
        ("personal_life", (3, 2, 1)),
        ("software_project", (1, 2, 3)),
    ):
        for size, quota in enumerate(quotas, 6):
            pool = [
                e
                for e in eligible
                if e["domain"] == domain
                and len(e["after_questions"]["questions"]) == size
            ]
            require(len(pool) >= quota, "insufficient episodes")
            chosen.extend(
                sorted(pool, key=lambda e: sha((SEED + e["episode_id"]).encode()))[
                    :quota
                ]
            )
    rev = meme.LOCK["sources"]["v1.1"]["revision"]
    driver, key = meme.project(chosen, namespace=[rev, "filler32k", SEED])
    require(len(driver.blind) == 144 and len(driver.history) == 24, "wrong MEME split")
    files = driver.files()
    manifest = {
        "ids": sorted(driver.blind),
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    files["manifest.json"] = encode(manifest)
    for name, data in files.items():
        save(ROOT / "driver" / name, data, verify=verify)
    save(ROOT / "private/gold.json", encode(key), verify=verify)
    receipt = sha(files["manifest.json"])
    blind = meme.load_driver(ROOT / "driver", expected=receipt)
    contexts = blind.replay(Probe())
    jobs = reader_requests(blind.blind, contexts)
    require(len(jobs) == 144 and all(contexts.values()), "MEME preflight failed")
    tasks = Counter(r["task"] for r in key.values() if r["phase"] == "after")
    require(len(tasks) == 6 and sum(tasks.values()) == 84, "missing tasks")
    return dict(
        revision=rev,
        variant="filler32k",
        seed=SEED,
        episodes=[e["episode_id"] for e in chosen],
        driver=receipt,
        gold=sha(encode(key)),
        questions=len(jobs),
        after=tasks,
        before=60,
        probe=sha(encode(jobs)),
    )


def prepare_mab(verify):
    def positions(seed, n):
        return set(map(tuple, mab.select(seed, n)["locations"]))

    dev = positions("qa-only", 1) | positions("mab-wiring-v1", 2)
    for i in range(1000):
        seed = f"{MAB}/mab/{i}"
        loc = positions(seed, 4)
        if not loc & dev:
            break
    else:
        raise ValueError("no disjoint seed")
    path = mab.panel_path(MAB)
    if not verify and not path.exists():
        mab.pilot(MAB, seed, 4, "asof")
    result = mab.verify_panel(path, rebuild=verify)
    plan = read(path / "private/selection.json")
    require(plan == mab.select(seed, 4) and result["profile"] == "asof", "wrong panel")
    require(len(loc) == 56 and result["questions"] == 56, "wrong MAB count")
    probe = Probe()
    contexts = {}
    for e in mab.replay(path / "blind", result["sample"]):
        if e["op"] == "reset":
            probe.reset()
        elif e["op"] == "write":
            probe.add(e["content"])
        elif e["op"] == "query":
            text = probe.retrieve(e["retrieval"])
            require(text and e["retrieval"] in e["query"], "MAB preflight failed")
            contexts[e["id"]] = sha(encode([text, e["query"]]))
    require(len(contexts) == 56, "incomplete MAB replay")
    return dict(
        revision=plan["release"],
        seed=seed,
        profile=result["profile"],
        histories=len(result["histories"]),
        questions=len(loc),
        sources=len(plan["eligible"]),
        quota=4,
        driver=result["sample"],
        gold=result["files"]["private/key.json"],
        probe=sha(encode(contexts)),
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare", action="store_true", help="materialize missing files once"
    )
    args = parser.parse_args()
    old = HERE.parent / "mini700.lock.json"
    panels = json.loads(old.read_bytes())["panels"]
    require(
        len(panels) == 5 and all(len(set(v["ids"])) == 140 for v in panels.values()),
        "core drift",
    )
    record = dict(
        name="Mini900",
        version=1,
        core=sha(old.read_bytes()),
        meme=prepare_meme(not args.prepare),
        mab=prepare_mab(not args.prepare),
    )
    data = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.prepare and not LOCK.exists():
        with LOCK.open("x") as f:
            f.write(data)
    require(LOCK.read_text() == data, "sample drift")
    print(data)


if __name__ == "__main__":
    main()
