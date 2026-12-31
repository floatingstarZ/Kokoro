"""Package the verified, local file-memory results and method notes into a portable HTML release.

Reads only public aggregate exports and three allow-listed examples. No experiment
modules, network calls, or inference. Source text and raw answers stay local.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parents[1]
GUIDE = Path(__file__).with_name("memory_methods.tsv")
SUITES = ("long", "locomo", "replay", "beam", "life", "meme", "mab")
FIELDS = (
    "mean_total_with_judge_tokens",
    "response_p95_seconds",
    "search_calls",
    "mean_visible_tokens",
)
FIRST = "FileSearch-fs900-final1"
SECOND = "FileSearch-fs2-y528"
HISTORY = {
    "none",
    "workspace",
    "mem0",
    "rawrag",
    "native",
    "dense15",
    "upstream",
    "public",
}
PREFIX = '    <script type="application/json" id="memoryMethods">'
SUFFIX = "</script>"


def verify(path, expected, message):
    if path != expected:
        raise ValueError(f"{message}: {path!r} != {expected!r}")


def load(path):
    return json.loads(path.read_bytes())


def check_export(folder, tag):
    index = folder / (tag + ".sha256")
    files = {}
    for line in index.read_text().splitlines():
        hashed, name = line.split("  ")
        if Path(name).name != name or not name.startswith(tag):
            raise ValueError(name)
        verify(hashlib.sha256((folder / name).read_bytes()).hexdigest(), hashed, name)
        files[name] = hashed
    return files


def case_rows(root, first, last):
    # Include only evidence presence, counts and the verified outcome class.
    scenarios = [
        ("age", "long__c18a7dc8", [299, 392], first),
        ("day", "long__ce6d2d27", [9, 190, 199], first),
        ("gift", "locomo__conv-48_q57", [403], last),
    ]
    output = {}
    for slug, qid, targets, methods in scenarios:
        output[slug] = {}
        for arm in sorted(methods):
            folder = (
                root / "v2/studies/Y528/arms" / arm
                if slug == "gift"
                else root / "experiments" / arm / "test"
            )
            a = load(folder / "answers.json")["rows"][qid]
            g = load(folder / "scores.json")["rows"][qid]
            e = load(folder / "evidence" / (qid + ".json"))
            verify(
                hashlib.sha256(
                    json.dumps(
                        e, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                    ).encode()
                ).hexdigest(),
                a["context"],
                f"{slug}/{arm} context",
            )
            verify(g["reader"], a["key"], f"{slug}/{arm} reader")
            verify(a["memory"], e["memory_tokens"], "memory")
            ids = [i for i in targets if i in e["trace"]["ids"]]
            verdict = int(g["score"])
            answer = a["answer"].lower()
            if slug == "age":
                label = "7 岁" if verdict else "信息不足"
                assert ("7" in answer) if verdict else "determine" in answer
            elif slug == "day":
                assert ("friday" if verdict else "thursday") in answer
                label = "周五" if verdict else "周四"
                if "which day" in answer:
                    label = "提及周四及周五，追问确认"
                elif "thursday" in answer and verdict:
                    label = "提及两天，采用周五"
            else:
                label = "8 月 17 日" if verdict else "9 月 17 日"
                assert ("august" if verdict else "september") in answer
            output[slug][arm] = [a["memory"], len(a["calls"]), ids, label, verdict]
    return output


def row(n, scores, costs):
    vals = [scores.get(k) for k in SUITES]
    core = fmean(vals[:5]) if None not in vals[:5] else None
    if core is not None:
        assert abs(core - scores["core"]) < 0.000002
    return {"n": n, "mi": scores.get("core"), "scores": vals, "costs": costs}


def entry(n, scores, fees):
    return row(n, scores, [fees.get(x) for x in ("tokens", "p95", "search", "memory")])


def dataset_sources(root):
    """Public locations only. Keep raw corpora outside the release."""
    b = root / "benchmarks"
    rev = "9905feb48f7f0a820629ac06a88b75ecfef77b7f"
    amb = "https://github.com/hindsightai/agent-memory-benchmark"
    assert f'SHA = "{rev}"' in (b / "codex_amb.py").read_text()
    sample = load(b / "mini700.lock.json")["panels"]
    names = [
        "LongMemEval-S",
        "LoCoMo 10",
        "PersonaMem 32K",
        "BEAM 100K",
        "LifeBench EN",
    ]
    sources = {}
    for key, name in zip(SUITES[:5], names):
        files = sample[key]["refs"][:2]
        folder = Path(files[0]["path"]).parent
        assert [Path(f["path"]).name for f in files] == [
            "queries.json.gz",
            "documents.json.gz",
        ]
        assert all(Path(f["path"]).parent == folder for f in files)
        sources[key] = {
            "name": name,
            "revision": rev,
            "n": 140,
            "url": f"{amb}/tree/{rev}/{folder}",
            "files": [
                {
                    "name": Path(f["path"]).name,
                    "url": f"{amb}/blob/{rev}/" + f["path"],
                    "sha256": f["sha256"],
                }
                for f in files
            ],
        }
    memes = load(b / "expansion/meme/sources.lock.json")
    meme = memes["sources"][memes["default"]["revision"]]
    mab = load(b / "expansion/mab/sources.lock.json")["dataset"]
    for key, name, n, meta in (
        ("meme", "MEME v1.1 · 32K", 144, meme),
        ("mab", "MemoryAgentBench", 56, mab),
    ):
        revision = meta["revision"]
        host = "https://huggingface.co/datasets/"
        h = host + meta["repo"].removeprefix(host)
        assert h.count("https://") == 1 and h.count("/") == 5
        files = [
            f
            for f in meta["files"]
            if f.endswith(".parquet") or f == "meme_filler32k.json"
        ]
        assert len(files) == (1 if key == "meme" else 4)
        sources[key] = {
            "name": name,
            "n": n,
            "revision": revision,
            "url": f"{h}/tree/{revision}",
            "files": [
                {
                    "name": f.split("/")[-1],
                    "url": f"{h}/resolve/{revision}/{f}",
                    "sha256": meta["files"][f]["sha256"],
                }
                for f in files
            ],
        }
    sde = "afcce15c1f608242e28e48832c301f39c5aed708"
    assert sde in (b / "hsops_setup.py").read_text()
    sources["sde"] = {
        "name": "SDE-Bench · 独立编码任务",
        "n": 61,
        "revision": sde,
        "url": "https://github.com/hindsightai/hindsight-datasets/tree/" + sde,
        "files": [],
    }
    return sources


def make(root):
    notes = root / "research/memory/Notes"
    hashes = {**check_export(notes, FIRST), **check_export(notes, SECOND)}
    assert FIRST + ".csv" in hashes and SECOND + ".json" in hashes
    panels = {}
    with (notes / (FIRST + ".csv")).open(encoding="utf-8-sig") as csvfile:
        for rec in csv.DictReader(csvfile):
            arm, panel = rec["method"], rec["sample"]
            if arm == "public":
                continue
            methods = panels.setdefault(panel, {})
            assert arm not in methods

            def num(name, record=rec):
                return float(record[name]) if record[name] else None

            methods[arm] = row(
                int(rec["questions"]),
                dict(core=num("core_index"), **{s: num(s) for s in SUITES}),
                [num(x) for x in FIELDS],
            )
    first = set(panels["all"]) - HISTORY
    assert first == set(panels["test"]) - HISTORY == set(panels["confirm"])
    assert len(first) == 16 and len(set(panels["dev"]) - HISTORY) == 38
    v2 = load(notes / (SECOND + ".json"))
    groups = dict(v2["screen"])
    for lab, panel in v2["panels"].items():
        groups[lab] = panel["methods"]
    for name, methods in groups.items():
        panels[name] = {
            a: entry(r["n"], r["scores"], r["costs"]) for a, r in methods.items()
        }
    assert set(panels["Y528"]) == {"Index", "Ask", "Flex", "FlexF", "W2"}
    z = v2["z"]
    scopes = z["suites"]
    assert scopes["replay"]["n"] == 0
    panels["Z200"] = {
        "W2std": row(
            200,
            dict(core=z["local_core"], **{k: v["file_all"] for k, v in scopes.items()}),
            [],
        ),
        "HReplay": row(160, {k: v["archive"] for k, v in scopes.items() if v["n"]}, []),
    }
    win = v2["window"]
    panels["Window45"] = {}
    for name, arm in win["methods"].items():
        name = {"agent": "WindowAgent", "program": "WindowRule"}.get(name, name)
        scores = {s: sub["grade"] for s, sub in arm["by"].items()}
        panels["Window45"][name] = entry(
            45, dict(core=arm["macro"]["grade"], **scores), arm["fees"]
        )
    with GUIDE.open() as f:
        records = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    cards = {}
    for item in records:
        arm = item.pop("id")
        assert arm not in cards and None not in item and all(item.values()), arm
        assert len(item["steps"].split("｜")) == 3, arm
        for name in item["code"].split():
            assert (root / "benchmarks/filesearch" / name).is_file(), name
        cards[arm] = item
    for name, card in cards.items():
        assert card["compare"] in cards, (name, card["compare"])
    studied = set.union(*(set(v) for v in panels.values())) - HISTORY
    verify(studied | {"TrackB"}, set(cards), "missing or unmeasured file methods")
    verify(
        set(panels["confirm"]),
        {k for k, v in cards.items() if v["stage"] == "正式"},
        "formal roster",
    )
    return {
        "datasets": dataset_sources(root),
        "panels": panels,
        "cards": cards,
        "examples": case_rows(
            root / ".kokoro/benchmarks/fs-search", first, panels["Y528"]
        ),
        "inputs": {n: hashes[n] for n in (FIRST + ".csv", SECOND + ".json")},
    }


def render(doc, data):
    content = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", "\\u003c")
    if any(
        key in content
        for key in ("/Users/", "threadId", "raw/request", "Bearer ", "api_key")
    ):
        raise ValueError("local field in export")
    tag = PREFIX + content + SUFFIX
    if PREFIX not in doc:
        return doc.replace("  </head>", tag + "\n  </head>", 1)
    before, end = doc.split(PREFIX)
    return before + tag + end.split(SUFFIX, 1)[1]


def main():
    assert __debug__
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--html", type=Path)
    p.add_argument(
        "--write", action="store_true", help="write only the embedded data element"
    )
    opt = p.parse_args()
    path = opt.html or opt.root / "benchmarks/leaderboard/index.html"
    data = make(opt.root)
    original = path.read_text()
    new = render(original, data)
    assert new.count(PREFIX) == 1
    if opt.write:
        path.write_text(new)
    else:
        assert original == new, "rebuild the memoryMethods data element"
    print(
        len(data["cards"]),
        "profiles,",
        sum(len(r) for r in data["examples"].values()),
        "sanitized example traces",
    )


if __name__ == "__main__":
    main()
