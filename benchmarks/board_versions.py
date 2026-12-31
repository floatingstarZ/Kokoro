"""Freeze the HTML table, its bibliography and aggregate figures. Local files only."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from shutil import copyfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent / "leaderboard"
RELEASES = ROOT / "releases"
BASE = ("index.html", "board.js", "board.css", "scores.js")
CURRENT = (*BASE, "references.js")
INDEX = "history.js"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def hashes(folder, files):
    result = {}
    for name in files:
        path = folder / name
        require(path.is_file() and not path.is_symlink(), f"missing asset {name}")
        result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def script(records):
    return (
        "const HISTORY = " + json.dumps(records, ensure_ascii=False, indent=2) + ";\n"
    )


def verify(records):
    for i, row in enumerate(records, 1):
        version = f"v{i:03d}"
        require(row["version"] == version, "invalid archive sequence")
        folder = RELEASES / version
        require(folder.resolve() == folder, "unexpected archive location")
        files = BASE if i == 1 else CURRENT
        require(hashes(folder, files) == row["hashes"], f"changed archive {version}")
        require(
            (folder / INDEX).read_text() == script(records[:i]),
            f"history mismatch {version}",
        )


def save(records, message):
    require(message.strip(), "empty release note")
    version = f"v{len(records) + 1:03d}"
    target = RELEASES / version
    require(not target.exists(), f"{version} already exists")
    require(RELEASES.resolve() == RELEASES, "unexpected archive path")
    RELEASES.mkdir(exist_ok=True)
    files = CURRENT if records else BASE
    with tempfile.TemporaryDirectory(dir=RELEASES) as tmp:
        folder = Path(tmp) / version
        folder.mkdir()
        for name in files:
            copyfile(ROOT / name, folder / name)
        digest = hashes(folder, files)
        require(not records or records[-1]["hashes"] != digest, "no changes to freeze")
        data = (folder / "scores.js").read_text()
        payload = json.loads(data.removeprefix("const BOARD = ").removesuffix(";\n"))
        records.append(
            {
                "version": version,
                "saved": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(
                    timespec="seconds"
                ),
                "message": message,
                "asOf": payload["asOf"],
                "validation": payload["validation"],
                "rows": len(payload["scores"]),
                "values": sum(len(row) for row in payload["scores"].values()),
                "hashes": digest,
            }
        )
        (folder / INDEX).write_text(script(records))
        pointer = Path(tmp) / INDEX
        copyfile(folder / INDEX, pointer)
        folder.rename(target)
        pointer.replace(ROOT / INDEX)
    print("Saved", version)


def restore(records):
    """Rehydrate missing local archives only from matching tracked frontend assets."""
    require(RELEASES.resolve() == RELEASES, "unexpected archive path")
    RELEASES.mkdir(exist_ok=True)
    for i, row in enumerate(records, 1):
        version = f"v{i:03d}"
        require(row["version"] == version, "unexpected archive id")
        target = RELEASES / version
        if target.exists():
            continue
        with tempfile.TemporaryDirectory(dir=RELEASES) as tmp:
            folder = Path(tmp) / version
            folder.mkdir()
            for name in BASE if i == 1 else CURRENT:
                expected = row["hashes"][name]
                data = (ROOT / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != expected:
                    commits = (
                        subprocess.check_output(
                            ["git", "log", "--format=%H", "--", name], cwd=ROOT
                        )
                        .decode()
                        .splitlines()
                    )
                    for rev in commits:
                        blob = subprocess.run(
                            ["git", "show", f"{rev}:./{name}"],
                            cwd=ROOT,
                            check=False,
                            capture_output=True,
                        )
                        if (
                            blob.returncode == 0
                            and hashlib.sha256(blob.stdout).hexdigest() == expected
                        ):
                            data = blob.stdout
                            break
                    else:
                        raise ValueError(f"missing git history for {version}/{name}")
                (folder / name).write_bytes(data)
            (folder / INDEX).write_text(script(records[:i]))
            folder.rename(target)
        print("Restored", version)


def verify_legacy_scores(repo, cmd):
    """Check frozen retrieval receipts against the original application source.

    Only the legacy Codex and matrix panels depend on these two application
    files. Their own validators still enforce every source and output hash.
    Never replace source in the running checkout or change stored receipts.
    """
    revision = "f23c28d08fa44b1c5822545957dc0be8929e0acd"
    with tempfile.TemporaryDirectory(prefix="kokoro-legacy-") as tmp:
        root = Path(tmp).resolve()
        bench = root / "benchmarks"
        bench.mkdir()
        for source in (repo / "benchmarks").iterdir():
            if source.is_file() and source.suffix == ".py":
                copyfile(source, bench / source.name)
            elif source.suffix in {".md", ".json"} or source.name in {"codex_methods", "leaderboard"}:
                (bench / source.name).symlink_to(source)
        (root / ".kokoro").mkdir()
        (root / ".kokoro/benchmarks").symlink_to(repo / ".kokoro/benchmarks")
        for name in ("src/kokoro/core/long_memory.py", "src/kokoro/memory/retrieval.py"):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(subprocess.check_output(["git", "show", f"{revision}:{name}"], cwd=repo))
        print(f"Checking {cmd[-1]} against original KoKoRo sources at {revision}", flush=True)
        subprocess.run(cmd, cwd=root, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--save", metavar="NOTE")
    mode.add_argument("--restore", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    index = ROOT / INDEX
    records = []
    if index.exists():
        records = json.loads(
            index.read_text().removeprefix("const HISTORY = ").removesuffix(";\n")
        )
        require(records and script(records) == index.read_text(), "invalid history")
    if args.restore:
        restore(records)
    folders = sorted(
        p.name for p in RELEASES.glob("v*") if re.fullmatch(r"v[0-9]{3,}", p.name)
    )
    require(
        folders == sorted(row["version"] for row in records), "incomplete release index"
    )
    verify(records)
    if args.save is not None:
        repo = ROOT.parents[1]
        py = repo / ".kokoro/benchmarks/lab/bench/bin/python"
        for cmd in (
            [py, "-B", "benchmarks/leaderboard.py", "--check"],
            [py, "-B", "benchmarks/check_registry.py"],
            [py, "-B", "benchmarks/codex_amb.py"],
            [
                repo / ".kokoro/benchmarks/codex-lab/env/bin/python",
                "-B",
                "benchmarks/codex_score.py",
            ],
            [
                repo / ".kokoro/benchmarks/codex-lab/env/bin/python",
                "-B",
                "benchmarks/verify_codex.py",
            ],
            [
                repo / ".kokoro/benchmarks/codex-lab/env/bin/python",
                "-B",
                "benchmarks/matrix_score.py",
            ],
            [py, "-B", "benchmarks/verify_matrix.py"],
            [py, "-B", "benchmarks/pilot_metrics.py"],
            [
                repo / ".kokoro/benchmarks/alignment/env/bin/python",
                "-B",
                "benchmarks/verify_alignment.py",
            ],
            [
                repo / ".kokoro/benchmarks/alignment/env/bin/python",
                "-B",
                "benchmarks/verify_reader02.py",
            ],
            [py, "-B", "benchmarks/verify_reader03.py"],
            [
                repo / ".kokoro/benchmarks/alignment/env/bin/python",
                "-B",
                "benchmarks/full_cost.py",
            ],
            ["benchmarks/mini700", "check"],
            [repo / ".kokoro/benchmarks/alignment/env/bin/python", "-B", "benchmarks/hsops_report.py"],
            ["benchmarks/benchmark-v1", "check"],
            [py, "-B", "benchmarks/reader_cases.py"],
            [py, "-B", "benchmarks/hindsight_case_export.py"],
            [repo / ".kokoro/benchmarks/alignment/env/bin/python", "-B", "benchmarks/verify_five.py"],
            [repo / ".kokoro/benchmarks/alignment/env/bin/python", "-B", "benchmarks/verify_rerank.py"],
            [py, "-B", "benchmarks/bad_cases.py"],
            [py, "-B", "benchmarks/verify_native900.py"],
            ["node", "benchmarks/check_leaderboard.cjs"],
        ):
            if cmd[-1] in {"benchmarks/codex_score.py", "benchmarks/matrix_score.py"}:
                verify_legacy_scores(repo, cmd)
            else:
                subprocess.run(cmd, cwd=repo, check=True)
        save(records, args.save)
        verify(records)
    require(
        records
        and hashes(ROOT, CURRENT if len(records) > 1 else BASE)
        == records[-1]["hashes"],
        "live table differs from last release",
    )
    print(len(records), "verified versions")


if __name__ == "__main__":
    main()
