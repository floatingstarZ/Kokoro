"""Verify a KoKoRo benchmark snapshot locally. Fetch missing public files only on request."""

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
import urllib.request
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / ".kokoro/benchmarks/data/2026-12"
LOCK = json.loads((HERE / "2026-12.lock.json").read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8") as src:
        for line in src:
            if line.strip() and not line.startswith("#"):
                yield json.loads(line)


def download(entry, rel, target, expected):
    repo, rev = entry["repo"], entry["revision"]
    require(re.fullmatch("[0-9a-f]{40}", rev), "unpinned revision")
    url = {
        "hf": f"https://huggingface.co/datasets/{repo}/resolve/{rev}/{rel}",
        "model": f"https://huggingface.co/{repo}/resolve/{rev}/{rel}",
        "github": f"https://raw.githubusercontent.com/{repo}/{rev}/{rel}",
        "archive": f"https://codeload.github.com/{repo}/tar.gz/{rev}",
    }[entry["source"]]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as dst:
        temp = Path(dst.name)
        try:
            with urllib.request.urlopen(url, timeout=90) as src:
                shutil.copyfileobj(src, dst)
            dst.close()
            require(digest(temp) == expected, f"unexpected content for {rel}")
            os.link(temp, target)
        finally:
            temp.unlink(missing_ok=True)


def verify_files(key, entry, fetch):
    for rel, expected in entry["files"].items():
        path = CACHE / key / rel
        require(
            path.resolve() == path and path.is_relative_to(CACHE / key),
            "unsafe cache path",
        )
        if not path.exists() and fetch:
            download(entry, rel, path, expected)
        require(path.is_file(), f"{key}/{rel} missing, use --fetch {key}")
        require(digest(path) == expected, f"{key}/{rel} changed")


def check_forget(root):
    prefix = f"agentforgetbench-{LOCK['forget']['revision']}/"
    with tarfile.open(root / "release.tar.gz") as bundle:
        manifest = bundle.extractfile(prefix + "benchmarks/MANIFEST.sha256")
        count = 0
        for line in manifest.read().decode().splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            mode, expected, rel = line.split(maxsplit=2)
            require(mode in {"file", "uncompressed"}, mode)
            with bundle.extractfile(prefix + rel) as src:
                body = gzip.GzipFile(fileobj=src) if mode == "uncompressed" else src
                require(
                    hashlib.file_digest(body, "sha256").hexdigest() == expected, rel
                )
            count += 1
        require(count == 67, "AgentForgetBench manifest")
    return "67 upstream checksums"


def check(key, root):
    if key == "referent":
        folder = root / "data/probes/main"
        manifest = read(folder / "manifest.json")
        for name in ("bases.jsonl", "histories.jsonl"):
            require(digest(folder / name) == manifest["sha256"][name], name)
        bases = [x["base_id"] for x in rows(folder / "bases.jsonl")]
        ids = Counter(
            (r["base_id"], r["wording"]) for r in rows(folder / "histories.jsonl")
        )
        require(len(set(bases)) == len(bases) == 170, "bases")
        require(
            ids == Counter((i, w) for i in bases for w in ("relative", "explicit")),
            "twins",
        )
        return "170 matched pairs / 340 histories"
    if key == "cognoscenti":
        folder = root / "datasets/generated/team-seed-0"
        items = list(rows(folder / "items.jsonl"))
        seen, asked = set(), set()
        for r in rows(folder / "stream.jsonl"):
            if r["kind"] == "event":
                seen.add(r["id"])
            else:
                require(set(r["gold_event_ids"]) <= seen, "unseen evidence")
                asked.add(r["id"])
        require(len(seen) == 202 and len(asked) == len(items) == 64, "stream")
        require(asked == {r["question_id"] for r in items}, "question ids")
        return "202 events / 64 questions (team seed 0)"
    if key == "dc-retail":
        folder = root / "retaildesk"
        pairs = list(rows(folder / "retaildesk_release_mem.jsonl"))
        ids = {r["pair_id"] for r in pairs}
        require(len(ids) == len(pairs) == 100, "retail pairs")
        for r in pairs:
            require(
                not set(r["answers_a"]) & set(r["answers_b"]), "overlapping decisions"
            )
        for kind in ("arms", "probes"):
            data = rows(folder / f"retaildesk_release_{kind}.jsonl")
            require(
                Counter((r["pair_id"], r["arm"]) for r in data)
                == Counter((i, arm) for i in ids for arm in ("A", "B")),
                kind,
            )
        return "100 RetailDesk pairs / 200 L1 and 200 L2 rows"
    if key == "groupassist":
        folder = root / "dataset"
        for name, expected in read(folder / "dataset_meta.json")["sha256"].items():
            require(LOCK[key]["files"].get("dataset/" + name) == expected, name)
        cutoffs = read(folder / "cutoffs.json")
        contexts = read(folder / "contexts.json")
        items = list(rows(folder / "items.jsonl"))
        require(
            len(contexts) == 50 and len(items) == len(cutoffs) == 2395, "group counts"
        )
        require({i["iid"] for i in items} == set(cutoffs), "cutoff coverage")
        for item in items:
            require(
                item["group"] in contexts and item["cut_idx"] == cutoffs[item["iid"]],
                "cutoff",
            )
        return "50 groups / 2395 cutoff checks"
    if key == "forget":
        return check_forget(root)
    if key == "drift":
        for panel in ("tax", "airline-v2"):
            data = read(root / f"benchmarks/rulearena-{panel}/frozen/tasks.json")
            require(sum(t["split"] == "C" for t in data) == 120, panel)
        return "2 RuleArena C splits x 120 tasks"
    if key == "namr":
        folder = root / "data/namr_bench/v1"
        splits = read(folder / "manifest.json")["files"]
        total = 0
        for name, info in splits.items():
            path = folder / (name + ".jsonl")
            require(digest(path) == info["sha256"], name)
            count = sum(1 for _ in rows(path))
            require(count == info["n_episodes"], name)
            total += count
        require(len(splits) == 11 and total == 1664, "NAMR v1")
        return "11 splits / 1664 episodes"
    if key == "longmemeval-s":
        data = read(root / "longmemeval_s_cleaned.json")
        ids = {r["question_id"] for r in data}
        require(len(ids) == len(data) == 500, "LongMemEval-S")
        panel = read(HERE.parent / "experiments/003_luna_memory/panel.json")
        require(len(set(panel)) == 34 and set(panel) <= ids, "003 overlap")
        return "500 questions / 34 known regression IDs"
    if key == "longmemeval-v2":
        ids = [r["id"] for r in rows(root / "questions.jsonl")]
        require(
            len(ids) == 451
            and set(ids) == set(read(root / "haystacks/lme_v2_small.json")),
            "v2",
        )
        return "451 question IDs only, trajectories and images excluded"
    raise ValueError(key)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--fetch",
        action="store_true",
        help="fetch only missing files of explicit suites",
    )
    cli.add_argument("suites", nargs="*", help=", ".join(LOCK))
    args = cli.parse_args()
    if args.fetch and not args.suites:
        cli.error("--fetch requires explicit suite names")
    if set(args.suites) - LOCK.keys():
        cli.error("unknown suite")
    for key in args.suites or LOCK:
        verify_files(key, LOCK[key], args.fetch)
        print(key, "OK", check(key, CACHE / key))


if __name__ == "__main__":
    main()
