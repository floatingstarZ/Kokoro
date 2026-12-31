"""Content-addressed, local evidence for the HTML table. No model calls."""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from check import HERE, digest, read, require

CACHE = HERE.parent / ".kokoro/benchmarks"
STORE = CACHE / "records/evidence"


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def keep(file, sha, write):
    folder = STORE / "objects"
    dest = folder / sha
    if write and not dest.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder) as f:
            with file.open("rb") as src:
                shutil.copyfileobj(src, f)
            f.flush()
            require(digest(Path(f.name)) == sha, "input changed during capture")
            try:
                os.link(f.name, dest)
            except FileExistsError:
                pass
    require(
        not dest.is_symlink() and dest.is_file() and digest(dest) == sha,
        f"missing or changed evidence {sha}",
    )


def capture(board, status, write):
    """Snapshot existing receipts. Do not infer historical environments from the current host."""
    scores = board["scores"]
    index = {}
    covered = set()
    r1, r2, d1, d2 = board["runs"]
    mini = Path(status["mini"]).name
    recent = Path(
        next(s for s in status["steps"] if s["name"] == "verify_recent")["args"][0]
    ).name
    p0 = {"Workspace", "BM25", "Classic"}
    main = set(board["groups"]) - p0
    a = "sAll sAny lAll lAny"
    b = "kAll kAny dsh"

    def add(key, name, methods, metrics, sample, command, scope, paths, source):
        cols = set(metrics.split())
        cells = {
            m: {c: v for c, v in scores[m].items() if not cols or c in cols}
            for m in sorted(methods)
        }
        keys = {(m, c) for m, values in cells.items() for c in values}
        require(keys and not covered.intersection(keys) and all(cells.values()), key)
        covered.update(keys)
        files = {}
        for root, items in (
            (CACHE, paths),
            (
                HERE,
                [*source, "lab-requirements.txt", "leaderboard.py", "provenance.py"],
            ),
        ):
            for rel in items:
                path = root / rel
                require(
                    path.resolve() == path
                    and path.is_relative_to(root)
                    and ".." not in path.parts,
                    rel,
                )
                children = sorted(path.rglob("*.json")) if path.is_dir() else [path]
                require(children, rel)
                for file in children:
                    require(file.resolve() == file and file.is_file(), str(file))
                    sha = digest(file)
                    keep(file, sha, write)
                    files[str(file.relative_to(HERE.parent))] = sha
        record = {
            "name": name,
            "sample": sample,
            "command": command,
            "scope": scope,
            "cells": cells,
            "files": files,
        }
        sha = fingerprint(record)
        receipt = STORE / "manifests" / (sha + ".json")
        if write and not receipt.exists():
            receipt.parent.mkdir(parents=True, exist_ok=True)
            with receipt.open("x") as f:
                json.dump(record, f, indent=2, ensure_ascii=False)
        require(read(receipt) == record, "manifest drift")
        index[key] = {
            "name": name,
            "sample": sample,
            "command": command,
            "scope": scope,
            "sha": sha,
            "files": len(files),
            "cells": {m: list(v) for m, v in cells.items()},
        }

    locks = ["2026-12.lock.json", "mini-v1.lock.json", "panels.py", "mini.py"]
    lab = [
        *locks,
        "extensions.lock.json",
        "components.py",
        "lab_methods.py",
        "comparison.py",
    ]
    add(
        "p0",
        "检索基线",
        ["BM25", "Workspace", "Classic"],
        a,
        "mini-v1 · 48 + 60 问",
        "verify_mini.py .kokoro/benchmarks/mini-v1/runs/" + mini,
        "按题保留排序与目标。两组取前五，S 按题型加权。",
        ["mini-v1/runs/" + mini + "/scores.json"],
        locks + ["verify_mini.py", "reproduce.py"],
    )
    add(
        "components",
        "统一检索组件",
        main,
        a,
        f"mini-v1 · {r1} / {r2}",
        f"lab.py verify --run {r1} --repeat {r2}",
        "原始排名、双批次配置与候选重排记录。共享编码，耗时不可横比。",
        ["lab/runs/" + r for r in (r1, r2)],
        lab,
    )
    add(
        "extension",
        "扩展检索组件",
        main,
        b,
        f"Kinmem / DSH · {d1} / {d2}",
        f"leaderboard.py --check --extensions {d1} {d2}",
        "按完整题号核对两批排序，最多五条。",
        ["lab/board/" + r for r in (d1, d2)] + ["lab/recent/" + recent],
        lab + ["recent.py", "extend_board.py"],
    )
    add(
        "recent",
        "近期基准与分享",
        p0 | {"dsh-reference", "block-all", "share-all", "words"},
        b + " judge_leak judge_block human_leak human_block",
        "固定数据 · 2026-12",
        "recent.py",
        "检索排序和分享判定。分享任务分别按两种标签计数。",
        ["lab/recent/" + recent],
        locks + ["recent.py", "extensions.lock.json"],
    )
    add(
        "qa",
        "问答与证据",
        ["mab", "persona", "beam"],
        "",
        "qa-v1 · 66 问",
        "verify_qa.py",
        "规则预测、评分键和证据排序。BEAM 仅 18 问有标注。",
        ["lab/qa"],
        ["qa.py", "extensions.lock.json", "verify_qa.py"],
    )
    add(
        "paired",
        "双侧选择",
        ["constant"],
        "",
        "paired-v1 · mini",
        "paired.py",
        "固定选择对照与配对检查。未运行真实动作。",
        ["lab/paired/mini"],
        locks + ["paired.py"],
    )
    add(
        "namr",
        "查询前保留",
        ["newest", "demand"],
        "",
        "dev · 12 场景",
        "namr.py",
        "保留决策和判分，容量四条。",
        ["lab/namr/dev.json"],
        locks + ["namr.py"],
    )
    add(
        "forget",
        "遗忘策略",
        ["no_forget", "fifo", "lww", "tepa", "oracle"],
        "",
        "synthetic dev · 45 条",
        "forget_dev.py",
        "原始与复跑的上游策略指标，三种子均值。",
        ["lab/lifecycle/dev", "lab/lifecycle/replay"],
        locks + ["forget_dev.py"],
    )
    add(
        "mem0",
        "Mem0 v3 公开核对",
        ["reference", "observed"],
        "",
        "平台公开文件 · 50 / 200 档",
        "verify_methods.py",
        "公开 README、逐题判分和本地核对。无本地推理。",
        [
            "lab/memory-benchmarks/README.md",
            "lab/memory-benchmarks/results/platform",
        ],
        ["extensions.lock.json", "verify_methods.py"],
    )
    add(
        "fresh",
        "GrepMem 与 LongMemOS",
        ["grepmem", "longmemos"],
        "",
        "fresh.lock · mini-v1 / S、M",
        "fresh_method.py",
        "GrepMem 是单次改编，保留逐题排序。LongMemOS 仅重计公开判分。",
        [
            "fresh/" + f
            for f in (
                "scores.json",
                "s.json",
                "l.json",
                "LongMemOS/public-audit-kit/longmemeval/predictions_and_judgments.sanitized.jsonl",
            )
        ],
        locks + ["fresh.lock.json", "fresh_method.py"],
    )
    add(
        "imprint",
        "IMPRINT 稀疏改编",
        ["imprint"],
        "",
        "mini-v1 · 48 + 60 问",
        "imprint.py",
        "保留检索与去熵消融排序。未跑混合生成。",
        [
            "imprint/" + f + ".json"
            for f in ("scores", "imprint-s", "imprint-l", "idf-s", "idf-l")
        ],
        locks + ["imprint.py", "imprint.lock.json"],
    )
    add(
        "v2",
        "V2 本地单选",
        ["mc-none", "mc-BM25", "mc-Workspace"],
        "",
        "v2-mc10 · mc1 / mc2",
        "verify_v2.py --compare mc1 mc2",
        "Qwen2.5-VL 7B 纯文本，10 题。保留提示摘要、排序、输出、token 计数和错误。",
        [
            "v2/mc1",
            "v2/mc2",
            "v2/qa_eval_metrics.py",
            "data/2026-12/longmemeval-v2/questions.jsonl",
        ],
        locks + ["v2_mini.py", "verify_v2.py", "v2-mc10.lock.json"],
    )
    paper = read(HERE / "v2-paper.lock.json")
    require(
        digest(CACHE / "v2papers/leaderboard.json") == paper["sha256"],
        "wrong V2 export",
    )
    add(
        "v2-paper",
        "V2 论文表 2",
        paper["scores"],
        "",
        "论文 v1 · 451 问",
        "verify_v2.py",
        "公开准确率与查询秒数，仅有汇总，无逐题输出。",
        ["v2papers/leaderboard.json"],
        ["v2-paper.lock.json", "verify_v2.py"],
    )
    require(
        covered == {(m, c) for m, row in scores.items() for c in row}, "unmapped cell"
    )
    return index


def inspect(sha, extract=False):
    require(re.fullmatch("[0-9a-f]{64}", sha), "invalid manifest id")
    rec = read(STORE / "manifests" / (sha + ".json"))
    require(fingerprint(rec) == sha, "changed manifest")
    target = Path(tempfile.mkdtemp(dir=STORE, prefix="review-")) if extract else None
    for name, value in rec["files"].items():
        require(
            re.fullmatch("[0-9a-f]{64}", value)
            and not Path(name).is_absolute()
            and ".." not in Path(name).parts,
            "unsafe object",
        )
        src = STORE / "objects" / value
        keep(src, value, False)
        if target:
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    print(rec["name"], sha, len(rec["files"]), "verified", target or "")
    return rec


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sha", nargs="?")
    p.add_argument("--extract", action="store_true")
    args = p.parse_args()
    if args.sha:
        inspect(args.sha, args.extract)
    else:
        require(not args.extract, "pass one manifest id")
        board = json.loads(
            (HERE / "leaderboard/scores.js")
            .read_text()
            .removeprefix("const BOARD = ")
            .removesuffix(";\n")
        )
        for info in board["traces"].values():
            inspect(info["sha"])
