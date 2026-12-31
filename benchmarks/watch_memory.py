"""Read-only check for upstream memory catalogs. No checkout, scheduler or score import."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ASSET = Path(__file__).resolve().parent / "leaderboard/references.js"
SHA = re.compile(r"[0-9a-f]{40}")


def sources():
    data = json.loads(
        ASSET.read_text(encoding="utf-8")
        .removeprefix("const CITATIONS = ")
        .removesuffix(";\n")
    )
    return data["watch"]


def git(folder, *args):
    return subprocess.run(
        ["git", *args],
        cwd=folder,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        check=True,
        text=True,
        capture_output=True,
        timeout=60,
    ).stdout.strip()


def check(source, old=None):
    repo = source["repo"]
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("invalid repository")
    url = "https://github.com/" + repo
    base = old or source["sha"]
    with tempfile.TemporaryDirectory() as work:
        head = (
            source["sha"]
            if old
            else git(work, "ls-remote", "--exit-code", url, "HEAD").split()[0]
        )
        if not all(SHA.fullmatch(x) for x in (base, head)):
            raise ValueError("invalid revision")
        record = {"repository": repo, "base": base, "head": head, "status": "unchanged"}
        if base == head:
            return record
        git(work, "init", "--bare", "-q")
        git(work, "remote", "add", "origin", url)
        git(
            work,
            "fetch",
            "-q",
            "--no-tags",
            "--depth=1",
            "--filter=blob:none",
            "origin",
            base,
            head,
        )
        changed = git(
            work,
            "diff",
            "--no-renames",
            "--name-status",
            base,
            head,
            "--",
            *source["paths"],
        )
        record.update(
            status="review" if changed else "outside scope",
            files=changed.splitlines(),
            compare=f"{url}/compare/{base}...{head}",
        )
        if "README.md" in source["paths"] and changed:
            # Ignore reordered entries and count a revised arXiv version only once.
            def links(rev):
                md = git(work, "show", rev + ":README.md")
                return {
                    match.rstrip("/").removesuffix(".git")
                    for match in re.findall(
                        r"https://(?:arxiv\.org/abs/\d{4}\.\d+|github\.com/[\w.-]+/[\w.-]+|huggingface\.co/datasets/[\w.-]+/[\w.-]+)",
                        md,
                    )
                }

            a, b = links(base), links(head)
            record.update(added=sorted(b - a), removed=sorted(a - b))
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", help="Only inspect one registered owner/repository")
    parser.add_argument(
        "--from-sha",
        help="Replay from this full SHA to the pinned commit (requires --repo)",
    )
    args = parser.parse_args()
    selected = [s for s in sources() if not args.repo or s["repo"] == args.repo]
    if not selected or (args.from_sha and not args.repo):
        parser.error("choose a registered --repo for replay")
    results = []
    for source in selected:
        try:
            results.append(check(source, args.from_sha))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            results.append(
                {"repository": source["repo"], "status": "failed", "reason": str(error)}
            )
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return int(any(r["status"] == "failed" for r in results))


if __name__ == "__main__":
    sys.exit(main())
